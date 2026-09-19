from smartcar import ticker
import time

# The IRQ only changes a small flag. Printing is left to the main loop.
tick_ready = False


def on_tick(ticker_obj):
    global tick_ready
    tick_ready = True


pit = ticker(0)
pit.callback(on_tick)
pit.start(100)  # 100 ms

try:
    while True:
        if tick_ready:
            tick_ready = False
            print("ticks =", pit.ticks())
        time.sleep_ms(5)
finally:
    pit.stop()