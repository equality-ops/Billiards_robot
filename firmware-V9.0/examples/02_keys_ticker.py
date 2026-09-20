# Four external active-low keys: PC0/PC1/PC2/PC3 to GND.
from smartcar import KEY_HANDLER, ticker
import time

key = None
pit = None
try:
    key = KEY_HANDLER(10)
    pit = ticker(0)  # TIM12
    pit.capture_list(key)
    pit.start(10)   # C capture works without a Python callback.
    last = None
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 15000:
        state = key.get()  # New snapshot on each call, not a live list.
        if state != last:
            print("keys", state)
            last = state
        key.clear()       # Held long press remains 2 until released.
        time.sleep_ms(20)
finally:
    if pit is not None:
        pit.stop()
    if key is not None:
        key.deinit()
