firmware-V14.0 — ticker Python回调默认延后执行
日期：2026-10-14；基线：V13.0；板卡：WEACTSTUDIO_MINI_STM32H743。

目的：让ticker.callback(fn)中的Python列表、字典、字符串、浮点运算等可以分配堆内存。
不是解除硬中断GC锁，而是保留硬中断C采集，将Python用户回调交给VM调度器。

快速使用：
    pit.callback(fn)                       # 默认soft，max_pending=64
    pit.callback(fn, hard=False, max_pending=128)
    pit.callback(fn, hard=True)            # 显式旧硬中断模式，仍禁止堆分配
    pit.callback(None)                     # 禁用回调、取消旧积压，C采集继续
    pit.stats()                           # 前台读取诊断字典

先运行examples/18_ticker_soft_alloc.py，再运行19_ticker_soft_lifecycle.py。
20_ticker_hard_explicit.py展示旧模式。真实Ctrl+D测试步骤见19末尾注释。
烧录前自行备份板上文件；本次不自动烧录。BIN起始地址0x08000000。

重要：
- 默认回调执行时机改变：不再保证与C采集同一时刻执行，没有硬实时截止时间保证。
- 延后回调运行时硬件中断仍可执行，但会占用Python VM，其他Python任务不能并行执行。
- C采集完成后登记通知，一次调度只处理一次通知，不以布尔标志合并通知。
- max_pending范围1..65535；满时丢弃最新通知并增加dropped。不会无限分配任务对象。
- 全局调度队列满时保留pending，下一个定时器中断重试，schedule_full记录失败次数。
- pending只保存次数，不保存每次传感器数据。get()读取当前缓存；不是逐帧数据队列。
- stop()取消尚未执行的积压，不保证排空；已经开始执行的回调不会被强制中断。
- start()及callback()创建新会话并重置回调统计；旧排队任务不得调用新会话。
- 回调出现未捕获异常时，禁用该Python回调并取消其积压；C采集继续。重新callback(fn)可恢复。
- hard=True异常仍沿用底层硬中断规则，可能导致整个定时中断被禁用；不要在其中打印/分配。
- 本版未修改TOF算法、引脚、定时器默认分配；完整继承V13清理流程。

文件：source是25文件覆盖快照，不是完整MicroPython仓库。
SOURCE_CHANGES.patch是相对V13的修改；SOURCE_SHA256SUMS.txt核对完整快照。
BOOT_REPL_MESSAGE.txt说明应用欢迎语/REPL固件横幅/启动诊断各自的修改位置。
VALIDATION.txt记录实际执行的验证和未做的实物验收；不能把主机模拟当作上板通过。
