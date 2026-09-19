from machine import UART

# UART2: TX=PA2(A2), RX=PA3(A3)
uart = UART(2, baudrate=115200, timeout=100)
print(uart)
uart.write("Hello from STM32H743 UART2\r\n")

# 回环测试：临时短接 A2 和 A3，然后取消下面注释。
# uart.write(b"12345")
# print(uart.read(5))