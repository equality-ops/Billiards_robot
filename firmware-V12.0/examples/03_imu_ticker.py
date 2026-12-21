# Select the actual supported hardware; do not infer chipset from RX suffix.
from smartcar import IMU660RX, IMU963RX, ticker
import time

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
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        print("raw:", imu.get(), "status:", imu.status())
        time.sleep_ms(200)
finally:
    if pit is not None:
        pit.stop()
    if imu is not None:
        imu.deinit()
