firmware-V16.0 — VL53L4CD 直连 I2C2（2026-10-15）
板卡：WEACTSTUDIO_MINI_STM32H743；MCU：STM32H743VIT6。
本版保留 V15 直连设计，修正 WSL 活动源码的 direct/freq 参数索引错位，并独立重新构建。
不是复制旧固件；是否成功以 BUILD_COMPLETED.txt、BUILD_LOG.txt、VALIDATION.txt 为准。

最小用法：
    from smartcar import DL1X
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    try:
        distance_mm = tof.read()
        print(distance_mm, tof.status())
    finally:
        tof.deinit()

接线（先断电）：PB10 -> SCL；PB11 -> SDA；GND 共地。
VCC/VIN 按具体模块规格供电；SCL/SDA 使用兼容 3.3V 的电平和合适上拉。
XSHUT 需保持有效高电平，本固件不分配或控制 XSHUT。
仅直连一只默认地址 0x29 的 VL53L4CD；验收前断电移除 TCA，不把多只同址传感器直接并联。

API：DL1X(direct=True)；TOF_VL53L4CD 为同一类型别名。
- direct 缺省 False；DL1X() / DL1X(0) 仍使用 TCA CH0，以保持兼容。
- direct=True 时 channel 只允许省略或 0；i2c 必须为 2。
- freq 支持 100000 / 400000，缺省仍为 400000；直连诊断建议从 100000 开始。
- mux_addr 仍按 0x70..0x77 校验，但直连不访问该地址，直接省略即可。
- 直连与全部 TCA 模式 DL1X 互斥；重复创建直连对象被拒绝。
- 直连期间 TCA9548A 构造/select/disable 返回 EBUSY。
- stop/start/read/capture/get/status/deinit、ticker.capture_list 和软复位清理保留。
- status()=(samples, errors, range_status, last_errno, valid, ranging)。
  valid 表示已有缓存样本；应同时检查 range_status==0，不把缓存有效视为测距质量合格。
- DL1X.diagnostics() 是最近失败记录，不是当前健康状态。

推荐板上验收顺序：
21_tof_direct_scan.py -> 软复位 -> 22_tof_direct_read.py ->
26_tof_direct_constructor.py -> 23_tof_direct_lifecycle.py ->
24_tof_direct_soft_reset.py -> 25_tof_direct_ticker.py。
扫描只验证地址/型号，不代表测距通过；真实软复位须 Ctrl+C 后 Ctrl+D，并重复运行。
不要将软复位验收示例自动保存为 main.py；异常先保存 diagnostics，再复位。

重要限制：
- 不支持多只同址 TOF 直并、不增加 I2C1/3/4、不自动改地址、不自动识别接线模式。
- 不要并发使用独立 machine.I2C(2) 对象；驱动内部锁不覆盖该对象。
- C ticker 采集是有界但阻塞的 I2C 事务；100kHz 会增加 IRQ 占用，需上板测量时序。
- V14 起默认 Python 回调为延后软回调，不承诺硬实时，也不保存每次历史样本。
- 本次不自动烧录；主机测试和编译成功不等于实物测距、负载、时序已通过。

产物：firmware.bin/hex/dfu/elf/map；BIN 加载地址 0x08000000（非 Mboot 配置）。
source 为 25 文件覆盖快照；完整上游提交与依赖见 BUILD_INFO.txt 和 DEPENDENCIES.txt。
构建方式见 BUILD_COMMANDS.txt；固定引脚见 PIN_ASSIGNMENT.txt；验证结果见 VALIDATION.txt。
