# Direct C capture; foreground reads cache. No other I2C2 access while running.
from smartcar import DL1X, ticker
import time

tof = None
pit = None
try:
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    pit = ticker(2)  # TIM14, unchanged from V14
    pit.capture_list(tof)
    pit.start(50)  # C capture works WITHOUT any Python callback
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        print("cached_mm=", tof.get(), "status=", tof.status())
        time.sleep_ms(200)
    pit.stop()
    status = tof.status()
    print("FINAL:", status, DL1X.diagnostics())
    assert status[0] > 0 and status[1] == 0, "Check sensor/bus diagnostics"
finally:
    if pit is not None:
        pit.stop()  # stop capture before deinitializing sensor
    if tof is not None:
        tof.deinit()
