# CPU 空闲过，任务的 lag 就该清零吗

上游 20 个补丁的 EEVDF 系列正在讨论“CPU 空闲过就清掉任务正 lag”的规则。我在一套 v4 补丁上做了单核 QEMU + cgroup2 `cpu.max` 实测：patch 5 的 `rq->curr == rq->idle` 分支排在 `vlag_seq` 检查之前，即使打上 `tg_unthrottle_up()` 的修补，被限流的任务在 unthrottle 时仍会丢掉 lag。

## 机制：lag 记录欠账，idle_seq 记录空闲

EEVDF 用 `lag` 记录任务相对“应得 CPU 时间”的差额：正 lag 表示之前没得到足够服务，醒来排队时优先；负 lag 表示已经多跑了。任务睡眠时会把当前 lag 存下来。上游 `[PATCH 00/20 v4] Improving latency of short slice tasks` 的 patch 3–5 增加 `cfs_rq->idle_seq`：在 `__dequeue_task()` 里当 `rq->nr_running` 归零时递增；`update_entity_lag()` 把当时的 `idle_seq` 存进 `se->vlag_seq`；唤醒入队时若两者不等，就把 `se->vlag` 清零。[E1][E2]

patch 5 又加了一条捷径：`clear_entity_local_lag()` 里若 `rq->curr == rq->idle`，直接清零并返回，连 `vlag_seq` 都不看。[E2]

## 三个还没有定论的问题

同一 thread 里三个人从不同角度卡住了这套规则。[E1]

| 提出者 | 问题 | 现状 |
|---|---|---|
| Tim Chen | `idle_seq` 只在 fair 出队且 `rq->nr_running==0` 时加：nice/sched_setattr 这类瞬时 dequeue 会误加；fair 任务睡着时 RT/DL 在跑、之后 RT 离开才 idle 的会漏加 | Vincent 说在两套条件间反复权衡，尚未定 |
| Prateek Nayak | 被 cgroup 配额限流（throttled）的任务不是睡眠，它一直在等 CPU，unthrottle 时不该丢 lag | Vincent 回了 `Fair enough` |
| Kayra Cizmeci | 在 `tg_unthrottle_up()` 入队前把 `p->se.vlag_seq = rq->cfs.idle_seq`，避开跨 CPU 计数器比较 | 作为修补提案贴出，等人验证 |

## 补丁之间的冲突：patch 5 先于 vlag_seq

把 v4 全系列应用到 7.4-rc6 树后，`clear_entity_local_lag()` 的顺序是：`vlag == 0` 返回 → `rq->curr == rq->idle` 清零 → `ENQUEUE_MIGRATED` 返回 → `vlag_seq != idle_seq` 清零。Kayra 的修补只能让最后一条比较相等，挡不住前面的 idle 捷径。[E2]

单 vCPU QEMU、cgroup2 `cpu.max=10000 100000`、两个空转进程的消息里，unthrottle 时 `curr_is_idle=1`、`seq` 已被改成 `idle_seq=3`，随后仍走了 idle 分支：[E3]

```
DBG unthrottle pid=69 comm=init curr_is_idle=1 vlag=35944 seq=0 idle_seq=3
DBG clear_local pid=69 comm=init reason=idle vlag=35944 seq=3 idle_seq=3 flags=1
DBG after_unthrottle pid=69 comm=init vlag=0
```

这也给出一个可证伪的修补方向：如果接受 Prateek 的观点，idle 捷径需要豁免 unthrottle 入队，或让 `clear_entity_local_lag()` 区分“睡醒”与“被限流后放回”。[E3]

## 移动端：配额限流时才会有这个边界

在一台 root 的 Android 17 设备（内核 `6.18.21-android17`，8 核）上，`/dev/cpuctl` 所有组的 `cpu.cfs_quota_us` 默认都是 `-1`，靠 `cpu.shares` 与 cpuset 隔离；但手工新建 cgroup 设 `5ms/100ms` 配额后，16ms 周期探针的唤醒超时 p99 从基线的 8.5ms 变成 51.5ms，`nr_throttled=30`。[E4]

这说明配额一旦用于限流，throttle→unthrottle 点会频繁出现；若厂商用配额做后台限制或热控降档，lag 在限流点的语义会直接参与线程抢占排序。这个前提在各厂商并不一致，需要用具体机型配置验证。[E4]

## 现在的状态

v4 系列没有进入 mainline 7.4-rc7，idle_seq 与 throttle lag 的结论都还在 thread 里。[E5] 上述实测只覆盖 patch 3–5 的模拟场景，未做真机内核替换与真机 trace；被限流任务“该不该保留 lag”仍是待验证的设计判断，不是已定结论。[E3][E4]

## 数据与复现

来源：本仓库 `evidence/`、探针源码 `scripts/dev_agent.c`，上游 thread 原文也随仓库保留。[E1][E4]

- 上游 thread 归档：`evidence/vincent-v4.mbox`
- QEMU 探针输出：`evidence/v4_idle_throttle_probe_20261215.txt`
- 真机探针输出：`evidence/device_probe_20261215.txt`
- 探针源码：`scripts/dev_agent.c`

数据、探针与 thread 原文都在 GitHub：https://github.com/soolaugust/sched-latency-notes

如果你在移动端配额或热控里碰到过类似的 throttle 行为，欢迎把配置和 trace 贴出来一起对。

## 参考

- [E1] `evidence/vincent-v4.mbox`（2026-12-11~15 thread，56 条）；原 thread：`https://lore.kernel.org/sched-ext/ayAUZrRcVaOU1I3L@scheduler.schedules/`
- [E2] 同 mbox 中 `[PATCH 03/20 v4]` / `[PATCH 05/20 v4]` diff；上游系列：`https://lore.kernel.org/sched-ext/20261211141119.1442608-1-vincent.guittot@linaro.org/`
- [E3] `evidence/v4_idle_throttle_probe_20261215.txt`
- [E4] `evidence/device_probe_20261215.txt`；探针源码 `scripts/dev_agent.c`
- [E5] `linux-tuna` 7.4-rc7 `0c2bc7e77`（2026-12-13）