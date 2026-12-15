#!/usr/bin/env python3
"""P3：测量 4ms burst 的实际 on-CPU 片长（验证 base slice 是否把 burst 切开）。

做法：trace sched_switch，统计 agentwk 的连续 on-CPU 段时长。
预测 P3：若片长 p50 远小于 4ms（≈0.7ms 量级），说明 burst 被切片；
若 p50≈4ms，说明一次跑完，瓶颈可能不在片长。
"""
import re
import statistics
import subprocess
import sys
import time
import os

HERE = os.path.dirname(os.path.abspath(__file__))
WL = os.path.join(HERE, "workload.py")
BUSY = os.path.join(HERE, "busy.py")
DAT = "/tmp/p3_trace.dat"


def main():
    dur = 5
    # 1) 起背景负载
    bg = [subprocess.Popen([sys.executable, BUSY], stdout=subprocess.DEVNULL) for _ in range(32)]
    # 2) 起 tracing（需要 root，调用方用 sudo）
    tr = subprocess.Popen(["trace-cmd", "record", "-e", "sched_switch", "-o", DAT,
                           "sleep", str(dur + 1)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    wl = subprocess.Popen([sys.executable, WL, "--period-ms", "16", "--duration", str(dur),
                           "--threads", "2", "--bg", "0", "--burst-us", "4000"],
                          stdout=subprocess.DEVNULL)
    wl.wait()
    tr.wait()
    for p in bg:
        p.kill()
    # 3) 解析
    if len(sys.argv) > 1:      # 复用已有 report，免重新 trace
        rep = open(sys.argv[1], errors="replace").read()
    else:
        subprocess.run(["trace-cmd", "report", "-i", DAT], stdout=open("/tmp/p3rep.txt","w"), stderr=subprocess.DEVNULL)
        rep = open("/tmp/p3rep.txt", errors="replace").read()
    start = {}
    slices = []
    for line in rep.splitlines():
        m = re.search(r"sched_switch:\s+(\S+):(\d+)\s+\[\d+\]\s+\S+\s+==>\s+(\S+):(\d+)", line)
        if not m:
            continue
        ts = re.search(r"(\d+\.\d+):", line)
        if not ts:
            continue
        t = float(ts.group(1))
        prev, nextc = m.group(1), m.group(3)
        if prev == "agentwk":
            pid = m.group(2)
            if pid in start:
                slices.append(t - start.pop(pid))
        if nextc == "agentwk":
            start[m.group(4)] = t
    if not slices:
        print("no slices parsed"); sys.exit(1)
    slices.sort()
    def q(p): return round(slices[int(p * (len(slices) - 1))] * 1000, 3)
    print(f"n={len(slices)} p50={q(.5)}ms p90={q(.9)}ms p99={q(.99)}ms max={round(slices[-1]*1000,3)}ms")
    print("P3 判读：片长 p50 远小于 4ms → burst 被切片；≈4ms → 一次跑完")


if __name__ == "__main__":
    main()
