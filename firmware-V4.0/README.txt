firmware-V4.0 使用说明
============================================================
目标板卡：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6
构建日期：2026-09-18

本版本修复：
- V3.0 的 machine.pinmap("PWM") 有 43 项，但 C 层上限是 40。
- 因此 machine.pinmap() 和 machine.pinmap("PWM") 会出现
  ValueError: pin map tuple too large。
- V4.0 将元组安全上限提高到 64，引脚分配不变。

文件选择：
- firmware.dfu：STM32 ROM DFU/DfuSe 格式；内部地址为 0x08000000。
- firmware.bin：使用 STM32CubeProgrammer 或 ST-Link 烧录，手动设置 0x08000000。
- firmware.hex：文件已经包含烧录地址。
- firmware.elf：适合 ST-Link/GDB 调试。
- firmware.map：用于查看链接符号和内存占用。

烧录后测试：
import machine
print(machine.pinmap())
for group in ("PIN", "UART", "SPI", "I2C", "IIC", "ADC", "PWM", "RESERVED"):
    print(group, machine.pinmap(group))
print(machine.IIC is machine.I2C)

本版本仍保留：
import smartcar
import test

请先阅读 PIN_ASSIGNMENT.txt、BUILD_INFO.txt、引脚复用汇总和 examples 目录。
注意：编译、链接、DFU 地址和文件哈希会进行静态校验；仍需烧录到真实核心板运行验证。
