firmware-V17.0 — VL53L4CD 直连 I2C2：传输层修正版
板卡：WEACTSTUDIO_MINI_STM32H743；MCU：STM32H743VIT6。
问题依据：用户在 V16 上用 machine.I2C 连续五次读到 EBAA，DL1X 却在 model-id 收到 NACK。
本版对齐标准 STM32 I2C 的逐字节 RELOAD、独立 START、地址阶段等待、延后 AUTOEND 和 STOP 后关闭 PE。
保持 CPU 周期计时及有限轮询，不在硬中断中调用依赖 HAL_GetTick 的标准阻塞函数。
这是一版针对性修正，不声称已经用实物证明根因或修复成功。

快速验收：
1. 使用本目录 firmware.bin，加载地址 0x08000000；本任务不自动刷写。
2. 主控和传感器完整断电重启，避免其他 main.py/ticker 使用 I2C2。
3. 运行 examples/27_tof_v17_acceptance.py：检查 transport=reload-v17，再构造并测距。
4. 运行 examples/23_tof_direct_lifecycle.py，再执行 24 的真实软复位验收，最后 25 的 ticker 验收。
5. 可分别运行 21 标准 I2C 读型号和 27 DL1X 测试做对照；不要让两者并发访问总线。

最小用法（沿用 V16）：
    from smartcar import DL1X
    print(DL1X.diagnostics())  # transport 必须为 reload-v17
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    try:
        print(tof.read(), tof.status())
    finally:
        tof.deinit()

接线：PB10 -> SCL；PB11 -> SDA；共地；供电按实际模块规格。
SCL/SDA 需兼容 3.3V。仅一颗 0x29 VL53L4CD；直连验收断开 TCA。
不控制 XSHUT，不自动改地址，不重新分配任何引脚/定时器。
DL1X() 默认仍经 TCA CH0；直连必须 direct=True。默认频率仍 400000，建议先用 100000 验收。

诊断：
保留 stage/reg/address/direct/channel/errno/isr/model_id/cleanup_errno/freq。
新增 transport='reload-v17'、phase、byte_index、cr2。
phase: validate/bus-idle/write-address/write-ready/write-byte/read-address/read-byte/read-reload/stop/done。
byte_index 从 0 开始，针对当前写段或读段；-1 表示地址或非数据阶段。
cr2 和 isr 是恢复前快照。stage='model-id' + phase='done' + 非 EBAA 表示型号不匹配，不是传输 NACK。
diagnostics 保存最近失败，并非实时健康状态；成功操作不会擦除历史失败。
freq 保留原语义：当前驱动配置频率，不是独立保存的历史失败频率。

限制：
- 主机模拟和 ARM 编译不等于实物验证。本版未刷写，未执行实际测距/负载/电气/IRQ 时序测试。
- 单主机 I2C；无 GPIO 手动解锁 SDA/SCL 或自动 XSHUT 复位。BUSY/故障有界返回，不能保证修复物理锁死。
- ticker C 采集仍为有界阻塞；逐字节 RELOAD 会增加软件处理和可能的时钟拉伸，需要上板测时。
- 独立 machine.I2C(2) 不受 DL1X 内部锁保护，禁止并发使用。
- status()=(samples, errors, range_status, last_errno, valid, ranging)；valid 不等于测距有效，另检查 range_status==0。
- 先保证静态单传感器通过，再接入运动控制；不建议未验证就用于自主运动闭环。

交付：bin/hex/dfu/elf/map、25 文件 source 覆盖快照、examples、tests、引脚表和手动构建脚本。
完整 MicroPython 上游提交/依赖见 BUILD_INFO.txt、DEPENDENCIES.txt；source 不是完整仓库。
成功构建以 BUILD_COMPLETED.txt 和 FIRMWARE_SHA256SUMS.txt 为准；详情见 VALIDATION.txt。
