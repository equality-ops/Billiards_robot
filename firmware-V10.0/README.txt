firmware-V10.0：UART2/UART6与电机、编码器资源冲突修复
日期：2026-09-20
板卡：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6

本次仅交付源码、文档、示例、静态测试和手动构建脚本。
助手没有执行make、C编译、链接、烧录或硬件测试，也没有复制V9二进制。

关键变更：
1. MOTOR1从PA2/PA3/TIM5改为PE5(PWM)/PE6(DIR)/TIM15，释放UART2 PA2/PA3。
2. 第三组编码器从PC6/PC7/TIM8改为PE10/PE15的EXTI双边沿x4软件解码；
   encoder.timer()返回None，不再切换或重新初始化UART6的PC6/PC7。
3. smartcar.encoder("C6", "C7")会明确报错并提示使用E10/E15。
4. ticker(3)默认TIM15改为TIM6，从而把TIM15让给MOTOR1；ticker(0..2)仍为TIM12/13/14。
5. machine.pinmap新增/更新ENCODER与TICKER查询信息。

TIM6/TIM7是无外部CH1/CH2的基本定时器，不能直接做PWM或硬件编码器；
STM32H743没有TIM9/TIM10/TIM11。TIM7本版保持空闲。
PE5/PE6与SPI4的MISO/MOSI复用冲突，使用MOTOR1时不要同时启用SPI4的这两脚。

source/：活动MicroPython树的23文件源码快照，不是完整仓库。
examples/：更新后的MOTOR示例和新增EXTI编码器示例。
tests/：仅静态文本、AF、打包和Python协议参考检查。

用户手动构建：
  bash /mnt/d/Users/billiards_robot/firmware-V10.0/build_firmware.sh
