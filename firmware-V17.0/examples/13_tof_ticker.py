from smartcar import ticker, DL1X
import time

# The C capture path runs inside the hard ticker interrupt.  capture_div=2 on
# channel 1 reduces the average I2C load; divider phases can still coincide.
tof0 = DL1X(0, capture_div=1, timing_budget=20)
tof1 = DL1X(1, capture_div=2, timing_budget=20)

pit = ticker(0)  # default TIM12
pit.capture_list(tof0, tof1)
pit.start(20)    # period should not be shorter than the sensor timing budget

try:
    while True:
        print("ch0 =", tof0.get(), "ch1 =", tof1.get())
        print("status0 =", tof0.status(), "status1 =", tof1.status())
        time.sleep_ms(100)
finally:
    pit.stop()
    tof0.deinit()
    tof1.deinit()
