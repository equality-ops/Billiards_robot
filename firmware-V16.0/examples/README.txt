V16 保留的 V15 直连示例（先只接一只 TOF，断开 TCA）：
21_tof_direct_scan.py：100kHz扫描和EBAA型号读取；只测试总线，不能代替测距。
22_tof_direct_read.py：前台测距；关注range_status，不只看数字。
23_tof_direct_lifecycle.py：100轮重建/停止/启动/释放，检查混用拒绝。
24_tof_direct_soft_reset.py：真实Ctrl+D软复位验收，刻意不使用finally清理。
25_tof_direct_ticker.py：C中断采集与前台缓存读取，先50ms周期验证。
不要把测试自动写入板上main.py。其它示例沿用旧版，其DL1X(0/1)仍需要TCA。

V14新增：18_ticker_soft_alloc.py；19_ticker_soft_lifecycle.py；20_ticker_hard_explicit.py。
以下旧例中的callback(fn)在V14默认成为soft回调，采集仍在C硬中断。

V12 examples
============

01..10 retain the V11 motor/key/IMU/wireless/ticker/encoder examples.
11_tof_single.py: one VL53L4CD through TCA9548A channel 0.
12_tof_tca9548a_four.py: foreground reads from four identical sensors.
13_tof_ticker.py: C-level ticker capture and capture_div load spreading.
14_tca9548a_diagnostic.py: TCA channel switching and sensor probe.

Hardware execution was not performed by the assistant.  Start with example 14,
then 11, then 12.  Use example 13 only after foreground reads are stable.

V13新增：15_tof_dual_diagnostics.py（首选）；16_tof_recreate_stress.py（100轮）；17_tof_soft_reset.py（手动20次软复位）。

V16 新增：26_tof_direct_constructor.py，单只直连传感器的真实构造/start=False/100k及400k验收。
