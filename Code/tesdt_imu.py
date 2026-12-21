# Select the actual supported hardware; do not infer chipset from RX suffix.
from smartcar import IMU660RX, IMU963RX, ticker
from machine import *
import time

uart = UART(2, baudrate=115200, timeout=100)

MODEL = "IMU660RB"  # Or "IMU963RA" (different CS pin).
imu = None
pit = None
try:
    if MODEL == "IMU660RB":
        imu = IMU660RX(capture_div=1)  # SPI2, CS PB12
    elif MODEL == "IMU963RA":
        imu = IMU963RX(capture_div=1)  # SPI2, CS PE4
    else:
        raise ValueError("Unsupported model in this example")
    print("initial forced sample:", imu.read())
    pit = ticker(1)  # TIM13
    pit.capture_list(imu)
    pit.start(10)
    while True:
        data = imu.get()
        uart.write(f"{data[0]},{data[1]},{data[2]},{data[3]},{data[4]},{data[5]}\r\n")
    
finally:
    if pit is not None:
        pit.stop()
    if imu is not None:
        imu.deinit()


