# -*- coding: utf-8 -*-
"""
launcher.py
桌面版入口：直接启动 PySide6 软件（不再拉起本地网页服务）。

由 launcher.c 编译出的 `文档评估系统.exe` 调用，也可直接运行：
    python launcher.py
"""

import sys


def _show_startup_error(message: str) -> None:
    """无控制台模式下启动失败时弹窗提示，避免静默退出。"""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, "文档评估系统", 0x10)
            return
        except Exception:
            pass
    sys.stderr.write(message + "\n")


def main() -> int:
    try:
        from ui.app import main as run_app

        return run_app()
    except Exception as exc:  # 启动阶段依赖缺失/导入失败等
        _show_startup_error(f"程序启动失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
