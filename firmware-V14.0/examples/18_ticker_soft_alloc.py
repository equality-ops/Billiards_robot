# V14 board test: Python allocations in the DEFAULT deferred callback.
# PC0/PC1/PC2/PC3 active-low keys; no motor output.
from smartcar import KEY_HANDLER, ticker
import micropython
import time

micropython.alloc_emergency_exception_buf(256)
key = None
pit = None
calls = 0
last_result = None


def on_tick(ticker_obj):
    global calls, last_result
    calls += 1
    # These allocate at RUN TIME, not just constant folding.
    values = [calls, float(calls) / 10.0]
    values.append(calls + 1)
    message = "sample=" + str(calls)
    last_result = {"message": message, "values": values, "keys": key.get()}
    # Slow the ticker during this printing demonstration, not the acquisition API.
    if calls % 10 == 0:
        print(last_result)


try:
    key = KEY_HANDLER(10)
    pit = ticker(2)  # TIM14. ticker(0) defaults to TIM12.
    pit.capture_list(key)
    pit.callback(on_tick, max_pending=64)  # hard=False is the V14 default.
    pit.start(10)
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        time.sleep_ms(20)
    pit.stop()
    print("V14 callback stats:", pit.stats())
    assert calls > 0 and last_result is not None
    assert pit.stats()["errors"] == 0
finally:
    if pit is not None:
        pit.stop()
    if key is not None:
        key.deinit()
