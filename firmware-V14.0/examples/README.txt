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
