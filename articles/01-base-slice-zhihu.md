# 调大时间片并不一定能解决调度尾延迟

给 16ms 周期线程调尾延迟，常被建议调大基础时间片、调高 cgroup 权重。我在宿主机和 QEMU 里各测了一轮，两条建议都有条件：8 vCPU 上第一条成立，2 vCPU 上同一条让对照线程的 p99 从 4.1ms 升到 11.1ms；第二条在配额耗尽后完全失效，权重怎么调都是 75ms。

基础时间片（base slice）默认 700µs，代码里是 `sysctl_sched_base_slice`，debugfs 里是 `base_slice_ns`。内核按 CPU 数放大它：7.4 源码 `fair.c:212` 是 `factor = 1 + ilog2(cpus)`；但 16 核宿主 6.18 实测为 2.8ms（= 0.7ms × ilog2(16)），公式随版本变化，引用前以 debugfs 实测值为准。`cpu.max` 则是 quota/period 硬上限。

## 负载与三类误差

负载是一个 16ms 周期、每次 4ms 计算的线程，加一个 8ms 周期、0.5ms 计算的对照线程，另有 8 个空转进程（busy loop，一直占着 CPU 不做计算）抢 CPU。指标取唤醒超时 p50/p99，被调度次数读 `/proc/self/schedstat` 和非自愿上下文切换。

测量本身先排掉了三类误差：

- 第一轮样本数多出两个数量级，起因是 `period_ms / 1e6`：16ms 被当成 16µs
- 第二版 p99 冲到 987ms，起因是同进程线程空转抢 GIL，量到的是解释器
- 第三版子进程写的数据父进程看不见，改走管道

样本数超过期望两倍即中止。

[E1]

## 配额耗尽后，weight 分不到时间

宿主上父组 `cpu.max=400%`，两个子组各设权重：

| 条件 | agent p99 |
|---|---|
| 无配额，权重相同 | 0.067ms |
| 无配额，权重 10:1000 | 2.894ms |
| 有配额，权重相同 | 75ms |
| 有配额，权重 10:1000 | 76ms |

无配额时 weight 相差 43 倍；配额耗尽后四组全落 75ms。整组等下一个 100ms 周期，weight 在这段时间里分不到 CPU。**权重影响份额，不影响单次持有时长。**

## 基础时间片：8 vCPU 与 2 vCPU 的结论相反

QEMU 内写 debugfs 换档。8 vCPU、8 个空转进程：

| base slice | 每 burst 被调度次数 | agent p99 | 对照线程 p99 |
|---|---|---|---|
| 700µs | 2.62 | 1.07ms | 2.76ms |
| 2.8ms | 1.99 | 0.81ms | 0.89ms |
| 5ms | 1.00 | 0.31ms | 0.91ms |

时间片增大，agent 和对照线程都变好。把 vCPU 降到 2：

| base slice | agent p99 | 对照线程 p99 |
|---|---|---|
| 700µs | 2.1ms | 4.1ms |
| 2.8ms | 24.9ms | 7.9ms |
| 5ms | 18.0ms | 11.1ms |

对照线程的 p99 从 4.1ms 升到 11.1ms，随时间片单调上升。agent 的 p99 则从 24.9ms 降到 18.0ms；原因未查明，没有单独做对照。

> 同一个内核参数，在两组负载下给出相反方向的最优值。

「每 burst 被调度次数」不是内核直接输出：取 `/proc/self/schedstat` 的 timeslices 增量除以 burst 次数，读不到时退回非自愿上下文切换增量。

## 数据与复现

来源：本机实验目录，脚本与 CSV 原样保留。

- 配额与权重原始数据：`evidence/cgroup.csv`
- 基础时间片对照（8/2 vCPU）：`evidence/vm_slice.csv`
- 测量脚本：`workload.py`（唤醒延迟）、`p3_slice.py`（解析 sched_switch 量片长）
- 内核锚点：`fair.c:85`（默认 700µs）、`fair.c:212`（按 `1 + ilog2(cpus)` 放大）、`core.c:10186`（`cpu.max` 入口）

数据、测量脚本与完整流程都在 GitHub：https://github.com/soolaugust/sched-latency-notes

如果你在自己的机器上测过不同 slice 下的唤醒尾延迟，欢迎把配置和分位数贴出来，尤其是大小核混合的机器——x86 上没有这一层，我没法替你们下结论。

## 参考

- [E1] `w1/README.md`：测量误差记录
- [E2] `evidence/cgroup.csv`
- [E3] `evidence/vm_slice.csv`
- [E4] `w1/REAL_FRAME_PROTOCOL.md`
