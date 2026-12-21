firmware-V11.0：ENCODER2恢复TIM8硬件采集，并与UART6双向互斥
日期：2026-09-20
板卡：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6

本版基于firmware-V10.0源码修改，仅交付源码、文档、示例、静态测试和手动构建脚本。
助手没有执行make、C编译、链接、烧录或硬件测试，也没有复制任何旧固件二进制。

唯一资源变更：
- ENCODER2从PE10/PE15的EXTI软件x4恢复为PC6/PC7 + TIM8_CH1/CH2硬件x4。
- encoder("C6", "C7")不传timer时默认选择TIM8；timer=8也可显式指定。
- PC6/PC7仍是UART6 TX/RX，因此UART6和ENCODER2只能二选一。
- UART6先初始化时，创建C6/C7编码器会抛OSError。
- C6/C7编码器先初始化时，UART6构造或init会抛OSError。
- 释放先占用的一方后，另一方可以正常初始化。

V10其他分配保持不变：
- MOTOR1仍为PE5/PE6/TIM15；UART2仍为PA2/PA3。
- ticker(0..3)仍为TIM12/TIM13/TIM14/TIM6；TIM7仍空闲。
- 其他MOTOR、encoder、KEY、IMU、WIRELESS配置均未改动。

source/：活动MicroPython树的24文件源码快照，不是完整仓库。
examples/：包含TIM8编码器和UART6双向冲突示例。
tests/：仅执行静态文本、AF、打包和Python协议参考检查。

用户手动构建：
  bash /mnt/d/Users/billiards_robot/firmware-V11.0/build_firmware.sh
