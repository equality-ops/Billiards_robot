firmware-V8.0：smartcar C扩展源码交付
日期：2026-09-19
状态：已编写源码、文档、示例和构建脚本；未执行make、C编译、烧录或硬件测试。
目录里没有新生成或复制旧版本的bin/hex/dfu/elf/map。请自行构建并测试。

主要文件
 source/           按MicroPython仓库相对路径保存的源码覆盖快照（不是完整仓库）
 examples/         独立硬件示例与资源冲突/软复位测试
 tests/            主机静态检查与协议参考测试；不是C编译测试
 PIN_ASSIGNMENT.txt 本版引脚、timer默认值及复用限制
 API_COMPATIBILITY.txt API与原PDF的差异/支持范围
 BUILD_COMMANDS.txt / build_firmware.sh 手动编译并保存产物的命令
 SOURCE_SHA256SUMS.txt 源码快照相对于MicroPython根目录的校验和
 VALIDATION.txt     实际运行过的检查与尚未验证的内容

活跃源码已同步修改：/home/ku/src/micropython
板卡目录：ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743
smartcar目录：该板卡/usermods/smartcar
新增 smartcar_extra.c、smartcar_imu.c、smartcar_wireless.c、smartcar_extra.h。
改动 modsmartcar.c、micropython.mk、mpconfigboard.h、machine_board.c。
原ticker/encoder/ADC_Group功能和软复位清理保留。
soft-reset开始时先强制已激活电机PWM为低，再调用原boardctrl清理；新VM清除新增资源登记。
不自动提交或push Git，不改远端配置，不清理无关子模块。

使用入口在 smartcar 模块，同时提供PDF使用的 seekfree C兼容入口（相同类对象）：
 from smartcar import MOTOR_CONTROLLER, KEY_HANDLER, IMU660RX, IMU963RX, WIRELESS_UART
 # 也可 from seekfree import MOTOR_CONTROLLER, KEY_HANDLER, IMU660RX, IMU963RX, WIRELESS_UART

快速示例（仅零占空比，不主动转动电机）
 m = MOTOR_CONTROLLER(0, 13000)  # PD14 PWM / PD15 DIR，TIM4
 print(m.timer(), m.duty())
 m.deinit()

默认资源：电机TIM4/5/16/17；编码器TIM2/3/8/1；ticker TIM12/13/14/15。
四键PC0/1/2/3；IMU共享SPI2；无线UART3与UART7。
资源必须结合 PIN_ASSIGNMENT.txt 使用，不能和同脚原生外设同时开启。

已实现的兼容范围
- 四路PWM+DIR，freq/duty/invert/timer、查询与销毁、异常路径释放登记。
- 四键C消抖/长短按，可在ticker硬中断中采集。
- IMU660RB和IMU963RA C寄存器驱动，可挂ticker；不是所有RX后缀的通用驱动。
- 双UART收发、逐飞助手浮点示波器帧、八通道调参解析。
- send_ccd_image会明确抛NotImplementedError；本项目尚无CCD采集/缓冲提供者。
- 所有硬件时序/兼容性仍需你编译并上板验证，C实现不等于整个Python程序有硬实时保证。

手动构建（WSL Ubuntu）
 bash /mnt/d/Users/billiards_robot/firmware-V8.0/build_firmware.sh
脚本会先校验活动源码与V8快照一致，再clean/make -j2，成功后复制5种产物至本目录。
将来修改源码时不要绕过校验把新版标成V8；按约定创建V9.0、V10.0等新目录。
