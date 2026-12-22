# -*- coding: utf-8 -*-
"""
launcher.py
桌面版入口：直接启动 PySide6 软件（不再拉起本地网页服务）。

由 launcher.c 编译出的 `文档评估系统.exe` 调用，也可直接运行：
    python launcher.py

环境自适应（供其他电脑/用户直接运行）：
    1. 当前 Python（含通过 __PYVENV_LAUNCHER__ 激活的虚拟环境）已装好固定版本依赖时直接启动；
    2. 校验并复用项目内 .venv / .venv_auto：若 pyvenv.cfg 记录的基准 Python 失效，
       自动发现本机匹配版本 Python 并重写配置；
    3. 不依赖 venv 的 Scripts\\python.exe / pythonw.exe 转发器：统一用
       「基准 Python + __PYVENV_LAUNCHER__」激活虚拟环境，避免部分电脑上
       转发器静默失败导致双击没有反应；
    4. 本机没有匹配版本时，使用本机 Python 3.10+（64 位）在临时目录中创建并安装
       固定版本依赖（requirements*.txt 全部为 == 固定版本），校验通过后再原子切换到 .venv_auto，
       不在正在使用的旧环境里直接写文件，避免文件占用/半成品环境问题；
    5. 本机没有可用 Python 时给出明确中文提示并写入日志；
    6. 锁、日志与错误文件按软件副本（项目路径哈希）分别存放，多个副本互不影响；
       同一副本重复启动时由单实例锁提示等待。
"""

import importlib.metadata
import locale
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
VENV_DIR = PROJECT_ROOT / ".venv"
AUTO_VENV_DIR = PROJECT_ROOT / ".venv_auto"
REQUIRED_IMPORTS = ("PySide6", "docx", "pypdf", "fontTools")
MIN_VERSION = (3, 10)
PREFERRED_MIN_VERSION = (3, 10)
PREFERRED_VENV_MINOR = (3, 13)
REQUIREMENT_FILES = ("requirements.txt", "requirements-ui.txt")
RELAUNCH_FLAG = "DOC_EVAL_RELAUNCHED"
WINDOWLESS_FLAG = "DOC_EVAL_WINDOWLESS"
STATE_ID_ENV = "DOC_EVAL_STATE_ID"
VENV_LAUNCHER_ENV = "__PYVENV_LAUNCHER__"
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

ERROR_STEM = "launcher_error"
ERROR_SHOWN_STEM = "launcher_error_shown"
LOG_STEM = "launcher"
LOCK_STEM = "launcher"
INSTALL_ATTEMPTS = 4
INSTALL_RETRY_DELAY = 2.0

_python_probe_cache = {}
_instance_lock_handle = None


def _is_windows():
    return sys.platform == "win32"


def _state_dir():
    """诊断文件目录：与软件本机配置同级的用户目录，不写入项目文件夹。"""
    override = os.environ.get("DOC_EVAL_CONFIG_DIR")
    if override:
        return Path(override)
    if _is_windows():
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if base:
            return Path(base) / "DocEvaluator"
    return Path.home() / ".doc_evaluator"


def _copy_id():
    """当前软件副本的短标识：与 launcher.c 相同的 FNV-1a（UTF-16LE、小写 ASCII）。

    各副本使用各自的锁/日志/错误文件，避免多份拷贝互相阻塞或日志混在一起；
    C 启动器已通过 DOC_EVAL_STATE_ID 传入同一值，直接运行 launcher.py 时本地计算。
    """
    value = os.environ.get(STATE_ID_ENV, "").strip()
    if value and re.fullmatch(r"[0-9a-fA-F]{1,16}", value):
        return value.lower()
    try:
        root = os.path.normcase(os.path.abspath(str(PROJECT_ROOT)))
        raw = root.encode("utf-16-le")
        h = 2166136261
        for index in range(0, len(raw), 2):
            code = raw[index] | (raw[index + 1] << 8)
            if 0x41 <= code <= 0x5A:
                code += 32
            h ^= code & 0xFF
            h = (h * 16777619) & 0xFFFFFFFF
            h ^= (code >> 8) & 0xFF
            h = (h * 16777619) & 0xFFFFFFFF
        return "%08x" % h
    except Exception:
        return "default"


def _state_file(stem, suffix):
    return _state_dir() / ("%s-%s%s" % (stem, _copy_id(), suffix))


def _log(message):
    try:
        folder = _state_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = _state_file(LOG_STEM, ".log")
        try:
            if path.stat().st_size > 200_000:
                path.write_text("", encoding="utf-8")
        except OSError:
            pass
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    except Exception:
        pass


def _error_file():
    return _state_file(ERROR_STEM, ".txt")


def _error_shown_file():
    return _state_file(ERROR_SHOWN_STEM, ".txt")


def _is_running_windowless():
    """判断当前是否由 GUI exe 以无控制台方式拉起。"""
    if os.environ.get("DOC_EVAL_CONSOLE") == "1":
        return False
    if os.environ.get(WINDOWLESS_FLAG) == "1":
        return True
    if Path(sys.executable).name.lower().startswith("pythonw"):
        return True
    return sys.stdout is None


def _clean_env():
    """基础环境变量：去掉虚拟环境激活标记与重启标记，避免影响子解释器探测。"""
    result = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper == VENV_LAUNCHER_ENV:
            continue
        if upper == RELAUNCH_FLAG:
            continue
        result[key] = value
    return result


def _venv_launch_env(venv_dir):
    """基准 Python 激活指定虚拟环境所需的环境变量。"""
    env = _clean_env()
    env[VENV_LAUNCHER_ENV] = str(Path(venv_dir) / "Scripts" / "python.exe")
    return env


def _show_message(message, error=True):
    """弹窗/输出提示并记录日志。

    无控制台模式下错误会记录到 launcher_error.txt 并同时弹窗；GUI exe 检测到
    error_shown 标记后不再重复弹窗。信息类提示直接弹窗。
    """
    _log(("ERROR: " if error else "INFO: ") + message)
    if error:
        try:
            path = _error_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(message, encoding="utf-8")
        except OSError:
            pass
    if _is_windows() and _is_running_windowless():
        try:
            import ctypes

            flags = 0x10 if error else 0x40
            ctypes.windll.user32.MessageBoxW(None, message, "文档评估系统", flags)
            if error:
                try:
                    path = _error_shown_file()
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("1", encoding="utf-8")
                except OSError:
                    pass
        except Exception:
            if not error:
                pass
        return
    stream = sys.stderr if error else sys.stdout
    try:
        stream.write(message + "\n")
    except Exception:
        pass


def _run_capture(args, timeout=None, env=None):
    """在后台静默执行命令并捕获输出（不弹出控制台窗口）。"""
    kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": timeout}
    if env is not None:
        kwargs["env"] = env
    if _is_windows():
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        kwargs["cwd"] = str(PROJECT_ROOT)  # 保证校验时可导入项目内 ui/core 模块
    except Exception:
        pass
    return subprocess.run([str(a) for a in args], **kwargs)


def _decode(data):
    """解码子进程输出：pip 的中文错误可能是 UTF-8，也可能是系统 ANSI（GBK）。"""
    if not data:
        return ""
    if isinstance(data, str):
        return data
    encodings = ["utf-8"]
    try:
        preferred = locale.getpreferredencoding(False)
        if preferred:
            encodings.append(preferred)
    except Exception:
        pass
    if _is_windows():
        encodings.extend(["mbcs", "gbk"])
    for encoding in dict.fromkeys(encodings):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")


def _acquire_instance_lock():
    """单实例锁：防止重复双击导致多个进程同时清理/写入 .venv_auto（会报文件占用）。

    锁随进程退出自动释放；仅在启动入口（非 RELAUNCH 子进程）获取。
    """
    global _instance_lock_handle
    if _instance_lock_handle is not None:
        return True
    handle = None
    try:
        folder = _state_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = _state_file(LOCK_STEM, ".lock")
        handle = open(path, "a+b")
        try:
            handle.seek(0)
            if handle.read(1) == b"":
                handle.seek(0)
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
        except OSError:
            pass
        if _is_windows():
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        _instance_lock_handle = handle
        return True
    except Exception:
        try:
            if handle is not None:
                handle.close()
        except Exception:
            pass
        return False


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
    if path.name.lower() in ("py.exe", "pyw.exe"):
        return None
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
            env=_clean_env(),
        )
        if proc.returncode == 0:
            lines = [line.strip() for line in _decode(proc.stdout).splitlines() if line.strip()]
            if len(lines) >= 2:
                match = re.match(r"(\d+)\.(\d+)\.(\d+)", lines[0])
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


def _pinned_requirements():
    """读取 requirements*.txt 中全部 == 锁定项：[(包名, 版本), ...]。"""
    pins = []
    for name in REQUIREMENT_FILES:
        path = PROJECT_ROOT / name
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            match = re.match(r"^([A-Za-z0-9_.-]+)\s*==\s*([^\s;]+)", line)
            if match:
                pins.append((match.group(1), match.group(2)))
    return pins


def _current_has_deps():
    """当前进程环境是否已具备全部固定版本依赖与运行组件。"""
    for name in REQUIRED_IMPORTS:
        try:
            __import__(name)
        except Exception:
            return False
    for name, expected in _pinned_requirements():
        try:
            if importlib.metadata.version(name) != expected:
                return False
        except Exception:
            return False
    return True


def _verify_environment(exe, venv_dir):
    """校验虚拟环境：固定版本全部匹配 + 可导入运行组件与界面模块。"""
    pins = _pinned_requirements()
    code = (
        "import importlib.metadata as md, sys\n"
        "pins = %r\n"
        "bad = []\n"
        "for name, ver in pins:\n"
        "    try:\n"
        "        got = md.version(name)\n"
        "    except Exception:\n"
        "        bad.append(name + ' (缺失)')\n"
        "        continue\n"
        "    if got != ver:\n"
        "        bad.append(name + ' 需要 ' + ver + ' 实际 ' + got)\n"
        "if bad:\n"
        "    print('; '.join(bad), file=sys.stderr)\n"
        "    sys.exit(2)\n"
        "import PySide6.QtWidgets, docx, pypdf, fontTools\n"
        "import ui.app\n"
    ) % (pins,)
    env = _venv_launch_env(venv_dir)
    try:
        proc = _run_capture([str(exe), "-c", code], timeout=60, env=env)
    except Exception as exc:
        _log("环境校验异常（%s）：%s" % (venv_dir, exc))
        return False
    if proc.returncode != 0:
        _log("环境校验失败（%s）：%s" % (venv_dir, _tail(proc)))
        return False
    return True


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
        # 跳过 venv 的 Scripts\python.exe 转发器：统一探测并使用其基准 Python，
        # 避免转发器本身异常时误判为不可用或重复执行。
        try:
            candidate = Path(full)
            if candidate.parent.name.lower() == "scripts" and (candidate.parent.parent / "pyvenv.cfg").is_file():
                return
        except Exception:
            pass
        key = os.path.normcase(full)
        if key in seen:
            return
        seen.add(key)
        paths.append(full)

    add(sys.executable)
    add(_console_exe(sys.executable))
    # 通过 __PYVENV_LAUNCHER__ 激活 venv 时，sys.executable 可能是 venv 转发器路径，
    # 同时加入实际基准 Python（sys._base_executable / sys.base_prefix），避免探测受转发器影响
    try:
        add(getattr(sys, "_base_executable", ""))
    except Exception:
        pass
    try:
        add(Path(sys.base_prefix) / "python.exe")
    except Exception:
        pass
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
                proc = _run_capture([py_exe, "-0p"], timeout=8, env=_clean_env())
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
    seen = set()
    for path in _discover_python_paths():
        info = _probe_python(path)
        if not info:
            continue
        if info["version"] < MIN_VERSION or info["bits"] != 64:
            continue
        key = os.path.normcase(info["exe"])
        if key in seen:
            continue
        seen.add(key)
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
        preferred.sort(key=lambda x: (x["version"][:2] == PREFERRED_VENV_MINOR, x["version"]), reverse=True)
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


def _write_venv_cfg(venv_dir, base_exe, version_str):
    """把 pyvenv.cfg 原子重写到本机实际存在的基准 Python，复用原有 site-packages。"""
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
    target = Path(venv_dir) / "pyvenv.cfg"
    tmp = Path(venv_dir) / "pyvenv.cfg.tmp"
    tmp.write_text(content, encoding="utf-8")
    os.replace(str(tmp), str(target))


def _venv_has_deps(venv_dir, base_exe):
    return _verify_environment(base_exe, venv_dir)


def _is_lock_error(text):
    """文件被占用/权限不足类错误（常见于杀毒软件扫描、残留进程）。"""
    lowered = (text or "").lower()
    markers = (
        "winerror 32",
        "winerror 5",
        "winerror 13",
        "winerror 33",
        "另一个程序",
        "进程无法访问",
        "being used by another process",
        "permissionerror",
        "permission denied",
    )
    return any(marker in lowered for marker in markers)


def _is_retryable_install_error(text):
    """依赖安装的临时性错误：文件被占用或网络抖动。"""
    if _is_lock_error(text):
        return True
    lowered = (text or "").lower()
    markers = ("connection", "timed out", "timeout", "ssl", "proxy", "temporarily")
    return any(marker in lowered for marker in markers)


def _install_requirements(venv_dir, base_exe):
    """用基准 Python + 虚拟环境激活标记安装依赖（绕过可能失效的 venv 转发器）。

    首次在其他电脑安装依赖时，若遇到文件被占用（如重复启动/杀毒软件扫描）
    或网络短暂波动，自动等待后重试，避免一次失败就放弃。
    """
    args = [
        str(base_exe),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "--retries",
        "5",
        "--timeout",
        "60",
        "-r",
        str(PROJECT_ROOT / "requirements.txt"),
        "-r",
        str(PROJECT_ROOT / "requirements-ui.txt"),
    ]
    last_detail = ""
    for attempt in range(1, INSTALL_ATTEMPTS + 1):
        proc = _run_capture(args, timeout=1800, env=_venv_launch_env(venv_dir))
        if proc.returncode == 0:
            return
        last_detail = _tail(proc)
        _log("依赖安装第 %d/%d 次失败：%s" % (attempt, INSTALL_ATTEMPTS, last_detail))
        if attempt >= INSTALL_ATTEMPTS or not _is_retryable_install_error(last_detail):
            break
        time.sleep(INSTALL_RETRY_DELAY * attempt)
    if _is_lock_error(last_detail):
        last_detail += "\n提示：文件可能被杀毒软件或残留进程占用，请稍等片刻或重启电脑后重试。"
    raise RuntimeError("依赖安装失败（需要联网）：" + last_detail)


def _remove_tree(path):
    try:
        if Path(path).exists():
            shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def _build_staged_venv(base):
    """在临时目录创建全新环境并安装固定版本依赖，校验通过后再切换到 .venv_auto。

    - 不在正在使用的旧环境目录内直接 pip 安装，避免 WinError 32 文件占用；
    - 安装/校验失败不会破坏旧的 .venv_auto；
    - 切换到目标目录时先改名旧目录为备份，失败可还原；切换后再校验固定版本。
    """
    pid = os.getpid()
    staging = AUTO_VENV_DIR.with_name("%s.building-%d" % (AUTO_VENV_DIR.name, pid))
    backup = AUTO_VENV_DIR.with_name("%s.old-%d" % (AUTO_VENV_DIR.name, pid))
    # 清理之前异常退出留下的临时构建/备份目录
    try:
        for stale in AUTO_VENV_DIR.parent.glob(AUTO_VENV_DIR.name + ".building-*"):
            if stale != staging:
                _remove_tree(stale)
        for stale in AUTO_VENV_DIR.parent.glob(AUTO_VENV_DIR.name + ".old-*"):
            if stale != backup:
                _remove_tree(stale)
    except Exception:
        pass
    _remove_tree(staging)
    _remove_tree(backup)
    try:
        proc = _run_capture(
            [base["exe"], "-m", "venv", str(staging)],
            timeout=300,
            env=_clean_env(),
        )
        if proc.returncode != 0:
            raise RuntimeError("创建虚拟环境失败：" + _tail(proc))
        _install_requirements(staging, base["exe"])
        if not _verify_environment(base["exe"], staging):
            raise RuntimeError("依赖校验未通过：固定版本组件未能全部安装或导入")

        moved_old = False
        if AUTO_VENV_DIR.exists():
            try:
                os.replace(str(AUTO_VENV_DIR), str(backup))
                moved_old = True
            except OSError as exc:
                raise RuntimeError(
                    "旧运行环境 .venv_auto 正被占用，无法替换：%s。"
                    "请关闭其他正在运行的文档评估系统或重启电脑后重试。" % exc
                )
        try:
            os.replace(str(staging), str(AUTO_VENV_DIR))
        except OSError as exc:
            if moved_old and backup.exists():
                try:
                    os.replace(str(backup), str(AUTO_VENV_DIR))
                except OSError:
                    pass
            raise RuntimeError("切换到新运行环境失败：%s。请关闭占用该目录的程序后重试。" % exc)
        try:
            _write_venv_cfg(AUTO_VENV_DIR, base["exe"], base["version_str"])
        except OSError:
            pass
        if not _verify_environment(base["exe"], AUTO_VENV_DIR):
            _remove_tree(AUTO_VENV_DIR)
            if moved_old and backup.exists():
                try:
                    os.replace(str(backup), str(AUTO_VENV_DIR))
                except OSError:
                    pass
            raise RuntimeError("新运行环境切换后校验失败")
        _remove_tree(backup)
        _log("已在临时目录准备并切换到 .venv_auto（基准 Python %s）" % base["exe"])
        return base["exe"], AUTO_VENV_DIR
    finally:
        _remove_tree(staging)


def _ensure_environment():
    """返回 (基准 Python 路径, 虚拟环境目录)；无法准备时抛异常。"""
    errors = []
    # 1. 复用已有的 .venv / .venv_auto：按版本匹配本机 Python，修复 pyvenv.cfg 并校验固定版本依赖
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
        if _venv_has_deps(venv_dir, base["exe"]):
            _log("复用 %s（基准 Python %s，固定版本校验通过）" % (venv_dir.name, base["exe"]))
            return base["exe"], venv_dir
        errors.append("%s 依赖缺失或版本与固定要求不一致" % venv_dir.name)

    # 2. 没有可直接复用的完整环境时，用本机任意兼容 Python 在临时目录新建并校验后切换
    base = _find_python(None)
    if base is None:
        detail = "；".join(errors[-2:]) if errors else "未检测到 Python 3"
        raise RuntimeError(
            "未检测到可用的本机 64 位 Python 3.10+ 运行环境（推荐 Python 3.13）。"
            "请先安装 Python 后重新运行软件。\n" + detail
        )
    _show_message(
        "检测到本机 Python %s，正在准备运行环境并安装固定版本依赖"
        "（首次可能需要几分钟，请保持联网并耐心等待，期间请勿重复打开软件）…"
        % base["version_str"],
        error=False,
    )
    try:
        return _build_staged_venv(base)
    except Exception as exc:
        raise RuntimeError("自动准备运行环境失败：" + str(exc))


def _relaunch(base_exe, venv_dir):
    """使用已准备好的基准 Python（带虚拟环境激活标记）重新启动本入口。"""
    cmd = [str(base_exe), str(Path(__file__).resolve())] + sys.argv[1:]
    env = _venv_launch_env(venv_dir) if venv_dir else _clean_env()
    env[RELAUNCH_FLAG] = "1"
    kwargs = {"env": env}
    if _is_windows() and _is_running_windowless():
        kwargs["creationflags"] = CREATE_NO_WINDOW
        kwargs["stdin"] = subprocess.DEVNULL
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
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
        _log(traceback.format_exc())
        _show_message("程序启动失败：" + str(exc))
        return 1


def main() -> int:
    try:
        if os.environ.get(RELAUNCH_FLAG) == "1":
            return _run_ui()
        if not _acquire_instance_lock():
            _log("检测到已有实例或环境准备进程，本次启动跳过")
            _show_message(
                "文档评估系统已在运行，或正在首次准备运行环境（安装依赖可能需要数分钟）。\n"
                "请耐心等待已打开的窗口；如果暂时没有窗口，请等待安装完成后再查看，"
                "期间不要重复双击启动。",
                error=False,
            )
            return 0
        if _current_has_deps():
            return _run_ui()
        base_exe, venv_dir = _ensure_environment()
        return _relaunch(base_exe, venv_dir)
    except Exception as exc:  # 环境检测/准备失败时给出明确提示
        _log(traceback.format_exc())
        _show_message("程序启动失败：" + str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
