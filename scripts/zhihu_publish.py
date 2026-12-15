#!/usr/bin/env python3
"""知乎全自动发布：打开写文章页 → 填标题 → 粘贴富文本 → 点发布。

前置：Edge 以 --remote-debugging-port=9223 运行，且知乎已登录（z_c0 cookie）。
限制：知乎无发布 API，本脚本走 CDP 驱动真实浏览器，风控等同手动操作；
      内容格式以粘贴的 HTML 为准，脚本发布前会检查正文是否注入成功。

用法：
  python3 zhihu_publish.py --md 文章.md [--title 标题] [--dry-run]
退出码：0 成功；2 未登录；3 页面结构不符/注入失败；4 发布超时
"""
import argparse
import re
import subprocess
import sys

import markdown

CDP = "http://127.0.0.1:9223"


def md_to_html(path):
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"^\[E\d+\]\s*$", "", text, flags=re.M)
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def to_clipboard(html):
    p = subprocess.Popen(["xclip", "-selection", "clipboard", "-t", "text/html"],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    p.stdin.write(html.encode())
    p.stdin.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--dry-run", action="store_true", help="注入并检查，不点发布")
    args = ap.parse_args()

    html = md_to_html(args.md)
    title = args.title or open(args.md, encoding="utf-8").readline().strip().lstrip("# ").strip()
    to_clipboard(html)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        ctx = b.contexts[0] if b.contexts else b.new_context()
        page = ctx.new_page()
        page.goto("https://zhuanlan.zhihu.com/write", wait_until="domcontentloaded", timeout=25000)
        page.wait_for_timeout(2500)
        if "signin" in page.url or "login" in page.url:
            print("未登录知乎", file=sys.stderr)
            sys.exit(2)

        # 标题
        ta = page.locator("textarea").first
        ta.click()
        ta.fill(title)

        # 正文：点进 contenteditable 后 Ctrl+V
        ed = page.locator("div[contenteditable='true']").first
        ed.click()
        page.keyboard.press("Control+V")
        page.wait_for_timeout(3500)
        body = ed.inner_text()
        if len(body) < 300 or "2.894" not in body:
            print(f"正文注入失败：len={len(body)}", file=sys.stderr)
            sys.exit(3)
        print(f"正文已注入 {len(body)} 字符，标题：{title}")

        if args.dry_run:
            print("dry-run：跳过发布")
            return

        # 发布
        pub = page.get_by_text("发布", exact=True)
        if not pub.count():
            print("找不到发布按钮", file=sys.stderr)
            sys.exit(3)
        pub.first.click()
        page.wait_for_timeout(2000)

        # 发布设置弹窗里可能还有一次「发布」
        for _ in range(2):
            modal_pub = page.locator("[class*='Modal'] button, [class*='modal'] button").filter(has_text="发布")
            if modal_pub.count():
                modal_pub.last.click()
                page.wait_for_timeout(3000)
                break
            page.wait_for_timeout(1000)

        page.wait_for_timeout(4000)
        url = page.url
        ok = "/edit" not in url or "发布成功" in page.content()
        print(f"result: {'published' if ok else 'unknown'} url={url}")
        if not ok:
            print("发布可能未完成，请到知乎个人主页确认", file=sys.stderr)
            sys.exit(4)


if __name__ == "__main__":
    main()
