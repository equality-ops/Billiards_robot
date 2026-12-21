firmware-V12.0：TCA9548A + VL53L4CD 多路TOF扩展
日期：2026-09-28
板卡：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6
MicroPython基线：52b5fbcb4b7961356c83ba0c533ee42acdfa0169

本版在V11.0基础上为smartcar加入C语言DL1X兼容接口和TCA9548A通道控制。
目标是在I2C2（PB10/PB11）上通过TCA9548A连接最多8个地址相同的VL53L4CD。

新增导出：
- smartcar.DL1X
- smartcar.TOF_VL53L4CD（DL1X别名）
- smartcar.TCA9548A

DL1X保持参考说明书的capture/get/read/info/help风格，并可加入ticker.capture_list()。
距离单位为毫米。每个传感器使用不同TCA通道，VL53L4CD地址可全部保持0x29。

目录：
- source/：本版使用的25个修改/板级源码文件快照。
- examples/：V11示例及4个新增TOF/TCA示例。
- tests/：静态源码、协议和打包检查，不代替硬件测试。
- build_firmware.sh：在WSL Ubuntu中手动重建并复制产物的脚本，不执行make clean。
- firmware.bin/.hex/.dfu/.elf/.map：本次实际编译生成的V12产物。

推荐验证顺序：
1. 核对3.3V、GND、PB10/PB11和TCA通道接线。
2. 运行examples/14_tca9548a_diagnostic.py检查各通道。
3. 运行11_tof_single.py，再运行12_tof_tca9548a_four.py。
4. 前台轮询稳定后，再评估13_tof_ticker.py的硬中断采集方式。

重要限制：
- “多路并行”指各TOF可同时持续测距；主控I2C事务仍是选择通道后依次读取，并非8路同时传输。
- 当前驱动固定I2C2、PB10/PB11、400kHz。
- DL1X工作时不要并发使用machine.I2C(2)访问同一总线；当前锁只覆盖smartcar TOF驱动内部。
- 多个TOF放入hard ticker会增加中断占用。ticker周期不应短于timing_budget，capture_div可降低平均采样率，但不同对象的采样相位仍可能重合。
- 本次完成静态检查和编译链接；未烧录、未连接TCA9548A/VL53L4CD进行硬件验证。
