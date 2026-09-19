from machine import Pin
import time

led = Pin("LED_BLUE", Pin.OUT, value=0)
key = Pin("KEY_1", Pin.IN, Pin.PULL_DOWN)

while True:
    pressed = key.value()
    led.value(pressed)
    print("K1 =", pressed)
    time.sleep_ms(100)