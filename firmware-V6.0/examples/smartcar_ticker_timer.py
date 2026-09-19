from smartcar import ticker
import time

# Default mapping when timer is omitted.
for ticker_id in range(4):
    pit = ticker(ticker_id)
    print("ticker", ticker_id, "uses TIM", pit.timer())
# Expected: 0->12, 1->13, 2->14, 3->15

# Explicit timer selection. Valid ticker timers are TIM1..TIM8 and TIM12..TIM17.
pit = ticker(0, timer=6)
print("custom ticker uses TIM", pit.timer())  # Expected: 6

count = 0
def on_tick(t):
    global count
    count += 1

pit.callback(on_tick)
pit.start(10)  # 10 ms period
try:
    time.sleep_ms(100)
    print("callback count =", count)
    print("hardware tick count =", pit.ticks())
finally:
    pit.stop()
