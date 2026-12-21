# -*- coding: utf-8 -*-
"""
launcher.py
桌面版启动器：启动本地服务并自动打开浏览器。

支持通过环境变量 DOC_EVAL_PORT 指定端口（默认 5000），
便于打包后测试或与已运行的开发服务区分。
"""

import os
import sys
import threading
import webbrowser

# 保证打包后能找到同目录下的 app 与 config 模块
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app as webapp  # noqa: E402  （必须在 sys.path 设置后导入）


def open_browser(url: str, delay: float = 1.5) -> None:
    """延迟打开浏览器，等待服务就绪。"""
    import time
    time.sleep(delay)
    try:
        webbrowser.open(url)
    except Exception as exc:  # 无浏览器环境时不影响服务运行
        print(f"[提示] 自动打开浏览器失败，请手动访问：{url}（{exc}）")


def main() -> None:
    port = int(os.environ.get("DOC_EVAL_PORT", "5000"))
    url = f"http://127.0.0.1:{port}"

    print("=" * 64)
    print("  大模型生成文档评估系统  ·  桌面版")
    print("=" * 64)
    print(f"  服务地址：{url}")
    print("  浏览器将自动打开；若未打开，请手动复制上方地址访问。")
    print("  关闭此窗口即可退出程序。")
    print("=" * 64)

    threading.Thread(target=open_browser, args=(url,), daemon=True).start()
    webapp.app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
