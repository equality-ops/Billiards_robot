from machine import *
from smartcar import *
import time
import math

# PWM0=PD14/TIM4_CH3，PWM1=PD15/TIM4_CH4。
# 两路共用 TIM4，因此必须使用相同频率，但占空比可以不同。
pwm0 = PWM("PWM0", freq=1000, duty_u16=0)
pwm1 = PWM("PWM1", freq=1000, duty_u16=16384)

pit1_ready = False
counter = 0
counter_MAX = 100
def pit1_callback(ticker_obj):
    global pit1_ready, counter
    # 这里可以在中断中读取编码器计数值，或者设置一个标志位，在主循环中读取。
    pit1_ready = True
    counter += 1
    if counter >= counter_MAX:
        counter = 0

pit = ticker(2)
print(pit.timer())
pit.callback(pit1_callback)
pit.start(20)

try:
    while True:
        if pit1_ready:
            pit1_ready = False

            duty = 0.5 * math.sin(2 * math.pi * counter / counter_MAX) + 0.5  # 正弦波占空比，范围 [0, 1]
            duty_u16 = int(duty * 65535)  # 转换为 16 位无符号整数
            pwm0.duty_u16(duty_u16)

            time.sleep_ms(1)
finally:
    pit.stop()
    pwm0.deinit()
    pwm1.deinit()


