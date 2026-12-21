# Same-VM lifecycle test, NOT a physical soft-reset test. One direct VL53L4CD.
from smartcar import DL1X, TCA9548A
import time

for round_id in range(100):
    tof = None
    try:
        tof = DL1X(direct=True, freq=100000)
        for factory in (lambda: DL1X(direct=True), lambda: DL1X(1)):
            try:
                unexpected = factory()
            except ValueError:
                pass
            else:
                unexpected.deinit()
                raise AssertionError("Expected DL1X mode/ownership rejection")
        try:
            TCA9548A()
        except OSError as exc:
            assert exc.args[0] == 16, exc  # EBUSY, before any TCA I2C write
        else:
            raise AssertionError("Expected TCA guard")
        for _ in range(3):
            print("round", round_id, "mm", tof.read(), "status", tof.status())
        tof.stop()
        tof.start()
        tof.read()
    except OSError as exc:
        print("ERROR:", repr(exc), DL1X.diagnostics())
        raise
    finally:
        if tof is not None:
            tof.deinit()
    time.sleep_ms(10)
print("PASS: 100 direct create/read/stop/start/deinit rounds and mode guards")
