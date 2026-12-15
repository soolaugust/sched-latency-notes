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
    ap.add_argument("--edit-url", default="", help="编辑已发布文章：到该 URL 全选替换后点更新")
    args = ap.parse_args()

    raw = open(args.md, encoding="utf-8").read()
    if not args.dry_run and "github.com/" not in raw:
        print("拒绝发布：文章内没有 GitHub 链接（流程要求先有仓库，再发文章）", file=sys.stderr)
        sys.exit(5)
    html = md_to_html(args.md)
    title = args.title or open(args.md, encoding="utf-8").readline().strip().lstrip("# ").strip()
    to_clipboard(html)

    from cdp_util import ensure_cdp
    ensure_cdp(CDP, hint="知乎自动发布依赖 Edge 的登录态，端口必须可用")
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp(CDP)
        ctx = b.contexts[0] if b.contexts else b.new_context()
        page = ctx.new_page()

        def bye(code=0):
            try: page.close()
            except Exception: pass
            sys.exit(code)

        target = args.edit_url or "https://zhuanlan.zhihu.com/write"
        page.goto(target, wait_until="domcontentloaded", timeout=25000)
        page.wait_for_timeout(2500)
        if "signin" in page.url or "login" in page.url:
            print("未登录知乎", file=sys.stderr)
            bye(2)

        # 标题
        ta = page.locator("textarea").first
        ta.click()
        ta.fill(title)

        # 正文：点进 contenteditable 后 Ctrl+V
        ed = page.locator("div[contenteditable='true']").first
        ed.click()
        if args.edit_url:
            page.keyboard.press("Control+A")
        page.keyboard.press("Control+V")
        page.wait_for_timeout(3500)
        body = ed.inner_text()
        expect = len(re.sub(r"\s", "", re.sub(r"[#*`>|\-]", "", raw)))
        if len(re.sub(r"\s", "", body)) < 0.6 * expect:
            print(f"正文注入失败：len={len(body)}, expect≈{expect}", file=sys.stderr)
            bye(3)
        print(f"正文已注入 {len(body)} 字符，标题：{title}")

        if args.dry_run:
            print("dry-run：跳过发布")
            return

        # 发布/更新：按钮文本带零宽字符，改用归一化后的精确匹配
        def click_btn(words):
            return page.evaluate(
                """(words) => {
                    const norm = t => (t||'').replace(/\u200b/g,'').trim();
                    const bs=[...document.querySelectorAll('button')].filter(b=>words.includes(norm(b.textContent)));
                    if(!bs.length) return false; bs[bs.length-1].click(); return true;
                }""", words)

        words = ["更新", "发布"] if args.edit_url else ["发布"]
        if not click_btn(words):
            print("找不到发布按钮", file=sys.stderr)
            sys.exit(3)
        page.wait_for_timeout(2500)
        # 弹窗确认（可能没有）
        click_btn(["发布", "确定", "更新"])
        page.wait_for_timeout(1500)

        page.wait_for_timeout(4000)
        url = page.url
        ok = "/edit" not in url or "成功" in page.content()
        print(f"result: {'published' if ok else 'unknown'} url={url}")
        bye(0)
        if not ok:
            print("发布可能未完成，请到知乎个人主页确认", file=sys.stderr)
            bye(4)


if __name__ == "__main__":
    main()
