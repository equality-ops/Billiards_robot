from smartcar import encoder, ticker

# encoder("A0", "A1") reserves TIM2 immediately.
enc = encoder("A0", "A1")
pit = ticker(0, timer=2)

try:
    print("encoder timer =", enc.timer())
    print("ticker timer =", pit.timer())
    pit.start(10)
except OSError as exc:
    print("expected conflict:", exc)
    # Expected: Timer(2) is already used by smartcar
finally:
    pit.stop()
    enc.deinit()

# The ownership check covers smartcar encoder/ticker objects. It cannot detect
# every pyb.Timer or machine.PWM use, so do not assign the same TIM resource to
# those APIs at the same time.
