from smartcar import TCA9548A, DL1X

mux = TCA9548A()  # I2C2, PB10/PB11, address 0x70

print("TCA initial mask:", hex(mux.mask()))
for channel in range(8):
    mux.select(channel)
    print("selected channel", channel, "mask =", hex(mux.mask()))
mux.disable()
print("disabled mask:", hex(mux.mask()))

# Probe populated channels through the integrated driver.  A missing sensor is
# reported as OSError.  Deinitialise successful probes so the channel can be
# reused later.
for channel in range(8):
    try:
        tof = DL1X(channel, timing_budget=20)
        print("channel", channel, "VL53L4CD =", tof.read(), "mm")
        tof.deinit()
    except OSError as exc:
        print("channel", channel, "not available:", exc)
