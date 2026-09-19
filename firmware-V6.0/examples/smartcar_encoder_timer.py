from smartcar import encoder

# When timer is omitted, these four recommended pin pairs use fixed timers.
encoders = [
    encoder("A0", "A1"),    # TIM2
    encoder("A6", "A7"),    # TIM3
    encoder("C6", "C7"),    # TIM8 (not TIM3)
    encoder("E9", "E11"),   # TIM1
]

try:
    print("selected timers =", [enc.timer() for enc in encoders])
    # Expected: [2, 3, 8, 1]

    # read() immediately captures and returns the pulse delta since the
    # previous capture. Use get() when a ticker.capture_list() performs capture.
    print("current deltas =", [enc.read() for enc in encoders])
finally:
    for enc in encoders:
        enc.deinit()

# Explicit selection is also supported when both pins provide CH1/CH2 of it:
# enc = encoder("C6", "C7", timer=8, invert=False, capture_div=1)
