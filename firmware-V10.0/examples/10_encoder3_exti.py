"""V10 第三组编码器：PE10/PE15，GPIO EXTI 双边沿 x4 软件正交解码。"""

from smartcar import encoder, ticker
import machine
import time

sample_ready = False


def on_sample(_):
    global sample_ready
    sample_ready = True


enc = None
pit = None

try:
    # 第三组（按0开始编号为ENCODER2）不占用定时器。
    # 方向相反时交换E10/E15，或改为 invert=True。
    enc = encoder("E10", "E15", invert=False)
    print("encoder timer =", enc.timer())  # 软件模式应输出 None

    pit = ticker(2)  # 默认TIM14；只负责定期把累计边沿数转成一次delta
    pit.capture_list(enc)
    pit.callback(on_sample)
    pit.start(10)

    while True:
        if sample_ready:
            irq_state = machine.disable_irq()
            sample_ready = False
            machine.enable_irq(irq_state)
            print("delta pulses =", enc.get())
        time.sleep_ms(1)

finally:
    if pit is not None:
        pit.stop()
    if enc is not None:
        enc.deinit()
