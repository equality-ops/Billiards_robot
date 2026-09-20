firmware-V9.0：V8 RuntimeError C接口兼容性修复
日期：2026-09-19
仅源码交付，未执行make、C编译、烧录或硬件测试。

本次仅修改 smartcar_imu.c 和 smartcar_wireless.c：
将不存在的 mp_raise_RuntimeError(msg) 改为 mp_raise_msg(&mp_type_RuntimeError, msg)。
保留RuntimeError异常类型、报错文本和前台上下文检查逻辑。
V8新增功能、引脚分配、timer默认值、软复位清理和API限制均不改变。
V8用户编译已报告上述接口错误；此前文本静态检查不足以发现C接口错误。

source/：23个文件的源码覆盖快照，不是完整MicroPython仓库。
examples/：沿用V8的8个示例；没有上板运行。
tests/：静态检查和协议Python参考测试；新增异常接口回归文本检查。
PIN_ASSIGNMENT.txt、STM32H743_引脚复用功能汇总.txt：引脚分配及复用限制。
API_COMPATIBILITY.txt：原功能支持范围与限制。
VALIDATION.txt：本次检查结果；不等价于C编译验证。

已修改活动源码：/home/ku/src/micropython
在WSL执行：
 bash /mnt/d/Users/billiards_robot/firmware-V9.0/build_firmware.sh
脚本校验HEAD、依赖提交和活动源码校验和，使用独立V9目录clean/make -j2，
所有预期产物存在后才复制bin/hex/dfu/elf/map至本版本目录。
脚本不会自动恢复快照或下载依赖；不匹配时停止。
旧V8交付不修改，不将旧固件复制成新版本。
