#!/usr/bin/env python3
"""公众号每日候选选择器（2026-12-15 固化）。

规则：
- 知乎无次数限制：文章过门后先发知乎，再登记 status="wechat_backup" 进备选池。
- 公众号每天只有 1 篇：每天发之前从 backup 中选：
  1) 有知乎指标的反馈分高者优先：
     feedback_score = reads + upvotes*10 + comments*5 + favorites*3
  2) 指标相同，或都还没有数据 → quality_score 最高者
- 选中后用 --mark-sent 标记移出备选；知乎数据用 --set-metrics 回填。

用法：
  python3 scripts/wechat_pick.py
  python3 scripts/wechat_pick.py --set-metrics 05-lag-idle-throttle --reads 120 --upvotes 5
  python3 scripts/wechat_pick.py --mark-sent 05-lag-idle-throttle --url https://mp.weixin.qq.com/s/...
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CAND_FILE = os.path.join(ROOT, "wechat_candidates.json")
WEIGHTS = {"reads": 1, "upvotes": 10, "comments": 5, "favorites": 3}
METRIC_KEYS = tuple(WEIGHTS)


def feedback_score(metrics: dict | None) -> int | None:
    if not isinstance(metrics, dict):
        return None
    if any(metrics.get(k) is not None for k in METRIC_KEYS):
        return sum((metrics.get(k) or 0) * w for k, w in WEIGHTS.items())
    return None


def pick(candidates: list[dict]) -> tuple[dict | None, str]:
    rows = [c for c in candidates if c.get("status") == "wechat_backup"]
    if not rows:
        return None, "备选池为空"

    def key(c):
        fs = feedback_score(c.get("zhihu_metrics"))
        return (fs is not None, fs if fs is not None else -1,
                c.get("quality_score") or 0, c.get("zhihu_published_at") or "", c.get("id", ""))

    best = max(rows, key=key)
    fs = feedback_score(best.get("zhihu_metrics"))
    max_fs = max((feedback_score(c.get("zhihu_metrics")) or -1) for c in rows)
    if fs is not None and fs >= max_fs:
        tied = [c for c in rows if (feedback_score(c.get("zhihu_metrics")) or -1) == fs]
        if len(tied) > 1:
            reason = f"知乎反馈分 {fs} 并列，按 quality_score 选最高（{best.get('quality_score')}）"
        else:
            reason = f"知乎反馈分最高（{fs}）"
    else:
        reason = f"知乎反馈相同或暂无数据，取 quality_score 最高（{best.get('quality_score')}）"
    return best, reason


def load():
    return json.load(open(CAND_FILE, encoding="utf-8"))


def save(d):
    d["updated_at"] = date.today().isoformat()
    with open(CAND_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")


def self_check():
    rows = [
        {"id": "a", "status": "wechat_backup", "zhihu_metrics": {"reads": 100}, "quality_score": 9},
        {"id": "b", "status": "wechat_backup", "zhihu_metrics": {"reads": 50, "upvotes": 10}, "quality_score": 4},
        {"id": "c", "status": "wechat_backup", "zhihu_metrics": {"reads": None}, "quality_score": 8},
        {"id": "d", "status": "wechat_published", "zhihu_metrics": {"reads": 9999}, "quality_score": 10},
    ]
    b, r = pick(rows)
    assert b["id"] == "b" and "反馈分" in r, (b, r)
    rows[1]["zhihu_metrics"] = {"reads": 100}
    b, r = pick(rows)
    assert b["id"] == "a" and "quality_score" in r, (b, r)
    for row in rows:
        row["zhihu_metrics"] = {"reads": None}
    b, r = pick(rows)
    assert b["id"] == "a" and "quality_score" in r, (b, r)
    print("self-check ok")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-check", action="store_true")
    ap.add_argument("--set-metrics", metavar="ID")
    ap.add_argument("--mark-sent", metavar="ID")
    ap.add_argument("--url", default="")
    for k in METRIC_KEYS:
        ap.add_argument(f"--{k}", type=int, default=None)
    args = ap.parse_args()

    if args.self_check:
        self_check()
        return
    d = load()
    cands = d.get("candidates", [])
    if args.set_metrics:
        c = next((x for x in cands if x.get("id") == args.set_metrics), None)
        if not c:
            raise SystemExit(f"未找到候选：{args.set_metrics}")
        m = c.setdefault("zhihu_metrics", {})
        for k in METRIC_KEYS:
            v = getattr(args, k)
            if v is not None:
                m[k] = v
        save(d)
        print(f"已回填 {c['id']} 知乎指标：{m}")
        return
    if args.mark_sent:
        c = next((x for x in cands if x.get("id") == args.mark_sent), None)
        if not c:
            raise SystemExit(f"未找到候选：{args.mark_sent}")
        c["status"] = "published_wechat"
        c["wechat_url"] = args.url or None
        c["wechat_published_at"] = date.today().isoformat()
        save(d)
        print(f"已标记公众号已发：{c['id']} {c['wechat_url'] or ''}")
        return

    best, reason = pick(cands)
    if not best:
        raise SystemExit(reason)
    print(json.dumps({"pick": best, "reason": reason}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()