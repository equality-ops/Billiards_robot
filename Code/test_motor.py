from smartcar import MOTOR_CONTROLLER
import time

motor = MOTOR_CONTROLLER(
    0,
    freq=13000,
    duty=0,
)
try:
    motor.duty(2500)
    time.sleep_ms(5000)
    motor.duty(-2500)
    time.sleep_ms(5000)
finally:
    motor.duty(0)
    motor.deinit()
