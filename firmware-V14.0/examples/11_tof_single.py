from smartcar import DL1X
import time

# One VL53L4CD on TCA9548A channel 0.
tof = DL1X(0, timing_budget=20)

try:
    while True:
        distance = tof.read()
        print("distance =", distance, "mm", "status =", tof.status())
        time.sleep_ms(50)
finally:
    tof.deinit()
