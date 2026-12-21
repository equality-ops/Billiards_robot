# V17: one VL53L4CD directly on I2C2, PB10 SCL / PB11 SDA. No TCA.
from smartcar import DL1X
import time

tof = None
try:
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    tof.info()
    while True:
        distance = tof.read()
        status = tof.status()
        print("distance_mm=", distance, "range_status=", status[2], "status=", status)
        time.sleep_ms(100)
except OSError as exc:
    print("ERROR:", repr(exc), DL1X.diagnostics())
    raise
finally:
    if tof is not None:
        try:
            tof.deinit()
        except OSError as exc:
            print("CLEANUP ERROR:", repr(exc), DL1X.diagnostics())
            raise
