STM32H743 MicroPython firmware-V13.0 — DL1X生命周期修正
日期：2026-09-30（本地）
板卡：WEACTSTUDIO_MINI_STM32H743；基线：firmware-V12.0

本版本已实际交叉编译，未烧录、未连接实物验证。
用户提供的400 kHz、双通道各1000轮无误扫描/型号读取日志，是本次重构前的硬件基线，
不是新固件的测距/软复位验收结果。不能据此承诺外设再也不会出现ENODEV/EIO。

开始使用：
1. 先备份开发板文件系统内boot.py、main.py及其他数据。烧录不由本脚本执行。
2. 使用你此前验证过的烧录方式安装本目录新固件；BIN加载地址为0x08000000。
3. 建议安装后让MCU、TCA和TOF一起完全断电再上电一次，清除旧固件遗留状态。
4. 先单独执行examples/15_tof_dual_diagnostics.py；不要运行其他I2C2使用者或ticker。
5. 再执行examples/16_tof_recreate_stress.py，验证100轮创建/读取/释放。
6. 执行examples/17_tof_soft_reset.py，照文件注释反复Ctrl+D测试。
7. 若仍报错，保留异常及DL1X.diagnostics()完整输出，不要先软复位（会清空诊断）。

目录：
source/：25文件源码覆盖快照，不是完整MicroPython仓库。
examples/：保留旧示例并新增15、16、17。
tests/：静态检查、参考模型检查和实际C函数的主机模拟测试。
firmware.bin/hex/dfu/elf/map：本版本真实编译产物，不是旧固件复制。
BUILD_LOG.txt、SOURCE_SHA256SUMS.txt、FIRMWARE_SHA256SUMS.txt：编译日志与校验。
CHANGELOG.txt、API_COMPATIBILITY.txt、VALIDATION.txt：改动、限制与验证边界。
PIN_ASSIGNMENT.txt、STM32H743_引脚复用功能汇总.txt：本版引脚说明，不改变原分配。
BUILD_COMMANDS.txt、build_firmware.sh：重建步骤；不清理旧版本，不自动烧录。

主要代码位置：
source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c
