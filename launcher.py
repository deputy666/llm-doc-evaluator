# -*- coding: utf-8 -*-
"""
launcher.py
桌面版入口：直接启动 PySide6 软件（不再拉起本地网页服务）。

由 launcher.c 编译出的 `文档评估系统.exe` 调用，也可直接运行：
    python launcher.py

环境自适应（供其他电脑/用户直接运行）：
    1. 当前 Python 已装好 PySide6 等依赖时直接启动；
    2. 项目内置 .venv 若因复制到其他电脑导致 pyvenv.cfg 中的基准 Python 路径失效，
       自动发现本机 Python（同版本 3.13 优先），重写 pyvenv.cfg 复用内置 site-packages；
    3. 本机没有匹配版本时，使用本机 Python 3.9+（64 位）自动创建 .venv_auto 并安装依赖；
    4. 本机没有可用 Python 时给出明确提示。
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
VENV_DIR = PROJECT_ROOT / ".venv"
AUTO_VENV_DIR = PROJECT_ROOT / ".venv_auto"
REQUIRED_IMPORTS = ("PySide6", "docx", "pypdf", "fontTools")
MIN_VERSION = (3, 9)
PREFERRED_MIN_VERSION = (3, 10)
RELAUNCH_FLAG = "DOC_EVAL_RELAUNCHED"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

_python_probe_cache = {}


def _is_windows():
    return sys.platform == "win32"


def _is_running_windowless():
    """判断当前是否由 GUI exe 以无控制台方式拉起。"""
    if os.environ.get("DOC_EVAL_CONSOLE") == "1":
        return False
    if os.environ.get("DOC_EVAL_WINDOWLESS") == "1":
        return True
    if Path(sys.executable).name.lower().startswith("pythonw"):
        return True
    return sys.stdout is None


def _show_message(message, error=True):
    """无控制台模式下用系统弹窗提示；有控制台时写入 stderr/stdout。"""
    if _is_windows():
        try:
            import ctypes

            flags = 0x10 if error else 0x40
            ctypes.windll.user32.MessageBoxW(None, message, "文档评估系统", flags)
            return
        except Exception:
            pass
    stream = sys.stderr if error else sys.stdout
    try:
        stream.write(message + "\n")
    except Exception:
        pass


def _run_capture(args, timeout=None):
    """在后台静默执行命令并捕获输出（不弹出控制台窗口）。"""
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": timeout}
    if _is_windows():
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return subprocess.run([str(a) for a in args], **kwargs)


def _decode(data):
    if not data:
        return ""
    if isinstance(data, str):
        return data
    return data.decode("utf-8", errors="replace")


def _tail(proc):
    if proc is None:
        return ""
    text = (_decode(getattr(proc, "stderr", b"")) or _decode(getattr(proc, "stdout", b""))).strip()
    return text[-500:]


def _console_exe(exe):
    """用 pythonw 探测时换成同目录 python.exe，保证能拿到输出与退出码。"""
    path = Path(exe)
    name = path.name.lower()
    if name == "pythonw.exe":
        candidate = path.with_name("python.exe")
        if candidate.is_file():
            return candidate
    if name == "pyw.exe":
        candidate = path.with_name("py.exe")
        if candidate.is_file():
            return candidate
    return path


def _probe_python(exe):
    """返回解释器信息：版本、位数、实际路径；无效则返回 None。"""
    if not exe:
        return None
    path = _console_exe(exe)
    key = os.path.normcase(os.path.abspath(str(path)))
    if key in _python_probe_cache:
        return _python_probe_cache[key]
    info = None
    try:
        proc = _run_capture(
            [
                str(path),
                "-c",
                "import sys,struct;print('%d.%d.%d' % sys.version_info[:3]);print(struct.calcsize('P')*8)",
            ],
            timeout=10,
        )
        if proc.returncode == 0:
            lines = [line.strip() for line in _decode(proc.stdout).splitlines() if line.strip()]
            if len(lines) >= 2:
                match = re.match(r"(\d+)\.(\d+)\.(\d+)", lines[-2] if not lines[-2].isdigit() else lines[0])
                bits = int(lines[-1]) if lines[-1].isdigit() else 64
                if match:
                    version = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
                    info = {
                        "exe": os.path.abspath(str(path)),
                        "version": version,
                        "version_str": "%d.%d.%d" % version,
                        "bits": bits,
                    }
    except Exception:
        info = None
    _python_probe_cache[key] = info
    return info


def _current_has_deps():
    for name in REQUIRED_IMPORTS:
        try:
            __import__(name)
        except Exception:
            return False
    return True


def _interpreter_has_deps(exe):
    try:
        proc = _run_capture([str(exe), "-c", "import PySide6, docx, pypdf, fontTools"], timeout=30)
        return proc.returncode == 0
    except Exception:
        return False


def _discover_python_paths():
    """发现本机可能的 Python 解释器（当前、PATH、py 启动器、注册表、常见安装目录）。"""
    paths = []
    seen = set()

    def add(value):
        if not value:
            return
        try:
            full = os.path.abspath(str(value))
        except Exception:
            return
        if not os.path.isfile(full):
            return
        lowered = full.lower()
        if "\\windowsapps\\" in lowered:  # Windows 应用商店占位程序，不是真实 Python
            return
        key = os.path.normcase(full)
        if key in seen:
            return
        seen.add(key)
        paths.append(full)

    add(sys.executable)
    add(_console_exe(sys.executable))
    add(os.environ.get("DOC_EVAL_PYTHON"))
    try:
        add(PROJECT_ROOT / "python" / "python.exe")
    except Exception:
        pass

    for name in ("python", "pythonw"):
        try:
            add(shutil.which(name))
        except Exception:
            pass

    # Windows 的 py 启动器登记表
    if _is_windows():
        py_candidates = []
        try:
            which_py = shutil.which("py")
            if which_py:
                py_candidates.append(which_py)
        except Exception:
            pass
        sys_root = os.environ.get("SystemRoot", r"C:\Windows")
        py_in_windows = os.path.join(sys_root, "py.exe")
        if os.path.isfile(py_in_windows):
            py_candidates.append(py_in_windows)
        for py_exe in py_candidates:
            try:
                proc = _run_capture([py_exe, "-0p"], timeout=8)
                for line in _decode(proc.stdout).splitlines():
                    match = re.search(r"([A-Za-z]:\\.*?python\.exe)", line, re.IGNORECASE)
                    if match:
                        add(match.group(1).strip())
            except Exception:
                pass

        # 注册表中的 Python 安装信息
        try:
            import winreg

            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                for sub_key in (r"SOFTWARE\Python\PythonCore", r"SOFTWARE\WOW6432Node\Python\PythonCore"):
                    try:
                        root = winreg.OpenKey(hive, sub_key)
                    except OSError:
                        continue
                    try:
                        index = 0
                        while True:
                            try:
                                version_key = winreg.EnumKey(root, index)
                            except OSError:
                                break
                            index += 1
                            try:
                                base = winreg.OpenKey(root, version_key)
                                try:
                                    install = winreg.OpenKey(base, "InstallPath")
                                    try:
                                        try:
                                            value, _ = winreg.QueryValueEx(install, "")
                                            if value:
                                                add(Path(value) / "python.exe")
                                        except OSError:
                                            pass
                                        try:
                                            value, _ = winreg.QueryValueEx(install, "ExecutablePath")
                                            if value:
                                                add(value)
                                        except OSError:
                                            pass
                                    finally:
                                        winreg.CloseKey(install)
                                finally:
                                    winreg.CloseKey(base)
                            except OSError:
                                pass
                    finally:
                        winreg.CloseKey(root)
        except Exception:
            pass

        # 常见安装目录
        roots = []
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            roots.append(Path(local_app) / "Programs" / "Python")
        for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
            value = os.environ.get(env_name)
            if value:
                roots.append(Path(value))
        roots.append(Path("C:/"))
        for root_dir in roots:
            try:
                children = sorted(root_dir.glob("Python3*"))
            except Exception:
                continue
            for child in children:
                if child.is_dir():
                    add(child / "python.exe")
                    add(child / "pythonw.exe")
    return paths


def _all_python_infos():
    infos = []
    for path in _discover_python_paths():
        info = _probe_python(path)
        if info and info["version"] >= MIN_VERSION and info["bits"] == 64:
            infos.append(info)
    return infos


def _find_python(required_minor=None):
    """查找本机 Python；required_minor=(3,13) 时只找同主次版本。"""
    infos = _all_python_infos()
    if required_minor is not None:
        for info in infos:
            if info["version"][:2] == required_minor:
                return info
        return None
    if not infos:
        return None
    current = os.path.normcase(os.path.abspath(str(_console_exe(sys.executable))))
    for info in infos:
        if os.path.normcase(info["exe"]) == current and info["version"] >= PREFERRED_MIN_VERSION:
            return info
    preferred = [info for info in infos if info["version"] >= PREFERRED_MIN_VERSION]
    if preferred:
        preferred.sort(key=lambda x: (x["version"][:2] == (3, 13), x["version"]), reverse=True)
        return preferred[0]
    infos.sort(key=lambda x: x["version"], reverse=True)
    return infos[0]


def _venv_info(venv_dir):
    cfg = Path(venv_dir) / "pyvenv.cfg"
    if not cfg.is_file():
        return None
    try:
        text = cfg.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    data = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            data[key.strip().lower()] = value.strip()
    version = None
    for key in ("version", "version_info"):
        match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", data.get(key, ""))
        if match:
            version = (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
            break
    return {
        "dir": str(venv_dir),
        "version": version,
        "home": data.get("home", ""),
        "executable": data.get("executable", ""),
    }


def _venv_python(venv_dir, windowless=True):
    """优先返回虚拟环境的 python.exe。

    部分本机 Python（如部分精简/商店安装）不带 pythonw.exe 或 pythonw 虚拟转发器
    无法创建进程；python.exe 配合 CREATE_NO_WINDOW 同样不会弹出控制台窗口，
    且前一步依赖探测已确认它能正常导入运行组件。
    """
    scripts = Path(venv_dir) / "Scripts"
    names = ("python.exe", "pythonw.exe") if windowless else ("python.exe", "pythonw.exe")
    for name in names:
        candidate = scripts / name
        if candidate.is_file():
            return candidate
    return None


def _write_venv_cfg(venv_dir, base_exe, version_str):
    """把 pyvenv.cfg 重写到本机实际存在的基准 Python，复用原有 site-packages。"""
    base_exe = os.path.abspath(str(base_exe))
    home = os.path.dirname(base_exe)
    content = "\n".join(
        [
            "home = " + home,
            "include-system-site-packages = false",
            "version = " + str(version_str),
            "executable = " + base_exe,
            "command = " + base_exe + " -m venv " + os.path.abspath(str(venv_dir)),
        ]
    ) + "\n"
    (Path(venv_dir) / "pyvenv.cfg").write_text(content, encoding="utf-8")


def _venv_has_deps(venv_dir):
    py = Path(venv_dir) / "Scripts" / "python.exe"
    if not py.is_file():
        return False
    return _interpreter_has_deps(py)


def _install_requirements(venv_dir):
    venv_py = Path(venv_dir) / "Scripts" / "python.exe"
    args = [
        str(venv_py),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "-r",
        str(PROJECT_ROOT / "requirements.txt"),
        "-r",
        str(PROJECT_ROOT / "requirements-ui.txt"),
    ]
    proc = _run_capture(args, timeout=1200)
    if proc.returncode != 0:
        raise RuntimeError("依赖安装失败（需要联网）：" + _tail(proc))


def _ensure_environment():
    """返回应使用的项目环境 Python 路径；若无法准备则抛出带原因的异常。"""
    windowless = _is_running_windowless()

    # 1. 尝试复用内置 .venv / 已生成的 .venv_auto：按版本匹配本机 Python 并重写基路径
    errors = []
    for venv_dir in (VENV_DIR, AUTO_VENV_DIR):
        if not venv_dir.is_dir():
            continue
        info = _venv_info(venv_dir)
        if not info or not info["version"]:
            errors.append("%s 缺少有效 pyvenv.cfg" % venv_dir.name)
            continue
        required_minor = info["version"][:2]
        base = _find_python(required_minor)
        if base is None:
            errors.append(
                "未找到与 %s（需 Python %d.%d）匹配的本机 64 位 Python"
                % (venv_dir.name, required_minor[0], required_minor[1])
            )
            continue
        try:
            _write_venv_cfg(venv_dir, base["exe"], base["version_str"])
        except OSError as exc:
            errors.append("写入 %s/pyvenv.cfg 失败：%s" % (venv_dir.name, exc))
            continue
        if _venv_has_deps(venv_dir):
            python_exe = _venv_python(venv_dir, windowless)
            if python_exe:
                return python_exe
        # 版本匹配但依赖缺失/不完整：自动补装
        _show_message(
            "检测到本机 Python %s，正在自动完善软件运行依赖（首次可能需要几分钟，请保持联网）…"
            % base["version_str"],
            error=False,
        )
        try:
            _install_requirements(venv_dir)
        except Exception as exc:
            errors.append("%s 依赖安装失败：%s" % (venv_dir.name, exc))
            continue
        if _venv_has_deps(venv_dir):
            python_exe = _venv_python(venv_dir, windowless)
            if python_exe:
                return python_exe
        errors.append("%s 安装依赖后仍无法导入运行组件" % venv_dir.name)

    # 2. 没有可用内置包时，用本机任意兼容的 Python 新建独立运行环境
    base = _find_python(None)
    if base is None:
        detail = "；".join(errors[-2:]) if errors else "未检测到 Python 3"
        raise RuntimeError(
            "未检测到可用的本机 64 位 Python 3.9+ 运行环境（推荐 Python 3.13）。"
            "请先安装 Python 后重新运行软件。\n" + detail
        )
    _show_message(
        "检测到本机 Python %s，正在自动创建运行环境并安装依赖"
        "（首次可能需要几分钟，请保持联网）…" % base["version_str"],
        error=False,
    )
    try:
        proc = _run_capture([base["exe"], "-m", "venv", "--clear", str(AUTO_VENV_DIR)], timeout=300)
        if proc.returncode != 0:
            raise RuntimeError("创建虚拟环境失败：" + _tail(proc))
        _install_requirements(AUTO_VENV_DIR)
    except Exception as exc:
        raise RuntimeError("自动准备运行环境失败：" + str(exc))
    if not _venv_has_deps(AUTO_VENV_DIR):
        raise RuntimeError("自动准备运行环境失败：依赖校验未通过。")
    python_exe = _venv_python(AUTO_VENV_DIR, windowless)
    if python_exe is None:
        raise RuntimeError("自动准备运行环境失败：未生成 Python 解释器。")
    return python_exe


def _relaunch(python_exe):
    """使用已准备好的环境重新启动本入口（保留命令行参数与环境变量）。"""
    cmd = [str(python_exe), str(Path(__file__).resolve())] + sys.argv[1:]
    env = os.environ.copy()
    env[RELAUNCH_FLAG] = "1"
    kwargs = {"env": env}
    if _is_windows() and _is_running_windowless():
        # python.exe 在无控制台的 GUI 父进程中用 CREATE_NO_WINDOW 启动，不显示黑框
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        proc = subprocess.run(cmd, **kwargs)
        return int(proc.returncode)
    except Exception as exc:
        _show_message("重新启动界面失败：" + str(exc))
        return 1


def _run_ui():
    try:
        from ui.app import main as run_app

        return run_app()
    except Exception as exc:  # 启动阶段依赖缺失/导入失败等
        _show_message("程序启动失败：" + str(exc))
        return 1


def main() -> int:
    try:
        if os.environ.get(RELAUNCH_FLAG) == "1":
            return _run_ui()
        if _current_has_deps():
            return _run_ui()
        python_exe = _ensure_environment()
        return _relaunch(python_exe)
    except Exception as exc:  # 环境检测/准备失败时给出明确提示
        _show_message("程序启动失败：" + str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
