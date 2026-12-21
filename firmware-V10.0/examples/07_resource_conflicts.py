# Disconnect motor power. This tests exceptions, not physical waveforms.
from smartcar import encoder, MOTOR_CONTROLLER, ticker

enc = motor = pit = None
try:
    enc = encoder("A0", "A1")  # Own TIM2.
    try:
        unexpected = MOTOR_CONTROLLER(1, 13000, timer=2)
    except (ValueError, OSError) as exc:
        print("expected TIM2 conflict:", exc)
    else:
        unexpected.deinit()
        raise AssertionError("TIM2 conflict was not rejected")
    motor = MOTOR_CONTROLLER(0, 13000)  # Own TIM4, zero duty.
    pit = ticker(0, timer=4)
    try:
        pit.start(10)
    except (ValueError, OSError) as exc:
        print("expected TIM4 conflict:", exc)
    else:
        pit.stop()
        raise AssertionError("TIM4 conflict was not rejected")
finally:
    if pit is not None:
        pit.stop()
    if motor is not None:
        motor.deinit()
    if enc is not None:
        enc.deinit()
