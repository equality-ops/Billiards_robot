# V7 regression test: leave ticker running, then perform a Thonny/Ctrl-D soft reboot.
from smartcar import ticker

count = 0

def on_tick(ticker_obj):
    global count
    count += 1

pit = ticker(1)
print("ticker timer =", pit.timer())  # default: TIM13
pit.callback(on_tick)
pit.start(100)

print("ticker(1) started; this test intentionally does not call pit.stop().")
print("Now perform a Thonny soft reboot or press Ctrl-D in the friendly REPL.")
print("After main.py runs again, ticker(1) creation should still succeed.")