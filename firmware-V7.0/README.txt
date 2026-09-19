firmware-V7.0 - STM32H743VIT6 MicroPython smartcar 软复位修复源码包
================================================================================
创建日期：2026-09-19
目标板卡：WEACTSTUDIO_MINI_STM32H743

重要：本目录当前是“待用户编译”的源码发布包。
没有执行 make，也没有预先放入 firmware.bin/hex/dfu/elf/map。
请运行 build_firmware.sh；成功后脚本会把真实 V7 固件复制到本目录。

一、问题表现
程序启动 ticker(1) 后，在 Thonny 中执行软复位，下一次 main.py 再创建 ticker(1)
可能抛出：
  OSError: ticker(1) is already running
硬复位后恢复正常。

二、真正根因
这不只是新 ticker 对象的 running 字段没有重置。新对象构造时 running 本来就是 false。
真正残留的是 smartcar C 扩展通过 MP_REGISTER_ROOT_POINTER 注册的端口根指针：
  smartcar_ticker_obj[4]
  smartcar_timer_owner[18]
  smartcar_exti_encoder[16]

MicroPython 软复位会销毁并重建 VM，但 MP_STATE_PORT 中由扩展模块保存的这些登记项
不会自动替模块清空。于是 smartcar_ticker_obj[1] 仍指向上一轮 VM 的旧 ticker 对象，
新一轮 main.py 就被误判为“ticker(1) 已运行”。

三、V7 修复
1. modsmartcar.c 新增 smartcar_init0()。
2. 板卡 mpconfigboard.h 定义：
     #define MICROPY_PORT_INIT_FUNC smartcar_init0()
3. py/runtime.c 的 mp_init() 在每次 VM 初始化时执行该钩子，包括上电及 Ctrl-D/Thonny
   软复位后的 VM 重建。
4. smartcar_init0() 清空 ticker 注册表、定时器所有权表、EXTI encoder 注册表，并恢复
   ADC_Group 模块级默认值。
5. STM32 端口已有 timer_deinit() 负责停止硬件定时器；新钩子负责清除 smartcar 的
   软件状态。硬件停止与软件登记清理分别完成不同工作。

四、V6 功能继续保留
encoder 默认：PA0/PA1->TIM2，PA6/PA7->TIM3，PC6/PC7->TIM8，PE9/PE11->TIM1。
ticker 默认：ticker(0)->TIM12，ticker(1)->TIM13，ticker(2)->TIM14，ticker(3)->TIM15。
仍支持 timer= 参数、timer() 查询和 smartcar 内部定时器冲突检查。
machine.IIC 保持删除，只保留标准 machine.I2C；machine.pinmap() 修复继续保留。
本版本没有改变物理引脚分配。

五、自行编译
在 WSL Ubuntu 中执行：
  bash /mnt/d/Users/billiards_robot/firmware-V7.0/build_firmware.sh
也可查看 BUILD_COMMANDS.txt 手工执行。建议保留 clean，以保证修改后的 C 文件重新编译。
根据用户要求，本次没有代为运行 make。

六、烧录后验证
1. 将 examples/smartcar_soft_reset_test.py 作为 main.py 运行。
2. 示例会启动 ticker(1)，并故意不调用 pit.stop()。
3. 在 Thonny 中执行软复位，或在友好 REPL 中按 Ctrl-D。
4. main.py 再次运行时，应再次输出 ticker timer = 13，且不再出现
   ticker(1) is already running。
5. 连续执行多次软复位；每次均可重新创建 ticker(1) 即通过。

普通应用仍建议 try/finally 中调用 pit.stop()。但强制软复位不能依赖 Python finally
一定执行，因此仍需本次 C 层初始化修复。

七、目录内容
BUILD_COMMANDS.txt                    用户自行编译与复制命令
build_firmware.sh                    清理、编译、复制、计算固件校验值
CHANGELOG.txt                        V7 变更记录
PIN_ASSIGNMENT.txt                   引脚/定时器分配及软复位说明
STM32H743_引脚复用功能汇总.txt       完整引脚复用信息（分配未变）
SOURCE_SHA256SUMS.txt                当前源码快照校验值
VALIDATION.txt                       静态检查结果（未编译）
examples/                            使用与软复位回归示例
source/                              当前修改后的关键源码快照