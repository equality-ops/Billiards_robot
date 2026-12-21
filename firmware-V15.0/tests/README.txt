V15检查分类：
python3 tests/check_source.py --source-only：源码/接口/引脚/示例语法/哈希静态检查。
python3 tests/check_source.py：构建后同时检查产物存在。
python3 tests/test_tof_c_mock.py：提取实际C函数，经主机gcc+UBSan编译运行，模拟I2C事务。
覆盖原TCA路径与直连路径（各108项初始化事务故障），采集、回滚、停止、释放、软复位和模式互斥。
python3 tests/test_ticker_c_mock.py：保留V14调度器实际C分发测试，经主机gcc+UBSan运行。
python3 tests/test_protocol_reference.py / test_tof_reference.py：Python参考逻辑，不是设备测试。
python3 tests/check_artifacts.py：HEX/DFU校验和、地址及与BIN/ELF内容一致性、五种文件SHA256。
主机模拟不模拟真实STM32寄存器/中断时序，不证明板上测距、线路、负载或时序已通过。
