# Manual board acceptance test: run in Thonny, wait for readings, Ctrl+C,
# then Ctrl+D for a real VM soft reset; run again >=20 times without power cycling.
# Intentionally NO deinit/finally: this exercises the firmware soft-reset hook.
# Do not save this as main.py until the interactive test has passed.
from smartcar import DL1X
import time

try:
    tof0 = DL1X(0, timing_budget=20, freq=400000)
    tof1 = DL1X(1, timing_budget=20, freq=400000)
    print("Soft-reset test started; Ctrl+C then Ctrl+D, then run again.")
    while True:
        print(tof0.read(), tof1.read(), tof0.status(), tof1.status())
        time.sleep_ms(100)
except OSError as exc:
    print("ERROR BEFORE RESET", repr(exc), DL1X.diagnostics())
    raise
