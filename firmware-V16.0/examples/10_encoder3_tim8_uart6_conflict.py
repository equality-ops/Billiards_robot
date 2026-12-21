"""V11 ENCODER2: PC6/PC7 with TIM8 hardware quadrature decoding.

PC6/PC7 are also UART6 TX/RX. The firmware allows either peripheral, but
rejects simultaneous initialisation in both directions.
"""

from machine import UART
from smartcar import encoder


def uart_first_test():
    print("[1] UART6 first, then encoder")
    uart = UART(6, 115200)
    try:
        try:
            encoder("C6", "C7")
        except OSError as exc:
            print("expected conflict:", exc)
        else:
            raise AssertionError("encoder should not start while UART6 is active")
    finally:
        uart.deinit()


def encoder_first_test():
    print("[2] encoder first, then UART6")
    enc = encoder("C6", "C7")
    try:
        print("encoder timer =", enc.timer())  # must print 8
        try:
            UART(6, 115200)
        except OSError as exc:
            print("expected conflict:", exc)
        else:
            raise AssertionError("UART6 should not start while encoder is active")
    finally:
        enc.deinit()


uart_first_test()
encoder_first_test()
print("conflict checks completed")
