# V14 explicit legacy hard mode: NEVER allocate or print in this callback.
from smartcar import ticker
import time

ready = False
pit = ticker(0)


def hard_callback(t):
    global ready
    ready = True


try:
    pit.callback(hard_callback, hard=True)
    pit.start(10)
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 3000:
        if ready:
            ready = False
            # Boolean notification intentionally merges events; this is NOT counting.
        time.sleep_ms(1)
    pit.stop()
    print("explicit hard mode:", pit.stats())
finally:
    pit.stop()
