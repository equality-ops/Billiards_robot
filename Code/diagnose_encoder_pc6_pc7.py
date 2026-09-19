"""PC6/PC7 encoder software diagnostic for STM32H743 + smartcar V5.0.

Run this file from Thonny. During each indicated test window, slowly rotate the
encoder by hand. Do not create UART(6), another TIM3 encoder, or a ticker first.
"""

from machine import Pin
import time
import stm

GPIOC_AFRL = 0x58020820
TIM3_BASE = 0x40000400
TIM8_BASE = 0x40010400
TIM_SMCR = 0x08
TIM_CCER = 0x20
TIM_CNT = 0x24


def pin_af(pin_number):
    return (stm.mem32[GPIOC_AFRL] >> (pin_number * 4)) & 0xF


def timer_snapshot(base):
    return {
        "SMCR": stm.mem32[base + TIM_SMCR],
        "CCER": stm.mem32[base + TIM_CCER],
        "CNT": stm.mem32[base + TIM_CNT],
    }


print("=== PC6/PC7 encoder diagnostic ===")
print("Please stop other scripts and do not initialise UART(6).")
print()

# Stage 1: Verify that encoder electrical levels actually reach PC6/PC7.
a = Pin("C6", Pin.IN, Pin.PULL_UP)
b = Pin("C7", Pin.IN, Pin.PULL_UP)
last = (a.value(), b.value())
changes_a = 0
changes_b = 0
print("[1/2] GPIO input test: rotate the encoder for 6 seconds.")
print("initial A/B =", last)
end = time.ticks_add(time.ticks_ms(), 6000)
while time.ticks_diff(end, time.ticks_ms()) > 0:
    now = (a.value(), b.value())
    if now != last:
        if now[0] != last[0]:
            changes_a += 1
        if now[1] != last[1]:
            changes_b += 1
        print("A/B =", now)
        last = now
    time.sleep_ms(2)
print("GPIO changes: A =", changes_a, ", B =", changes_b)
if changes_a == 0 or changes_b == 0:
    print("WARNING: one or both phases did not change at the MCU pins.")
    print("This points to wiring, pin naming, voltage, ground, or encoder output.")
print()

# Stage 2: Show which alternate function/timer the current firmware selected.
from smartcar import encoder

enc = None
try:
    print("[2/2] Creating encoder('C6', 'C7').")
    enc = encoder("C6", "C7", invert=False, capture_div=1)

    af6 = pin_af(6)
    af7 = pin_af(7)
    print("selected GPIO AF: PC6 = AF%d, PC7 = AF%d" % (af6, af7))
    print("AF2 means TIM3; AF3 means TIM8; AF7 means USART6.")

    if af6 == 2 and af7 == 2:
        print("RESULT: current smartcar firmware selected TIM3, not TIM8.")
    elif af6 == 3 and af7 == 3:
        print("RESULT: smartcar selected TIM8.")
    elif af6 == 7 or af7 == 7:
        print("ERROR: PC6/PC7 are configured for USART6, so encoder counting cannot work.")
    else:
        print("WARNING: unexpected AF selection.")

    print("TIM3 before:", timer_snapshot(TIM3_BASE))
    print("TIM8 before:", timer_snapshot(TIM8_BASE))
    print("Rotate the encoder for another 6 seconds.")

    old3 = stm.mem32[TIM3_BASE + TIM_CNT]
    old8 = stm.mem32[TIM8_BASE + TIM_CNT]
    total = 0
    end = time.ticks_add(time.ticks_ms(), 6000)
    while time.ticks_diff(end, time.ticks_ms()) > 0:
        new3 = stm.mem32[TIM3_BASE + TIM_CNT]
        new8 = stm.mem32[TIM8_BASE + TIM_CNT]
        value = enc.read()  # read() actively captures the delta; get() alone does not.
        total += value
        if new3 != old3 or new8 != old8 or value:
            print("TIM3_CNT=%d TIM8_CNT=%d delta=%d total=%d" %
                  (new3, new8, value, total))
        old3, old8 = new3, new8
        time.sleep_ms(50)

    print("TIM3 after:", timer_snapshot(TIM3_BASE))
    print("TIM8 after:", timer_snapshot(TIM8_BASE))
    print("accumulated delta =", total)

except OSError as exc:
    print("OSError while creating encoder:", exc)
    print("If it says Timer(3) is already used, PC6/PC7 selected TIM3 and conflicts with PA6/PA7.")
except Exception as exc:
    print(type(exc).__name__ + ":", exc)
finally:
    if enc is not None:
        enc.deinit()

print()
print("Diagnostic finished.")
