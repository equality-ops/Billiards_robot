firmware-V3.0 使用说明
============================================================
这是为 WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6 编译的 MicroPython 固件。

文件选择：
- firmware.dfu：使用 STM32 ROM DFU / DfuSe 格式下载；内部地址已经是 0x08000000。
- firmware.bin：使用 STM32CubeProgrammer 或 ST-Link 烧录时，手动设置地址 0x08000000。
- firmware.hex：使用 STM32CubeProgrammer 或 ST-Link，地址已包含在文件中。
- firmware.elf：调试符号和程序段完整，适合 ST-Link/GDB 调试。
- firmware.map：查看链接、函数、内存占用。

首次烧录后的 REPL 检查：
import machine
print(machine.pinmap())
print(machine.IIC is machine.I2C)

本版本保留：
import smartcar
import test

建议先阅读：
1. PIN_ASSIGNMENT.txt
2. BUILD_INFO.txt
3. examples 目录
4. D:\Users\billiards_robot\STM32H743_引脚复用功能汇总.txt

警告：
本次只完成了源码检查、交叉编译、链接和固件文件校验。最终是否能与外部模块正确通信，仍要烧录到真实核心板后按接线逐项测试。