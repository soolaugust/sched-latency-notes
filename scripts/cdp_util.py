#!/usr/bin/env python3
"""CDP 端口检查：连不上就给出可执行的修复命令，而不是抛 Playwright 栈。"""
import json
import os
import sys
import urllib.request


def ensure_cdp(url=None, hint=""):
    url = url or os.environ.get("CDP_URL", "http://127.0.0.1:9223")
    try:
        with urllib.request.urlopen(url + "/json/version", timeout=2) as r:
            data = json.load(r)
        return url, data.get("Browser", "unknown")
    except Exception:
        port = url.rsplit(":", 1)[-1]
        print(
            f"CDP 不可用：{url}\n"
            f"需要浏览器带调试端口启动，例如：\n"
            f"  msedge --remote-debugging-port={port}\n"
            f"或设置环境变量 CDP_URL 指向现有调试端口。\n"
            f"{hint}",
            file=sys.stderr,
        )
        sys.exit(6)


if __name__ == "__main__":
    u, b = ensure_cdp()
    print("ok", u, b)
