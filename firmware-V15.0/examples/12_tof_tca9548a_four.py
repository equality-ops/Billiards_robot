from smartcar import DL1X
import time

# Four identical VL53L4CD modules remain at address 0x29 because each one is
# isolated on a different TCA9548A downstream channel.
tofs = [DL1X(channel, timing_budget=20) for channel in range(2)]

try:
    while True:
        distances = []
        for tof in tofs:
            distances.append(tof.read())
        print(distances, "mm")
        time.sleep_ms(20)
finally:
    for tof in tofs:
        tof.deinit()
