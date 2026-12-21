# Use Seekfree Assistant mode, not the raw receive example at the same time.
from smartcar import WIRELESS_UART
import time

link = WIRELESS_UART(460800, uart=3)
try:
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        changed = link.data_analysis()
        if any(changed):
            print("updated:", changed, "values:", link.get_data())
        elapsed = time.ticks_diff(time.ticks_ms(), start)
        link.send_oscilloscope(elapsed / 1000, 1.25, -2.5)
        time.sleep_ms(20)
finally:
    link.deinit()
