# Same-VM lifecycle test, NOT a power-cycle or a soft-reset test.
from smartcar import DL1X
import time

ROUNDS = 100
for round_id in range(ROUNDS):
    sensors = []
    try:
        for channel in (0, 1):
            sensors.append(DL1X(channel, timing_budget=20, freq=400000))
        for sample_id in range(5):
            print("round", round_id, "sample", sample_id,
                  "mm", [sensor.read() for sensor in sensors],
                  "status", [sensor.status() for sensor in sensors])
        # Explicit stop/start must remain usable.
        for sensor in sensors:
            sensor.stop()
            sensor.start()
            sensor.read()
    except OSError as exc:
        print("FAILED", round_id, repr(exc), DL1X.diagnostics())
        raise
    finally:
        for sensor in sensors:
            try:
                sensor.deinit()
            except OSError as exc:
                print("CLEANUP FAILED", repr(exc), DL1X.diagnostics())
                raise
    time.sleep_ms(10)
print("PASS", ROUNDS, "create/read/stop/start/deinit rounds")
