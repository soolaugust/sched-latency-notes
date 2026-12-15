#!/usr/bin/env python3
"""周期性唤醒延迟测量（可在 host / cgroup scope / guest 中运行）。

每个测量线程按固定周期 sleep，记录唤醒超时（实际间隔 - 期望），
输出 p50/p99/p999。背景线程数用于制造 CPU 竞争。

用法:
  python3 workload.py --period-ms 16 --duration 6 --threads 4 --bg 8
输出: 一行 JSON
"""
import argparse
import json
import sys
import os
import multiprocessing as mp
import threading
import time
import ctypes as _c
try:
    _c.CDLL(None).prctl(15, b"agentwk", 0, 0, 0)  # PR_SET_NAME
except Exception:
    pass



def measure(period_ms, duration_s, stop_at, burst_us=0):
    period = period_ms / 1000.0   # ms -> s（原来写 1e6，实际跑的是 16µs 周期）
    errs = []
    nxt = time.monotonic() + period   # 绝对截止时间：burst 不累积成漂移
    while time.monotonic() < stop_at:
        time.sleep(max(0.0, nxt - time.monotonic()))
        wake = time.monotonic()
        errs.append(wake - nxt)       # 只记调度唤醒超时
        # 模拟唤醒后的计算 burst（解码/渲染/读屏处理）
        if burst_us:
            end = time.perf_counter() + burst_us / 1e6
            while time.perf_counter() < end:
                pass
        nxt += period
    return errs


def busy(stop_at):
    x = 0
    while time.monotonic() < stop_at:
        for _ in range(10000):
            x += 1


def pct(vals, q):
    if not vals:
        return None
    s = sorted(vals)
    i = min(len(s) - 1, int(q * len(s)))
    return round(s[i] * 1000, 3)  # ms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--period-ms", type=float, default=16)
    ap.add_argument("--assert-period", action="store_true")
    ap.add_argument("--duration", type=float, default=6)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--bg", type=int, default=0)
    ap.add_argument("--burst-us", type=int, default=0, help="唤醒后计算 burst 微秒数")
    ap.add_argument("--pin", action="store_true", help="所有测量线程绑同一 CPU（测唤醒落点影响）")
    a = ap.parse_args()

    if a.pin:
        os.sched_setaffinity(0, {0})

    stop_at = time.monotonic() + a.duration
    # 背景负载必须用独立进程：Python 线程里的忙循环会抢 GIL，测到的是解释器不是调度器
    bg = [mp.Process(target=busy, args=(stop_at,), daemon=True) for _ in range(a.bg)]
    for p in bg:
        p.start()

    # 测量线程必须是独立进程：同进程多线程会抢 GIL，burst 会虚增唤醒超时（第二次踩）
    with mp.Pool(processes=a.threads) as pool:
        results = pool.starmap(measure, [(a.period_ms, a.duration, stop_at, a.burst_us)] * a.threads)

    allv = [v for r in results for v in r]
    expected = a.threads * a.duration / (a.period_ms / 1000.0)
    if len(allv) > 2 * expected:
        print(f"[SANITY] 样本数异常: n={len(allv)}, 期望≈{expected:.0f}（周期单位疑似错误）", file=sys.stderr)
        sys.exit(3)
    if len(allv) < 0.5 * expected:
        print(f"[WARN] 样本数偏少: n={len(allv)}, 期望≈{expected:.0f}（怀疑被饿死，记录 n 供判读）", file=sys.stderr)
    print(json.dumps({
        "period_ms": a.period_ms, "bg": a.bg, "threads": a.threads, "burst_us": a.burst_us, "pin": a.pin,
        "n": len(allv),
        "p50_ms": pct(allv, 0.50), "p99_ms": pct(allv, 0.99),
        "p999_ms": pct(allv, 0.999), "max_ms": round(max(allv) * 1000, 3) if allv else None,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
