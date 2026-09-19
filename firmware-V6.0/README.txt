firmware-V6.0 - STM32H743VIT6 MicroPython 固件
================================================================================

一、本版本新增内容
1. smartcar.encoder 增加关键字参数 timer：
     encoder("C6", "C7", timer=8)
2. smartcar.ticker 增加关键字参数 timer：
     ticker(0, timer=6)
3. encoder 与 ticker 共用一张 smartcar 定时器资源占用表，避免两个 smartcar
   对象静默重配同一个 TIM 外设。
4. encoder.timer() 和 ticker.timer() 可查询对象实际选择的定时器编号。
5. 修复 PC6/PC7 自动选择 TIM3 的问题；不传 timer 时它现在固定选择 TIM8。
6. 继续保留 V5.0 的 machine.IIC 删除、machine.I2C 标准接口，以及
   machine.pinmap() 元组容量修复。

二、不传 timer 时的默认映射
编码器：
  PA0/PA1  -> TIM2
  PA6/PA7  -> TIM3
  PC6/PC7  -> TIM8
  PE9/PE11 -> TIM1

ticker：
  ticker(0) -> TIM12
  ticker(1) -> TIM13
  ticker(2) -> TIM14
  ticker(3) -> TIM15

三、timer 参数范围
encoder 可显式选择：TIM1、TIM2、TIM3、TIM4、TIM5、TIM8。
但指定的两个引脚必须确实组成该定时器的 CH1/CH2；否则抛出 ValueError。
encoder(..., timer=0) 表示使用旧式自动 AF 查找。

ticker 可显式选择：TIM1～TIM8、TIM12～TIM17。
STM32H743 没有 TIM9～TIM11，因此不能选择它们。

四、资源冲突规则
1. hardware encoder 创建成功后立即占用相应 TIM，调用 enc.deinit() 后释放。
2. ticker 在 pit.start(period_ms) 时占用 TIM，调用 pit.stop() 后释放。
3. smartcar encoder/ticker 发生冲突时会抛出：
     OSError: Timer(n) is already used by smartcar
4. 该检查只覆盖 smartcar 对象。pyb.Timer、machine.PWM 或其他底层代码不会全部
   登记在此表中，因此仍不得让这些接口同时使用同一个 TIM。
5. ADC_Group 不占用通用 TIM，所以没有 timer 参数。

五、快速验证
from smartcar import encoder, ticker

enc = encoder("C6", "C7")
print(enc.timer())       # 预期 8
enc.deinit()

pit = ticker(0)
print(pit.timer())       # 预期 12
pit.stop()

custom = ticker(0, timer=6)
print(custom.timer())    # 预期 6
custom.stop()

六、固件文件
firmware.bin  原始二进制；ST-Link/STM32CubeProgrammer 写入地址 0x08000000。
firmware.hex  Intel HEX；文件内部已经包含写入地址。
firmware.dfu  STM32 DfuSe 镜像；芯片进入系统 DFU Bootloader 后通过 USB 下载。
firmware.elf  带符号与调试信息，用于调试、反汇编和符号分析。
firmware.map  链接映射文件，用于分析内存与符号。

七、示例和源码
examples/smartcar_encoder_timer.py  默认/显式 encoder 定时器示例
examples/smartcar_ticker_timer.py   默认/显式 ticker 定时器示例
examples/smartcar_timer_conflict.py smartcar 定时器冲突检测示例
PIN_ASSIGNMENT.txt                  固件引脚与定时器分配
STM32H743_引脚复用功能汇总.txt      芯片完整 AF 表和 V6 速查
source/                             本次构建使用的关键源码快照

注意：本版本已经完成编译和静态检查；最终仍需烧录真实核心板进行硬件验证。
