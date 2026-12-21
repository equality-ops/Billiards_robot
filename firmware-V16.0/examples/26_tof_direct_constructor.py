# V16 board acceptance: one direct VL53L4CD, no TCA. Not a host test.
# Recreates the real Python/C constructor with both supported bus frequencies.
from smartcar import DL1X
import time

for freq in (100000, 400000):
    tof = None
    try:
        tof = DL1X(direct=True, freq=freq, start=False, timing_budget=20)
        assert not tof.status()[5], "start=False must leave sensor stopped"
        tof.start()
        for sample in range(5):
            mm = tof.read()
            status = tof.status()
            print("freq=", freq, "mm=", mm, "status=", status)
            assert status[0] > 0 and status[3] == 0, "No successful cached sample"
            if status[2] != 0:
                print("Range status invalid: check target and optical conditions")
            time.sleep_ms(50)
        tof.stop()
        assert not tof.status()[5]
    except Exception as exc:
        print("CONSTRUCTOR/RANGING ERROR:", repr(exc), DL1X.diagnostics())
        raise
    finally:
        if tof is not None:
            tof.deinit()
print("PASS: direct constructor/start/read/stop/deinit at 100kHz and 400kHz")
