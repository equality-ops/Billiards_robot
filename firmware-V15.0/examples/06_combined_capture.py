# Requires an IMU660RB, four external keys and PA0/PA1 encoder.
# C captures before Python callback. No UART/printing/allocations in callback.
from smartcar import encoder, ticker, KEY_HANDLER, IMU660RX
import machine
import time

pending = 0

def on_tick(pit):
    global pending
    if pending < 1000:  # Bounded small integer, not an unbounded event queue.
        pending += 1

enc = key = imu = pit = None
try:
    enc = encoder("A0", "A1")  # Default TIM2
    key = KEY_HANDLER(10)
    imu = IMU660RX()
    pit = ticker(0)              # Default TIM12
    pit.capture_list(enc, key, imu)
    pit.callback(on_tick)
    pit.start(10)
    start = last_report = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        irq = machine.disable_irq()
        count = pending
        pending = 0
        machine.enable_irq(irq)
        if count and time.ticks_diff(time.ticks_ms(), last_report) >= 200:
            print("recent callbacks", count, "encoder cache", enc.get(),
                  "keys", key.get(), "imu", imu.get(), "status", imu.status())
            key.clear()
            last_report = time.ticks_ms()
        # Encoder cache is the latest capture delta, not a queue of every delta.
        # Slow printing/boolean flags cannot preserve every control-loop sample.
        time.sleep_ms(1)
finally:
    if pit is not None:
        pit.stop()
    for obj in (imu, key, enc):
        if obj is not None:
            obj.deinit()
