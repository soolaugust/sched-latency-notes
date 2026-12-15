#!/usr/bin/env python3
"""知乎半自动发布：开写文章页 + 填标题 + 正文放剪贴板，不点发布。

为什么半自动：知乎没有发布 API，自动点发布有风控风险；编辑器对 Markdown 支持
不稳定，粘贴富文本后由人检查再发最稳。

用法：
  python3 zhihu_halfauto.py --md 文章.md [--title 标题] [--cdp http://127.0.0.1:9223]
退出码：0 成功；2 未登录知乎；3 页面结构变化（需人工）
"""
import argparse
import re
import subprocess
import sys

import markdown


def md_to_html(path):
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"^\[E\d+\]\s*$", "", text, flags=re.M)  # 去掉纯锚点行
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def to_clipboard(html):
    # xclip 默认常驻做选区 owner，run() 会一直等；用 Popen 让它自己活着
    p = subprocess.Popen(["xclip", "-selection", "clipboard", "-t", "text/html"],
                         stdin=subprocess.PIPE, start_new_session=True)
    p.stdin.write(html.encode())
    p.stdin.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--cdp", default="http://127.0.0.1:9223")
    args = ap.parse_args()

    html = md_to_html(args.md)
    title = args.title
    if not title:
        first = open(args.md, encoding="utf-8").readline().strip()
        title = first.lstrip("# ").strip()
    to_clipboard(html)
    print(f"已把渲染后的正文放到剪贴板（{len(html)} 字符）")

    from cdp_util import ensure_cdp
    ensure_cdp(args.cdp, hint="知乎自动发布依赖 Edge 的登录态，端口必须可用")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(args.cdp)
        ctx = b.contexts[0] if b.contexts else b.new_context()
        page = ctx.new_page()
        page.goto("https://zhuanlan.zhihu.com/write", wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(2500)
        if "signin" in page.url or "login" in page.url:
            print("未登录知乎：请在 Edge 里打开 https://www.zhihu.com 扫码登录后重跑", file=sys.stderr)
            sys.exit(2)
        filled = False
        for sel in ["textarea[placeholder*='标题']", "input[placeholder*='标题']",
                    "textarea", ".WriteIndex-titleInput textarea"]:
            try:
                el = page.locator(sel).first
                if el.count() and el.is_visible():
                    el.click()
                    el.fill(title)
                    filled = True
                    break
            except Exception:
                continue
        print("标题" + ("已填入：" + title if filled else "未自动填入（选择器可能变了），请手动填"))
        print("正文：在编辑器正文区按 Ctrl+V 粘贴（剪贴板已是富文本 HTML），检查表格/代码块后手动点发布。")
        if not filled:
            sys.exit(3)


if __name__ == "__main__":
    main()
