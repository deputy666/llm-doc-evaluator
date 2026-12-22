# -*- coding: utf-8 -*-
"""
文档评估系统 · 便携版入口。

由 `文档评估系统.exe` 调用 `<软件目录>\\python\\pythonw.exe main.py`，
也可直接用软件自带的 Python 运行：
    python\\python.exe main.py

运行时与依赖全部随软件分发，不读取系统 Python、不联网、不创建虚拟环境。
"""

from __future__ import annotations

import ctypes
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

ERROR_STEM = "launcher_error"
STATE_ID = os.environ.get("DOC_EVAL_STATE_ID", "main")


def _state_dir() -> Path:
    override = os.environ.get("DOC_EVAL_CONFIG_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    return Path(base) / "DocEvaluator" if base else Path.home() / ".doc_evaluator"


def _fail(message: str) -> int:
    """写入错误文件供 C 启动器读取，并弹窗提示（隐藏控制台时也能看到原因）。"""
    try:
        folder = _state_dir()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{ERROR_STEM}-{STATE_ID}.txt").write_text(message, encoding="utf-8")
    except OSError:
        pass
    if sys.platform == "win32":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, "文档评估系统 · 启动失败", 0x10)
        except Exception:
            pass
    return 1


def main() -> int:
    try:
        from ui.app import main as run_app

        return run_app()
    except Exception as exc:
        traceback.print_exc()
        return _fail("程序启动失败：" + str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
