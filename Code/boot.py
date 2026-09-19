import time
import pyb
from machine import Pin

boot_select = Pin("C13", Pin.IN, pull=Pin.PULL_DOWN)
time.sleep_ms(50)  # 等待输入电平稳定

if boot_select.value() == 0:
    # boot.py 结束后运行主程序
    pyb.main("/flash/main.py")
else:
    # 跳过主程序，完成启动初始化后进入 REPL
    pyb.main("")
