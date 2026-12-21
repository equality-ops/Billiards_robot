V17 验证分层：
python3 -B tests/check_source.py --source-only：接口、引脚、示例 AST、C 括号、参数顺序及快照哈希静态检查。
python3 -B tests/test_protocol_reference.py / test_tof_reference.py：Python 参考逻辑，不是硬件驱动执行。
python3 -B tests/test_tof_c_mock.py：提取实际 C 初始化、构造、频率校验、采集、清理等函数，主机 gcc+UBSan。
  构造使用模拟类型参数解析器/内存分配器；不运行 MicroPython VM。I2C 为确定性模拟。
  测试 direct/freq 索引映射、默认/100k/400k、start、timing、所有 mux 通道、资源互斥和回滚。
  继承各 108 项 mux/直连初始化故障注入、读采集、释放及软复位测试。
TOF_TEST_LEGACY_ARG_ORDER=1 python3 -B tests/test_tof_c_mock.py：负向回归，应失败并显示频率参数错误。
python3 -B tests/test_ticker_c_mock.py：实际 C 调度函数，主机 gcc+UBSan，保留 V14 调度回归。
python3 -B tests/check_artifacts.py：HEX 校验和、DFU CRC、地址及 BIN/HEX/DFU/ELF 内容一致性、五文件 SHA256。
主机模拟不覆盖真实 STM32 寄存器、电气线路、IRQ 时序或完整 MicroPython 参数转换。
ARM 固件编译是另一验证层；仍必须按 examples 做硬件验收。

V17 新增 test_tof_transport_c_mock.py：提取实际传输函数，仅替换 MMIO 访问，使用实际 STM32H743 CMSIS 常量。
覆盖 72 个正常传输组合、63 个故障/超时/恢复重试组合、TCA 写、早停、冻结计数器、BUSY、上下文/参数限制。
TOF_TEST_BROKEN_RELOAD=1：移除首字节 RELOAD，测试必须拒绝该缺陷。
模拟不重现硅片总线时序，不能作为硬件故障已修复的证据。
