firmware-V5.0 - STM32H743VIT6 MicroPython 固件
================================================================================

一、本版本做了什么
1. 删除重复别名 machine.IIC。
2. 删除 machine.pinmap("IIC") 查询入口。
3. 保留 MicroPython 标准接口 machine.I2C。
4. I2C 引脚分配不变：
   I2C1: SCL=PB8,  SDA=PB9
   I2C2: SCL=PB10, SDA=PB11
5. 保留 V4.0 的修复：machine.pinmap() 临时元组容量已从 40 提高到 64，
   因此包含 43 项的 PWM 引脚表可以正常返回。

二、固件文件
firmware.bin  原始二进制镜像；使用 ST-Link/STM32CubeProgrammer 时写入地址 0x08000000。
firmware.hex  Intel HEX 镜像，内部已经带写入地址。
firmware.dfu  STM32 DFU 镜像，可在芯片进入系统 DFU Bootloader 后通过 USB 下载。
firmware.elf  带符号与调试信息，主要用于调试和分析。
firmware.map  链接映射文件，用于查看符号和内存占用。

三、建议烧录方式
A. ST-Link + STM32CubeProgrammer：
   1. 连接 SWDIO、SWCLK、GND 和目标板电源。
   2. 选择 firmware.hex，直接下载；或者选择 firmware.bin，并把地址设置为 0x08000000。
   3. 下载完成后复位核心板。

B. USB DFU：
   1. 让 STM32H743 进入系统 Bootloader/DFU 模式。
   2. 选择 firmware.dfu 下载。
   3. 下载完成后退出 DFU 模式并复位。

四、烧录后的验证代码
import machine

print(machine.pinmap("I2C"))
print(hasattr(machine, "IIC"))       # 应输出 False

i2c1 = machine.I2C(1, freq=400_000)
print(i2c1.scan())

预期结果：
1. machine.pinmap("I2C") 返回 I2C1、I2C2 的引脚配置。
2. hasattr(machine, "IIC") 返回 False。
3. 访问 machine.IIC 会产生 AttributeError。
4. 调用 machine.pinmap("IIC") 会产生 ValueError，因为该查询别名已删除。

五、示例与源码
examples\machine_i2c.py       I2C 使用示例
examples\machine_pinmap.py    固件引脚表查询示例
PIN_ASSIGNMENT.txt             V5.0 固定分配说明
STM32H743_引脚复用功能汇总.txt 芯片完整 AF 复用能力与固件分配
source\                        本次构建使用的关键源码快照

注意：本次已完成源码编译和固件静态检查，但仍建议烧录到真实核心板后执行上面的验证代码。
