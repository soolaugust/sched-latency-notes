# 移动端调度实测

一篇关于 Linux EEVDF 基础时间片与 cgroup 配额如何影响唤醒尾延迟的实测记录。

- 知乎：[调大时间片并不一定能解决调度尾延迟](https://zhuanlan.zhihu.com/p/2116146262689031992)
- 文章原文：[articles/01-base-slice.md](articles/01-base-slice.md)
- 架构篇：[为什么调参数解决不了移动端调度](articles/02-arch.md) · 知乎：https://zhuanlan.zhihu.com/p/2116147816028435831
- 交付篇：[原型跑通不等于能交付](articles/03-delivery.md) · 知乎：https://zhuanlan.zhihu.com/p/2116164324125426049
- 数据：`evidence/cgroup.csv`（配额/权重）、`evidence/vm_slice.csv`（基础时间片 8/2 vCPU）
- 脚本：`scripts/workload.py`（唤醒延迟测量）、`scripts/p3_slice.py`（sched_switch 片长解析）

## 复现

```bash
# 宿主：配额与权重
sudo python3 cgroup_lab.py --duration 4 --bg 16   # 见 cgroup_lab.py

# VM：改 base slice
qemu-system-x86_64 -kernel /boot/vmlinuz-... -initrd initrd.gz \
  -append "console=ttyS0 rdinit=/init" -nographic -smp 8 -m 2G -enable-kvm
```

## 结论

同一个内核参数在两组负载下给出相反方向的最优值：8 vCPU 上加大基础时间片双方都变好，2 vCPU 上对照线程 p99 从 4.1ms 升到 11.1ms。

## 前置条件

知乎发布走本机浏览器调试端口，先确认：

```bash
curl -s http://127.0.0.1:9223/json/version   # 有 JSON 才可用
msedge --remote-debugging-port=9223          # 没有则这样启动 Edge 并登录知乎
```

脚本连不上端口时以退出码 6 报错，不会打开任何标签页。
