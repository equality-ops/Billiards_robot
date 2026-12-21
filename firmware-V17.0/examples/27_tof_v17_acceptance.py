# V17: standalone test. No main.py peripheral tasks, no ticker, no other I2C2 client.
from smartcar import DL1X
import time

print("FIRMWARE:", DL1X.diagnostics())
assert DL1X.diagnostics().get("transport") == "reload-v17", "Flash V17 first"
time.sleep_ms(200)
tof = None
try:
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    print("INIT OK")
    tof.info()
    good = 0
    for n in range(100):
        distance = tof.read()
        status = tof.status()
        print(n, "distance_mm=", distance, "range_status=", status[2], "status=", status)
        if status[2] == 0:
            good += 1
        time.sleep_ms(100)
    print("COMPLETE: 100 reads; range_status=0 count:", good)
    print("Place a suitable target in range; transport success alone is not ranging-quality validation.")
except OSError as exc:
    print("ERROR:", repr(exc))
    print("DIAG:", DL1X.diagnostics())  # print BEFORE cleanup can record another failure
    raise
finally:
    if tof is not None:
        try:
            tof.deinit()
        except OSError as exc:
            print("CLEANUP ERROR:", repr(exc), DL1X.diagnostics())
            raise
