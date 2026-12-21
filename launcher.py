# -*- coding: utf-8 -*-
"""
launcher.py
桌面版入口：直接启动 PySide6 软件（不再拉起本地网页服务）。

由 launcher.c 编译出的 `文档评估系统.exe` 调用，也可直接运行：
    python launcher.py
"""

import sys


def main() -> int:
    from desktop_app import main as run_app

    return run_app()


if __name__ == "__main__":
    raise SystemExit(main())
