from smartcar import ticker, encoder
import time

# PA0 and PA1 form TIM2 CH1/CH2 on STM32H743.
enc = encoder("A0", "A1", invert=False, capture_div=1)

sample_ready = False


def on_sample(ticker_obj):
    global sample_ready
    sample_ready = True


pit = ticker(1)
pit.capture_list(enc)  # C capture runs before on_sample
pit.callback(on_sample)
pit.start(10)

try:
    while True:
        if sample_ready:
            sample_ready = False
            print("delta pulses =", enc.get())
        time.sleep_ms(1)
finally:
    pit.stop()
    enc.deinit()