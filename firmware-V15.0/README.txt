firmware-V15.0 — VL53L4CD 直连 I2C2
日期：2026-10-15；基线：V14.0；板卡：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6。

新增用法：
    from smartcar import DL1X
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    print(tof.read())  # mm；同时检查tof.status()[2]，0表示有效测距状态
    tof.deinit()

接线（先断电）：PB10 -> TOF SCL；PB11 -> TOF SDA；GND共地。
模块VCC/VIN按实物规格供电，SCL/SDA使用兼容3.3V的逻辑和合适上拉。
检查模块XSHUT处于有效高电平；本版不驱动或分配XSHUT引脚。
验收时移除TCA，直接接一只VL53L4CD，禁止把多只默认地址0x29的TOF直接并联。

旧用法DL1X(0)/DL1X(1)保持TCA CH0/CH1模式。DL1X()默认仍是TCA CH0，不是直连。
direct=True时channel只能省略或为0；这是内部资源槽，不代表TCA通道。
直连仍只支持I2C2，默认address=0x29，freq默认400000，可用100000。
mux_addr仍按0x70..0x77检查，直连时不使用；不要传None/0，直接省略即可。
单只直连与全部TCA模式DL1X互斥；直连期间TCA9548A构造/select/disable抛EBUSY。
不会自动探测模式或自动修改传感器地址。不支持多只直连、I2C1/3/4或XSHUT寻址。
若TCA还接着且之前打开过同地址下游通道，软件不能隔离这些硬件；请断电移除TCA。

保留C层ticker采集、V14默认软回调、引脚/定时器分配，以及V13传感器清理。
直连的初始化、采集、stop/start、失败回滚、deinit和软复位都不访问TCA地址。
DL1X.diagnostics()返回最近失败（不是当前状态），新增direct布尔字段；直连channel=-1。
同一时刻不要用独立machine.I2C(2)对象访问该总线，尤其不要与ticker采集并发。
硬中断C采集仍是有界但阻塞的I2C事务；100kHz会占用更长中断时间，应在实物测定周期。
V14软回调不是硬实时承诺；直连功能并未改变这个限制。

验收顺序：21扫描 -> 22直连测距 -> 23重复创建/读/停/启/释放 -> 24真实软复位 -> 25 ticker。
异常先保存DL1X.diagnostics()，再复位。不要把压力测试误认为真实软复位测试。
固件文件firmware.bin/hex/dfu/elf/map；BIN加载地址0x08000000。
source是25文件覆盖快照，不是完整MicroPython仓库；依赖版本见DEPENDENCIES.txt。
手动构建命令见BUILD_COMMANDS.txt；实际验证与硬件限制见VALIDATION.txt。
本次不自动烧录，不改欢迎语，不修改旧版目录和用户应用程序。
