"""
MOTOR_CONTROLLER 安全测试示例

默认只创建对象并保持 duty=0，不会主动转动电机。
确认接线、驱动器、电源和急停措施正确后，再把 ALLOW_MOTION 改成 True。

MOTOR_CONTROLLER duty 范围：
    -10000 ... 10000
负数和正数代表两个方向，绝对值表示占空比万分比：
    1000 = 10%，5000 = 50%，10000 = 100%。
"""

from smartcar import MOTOR_CONTROLLER
import time

# ==================== 用户设置 ====================
MOTOR_INDEX = 0          # 0、1、2、3，参见下方引脚表
PWM_FREQUENCY = 13000    # PWM频率，单位Hz
TEST_DUTY = 1000         # 10%占空比；首次测试建议不超过10%
RUN_TIME_MS = 1000       # 每个方向运行时间
STOP_TIME_MS = 500       # 换向前停止时间
ALLOW_MOTION = False     # 完成安全检查后才改成True

# 默认资源：
# index 0: PWM=PD14, DIR=PD15, TIM4
# index 1: PWM=PE5,  DIR=PE6,  TIM15
# index 2: PWM=PB8,  DIR=PD3,  TIM16
# index 3: PWM=PB9,  DIR=PD5,  TIM17

motor = None


def stop_motor():
    """把占空比设为0。"""
    if motor is not None:
        motor.duty(0)


try:
    # 构造时明确使用 duty=0，避免一创建对象就让电机转动。
    # 不传 timer 时使用该组电机的默认定时器。
    motor = MOTOR_CONTROLLER(
        MOTOR_INDEX,
        PWM_FREQUENCY,
        duty=0,
        invert=False,
    )

    print("MOTOR_CONTROLLER created")
    print("index =", MOTOR_INDEX)
    print("timer = TIM{}".format(motor.timer()))
    print("duty =", motor.duty())
    motor.info()

    if not ALLOW_MOTION:
        print("Safety mode: motor remains stopped.")
        print("Set ALLOW_MOTION = True only after checking the hardware.")
    else:
        # 正方向低速运行。
        print("Forward: duty =", TEST_DUTY)
        motor.duty(TEST_DUTY)
        time.sleep_ms(RUN_TIME_MS)

        # 必须先停转，再换方向。
        print("Stop before reversing")
        stop_motor()
        time.sleep_ms(STOP_TIME_MS)

        # 反方向低速运行。
        print("Reverse: duty =", -TEST_DUTY)
        motor.duty(-TEST_DUTY)
        time.sleep_ms(RUN_TIME_MS)

        print("Test complete, stopping motor")
        stop_motor()

except KeyboardInterrupt:
    print("KeyboardInterrupt: stopping motor")

except Exception as exc:
    print("Motor test failed:", repr(exc))
    raise

finally:
    # 无论正常结束、Ctrl+C还是发生异常，都先停止，再释放定时器和GPIO资源。
    if motor is not None:
        try:
            motor.duty(0)
        finally:
            motor.deinit()
    print("Motor resource released")
