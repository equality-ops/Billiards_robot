# Interactive acceptance: run, wait for samples, Ctrl+C then Ctrl+D.
# Repeat >=20 times without cycling sensor power. Intentionally no deinit/finally.
# Do NOT save as main.py during this test; soft reset must exercise firmware cleanup.
from smartcar import DL1X
import time

tof = DL1X(direct=True, freq=100000)
print("Ctrl+C then Ctrl+D, rerun without power cycling")
try:
    while True:
        print(tof.read(), tof.status())
        time.sleep_ms(100)
except OSError as exc:
    print("ERROR BEFORE RESET:", repr(exc), DL1X.diagnostics())
    raise
