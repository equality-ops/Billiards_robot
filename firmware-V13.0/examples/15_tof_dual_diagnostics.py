# Run by itself first: no machine.I2C/IMU/ticker operations on I2C2.
from smartcar import DL1X
import time

FREQ = 400000  # Use 100000 for BOTH channels if comparing bus speeds.
sensors = []
try:
    for channel in (0, 1):
        print("creating CH", channel)
        sensors.append(DL1X(channel, timing_budget=20, freq=FREQ))
    while True:
        for channel, sensor in enumerate(sensors):
            print("CH", channel, "mm", sensor.read(), "status", sensor.status())
        time.sleep_ms(50)
except OSError as exc:
    print("TOF ERROR:", repr(exc))
    print("DIAGNOSTICS:", DL1X.diagnostics())
    raise
finally:
    for sensor in sensors:
        try:
            sensor.deinit()
        except OSError as exc:
            print("cleanup error", repr(exc), DL1X.diagnostics())
