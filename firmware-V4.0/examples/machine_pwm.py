from machine import PWM
import time

# PWM0=PD14/TIM4_CH3，PWM1=PD15/TIM4_CH4。
# 两路共用 TIM4，因此必须使用相同频率，但占空比可以不同。
pwm0 = PWM("PWM0", freq=1000, duty_u16=32768)
pwm1 = PWM("PWM1", freq=1000, duty_u16=16384)


try:
    while True:
        time.sleep(1)
finally:
    pwm0.deinit()
    pwm1.deinit()