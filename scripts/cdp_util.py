#!/usr/bin/env python3
"""CDP 端口预检；不通时自动重启 Edge（带调试端口，恢复上次会话）。

退出码 6 = 连不上且自动重启失败。
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request


def _probe(url):
    try:
        with urllib.request.urlopen(url + "/json/version", timeout=2) as r:
            return json.load(r).get("Browser", "unknown")
    except Exception:
        return None


def _autostart(port):
    edge = shutil.which("msedge") or "/opt/microsoft/msedge/msedge"
    if not os.path.exists(edge):
        return False
    subprocess.run(["pkill", "-x", "msedge"], check=False)
    time.sleep(1.5)
    profile = os.environ.get("EDGE_PROFILE", os.path.expanduser("~/.config/msedge-cdp"))
    subprocess.Popen(
        [edge, f"--remote-debugging-port={port}", f"--user-data-dir={profile}", "--restore-last-session"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return True


def ensure_cdp(url=None, hint=""):
    url = url or os.environ.get("CDP_URL", "http://127.0.0.1:9223")
    browser = _probe(url)
    if browser:
        return url, browser

    port = url.rsplit(":", 1)[-1]
    if os.environ.get("CDP_AUTOSTART", "1") == "1" and url.startswith("http://127.0.0.1"):
        print(f"CDP 端口 {port} 不通，重启 Edge（恢复上次会话）…", file=sys.stderr)
        _autostart(port)
        for _ in range(20):
            time.sleep(1)
            browser = _probe(url)
            if browser:
                print("Edge 已就绪", file=sys.stderr)
                return url, browser

    print(
        f"CDP 不可用：{url}\n"
        f"手动启动：msedge --remote-debugging-port={port}\n"
        f"或设置环境变量 CDP_URL 指向现有调试端口。\n{hint}",
        file=sys.stderr,
    )
    sys.exit(6)


if __name__ == "__main__":
    u, b = ensure_cdp()
    print("ok", u, b)
