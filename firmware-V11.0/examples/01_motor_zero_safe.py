# Upload and run manually. Default: NO intentional motor movement.
from smartcar import MOTOR_CONTROLLER
import time

ALLOW_MOTION = False  # Lift wheels, check driver/enable/emergency stop first.
motors = []
try:
    for index in range(4):
        motor = MOTOR_CONTROLLER(index, 13000, duty=0)
        motors.append(motor)
        print("motor", index, "TIM", motor.timer(), "duty", motor.duty())
    if ALLOW_MOTION:
        # Only motor0; 5% for 200ms. Do not reverse a moving motor.
        motors[0].duty(500)
        time.sleep_ms(200)
        motors[0].duty(0)
    time.sleep_ms(200)
finally:
    for motor in motors:
        motor.deinit()
