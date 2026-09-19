from machine import ADC
import time

# ADC0 是 PC0 的易读别名。
adc = ADC("ADC0")
while True:
    print(adc.read_u16())
    time.sleep_ms(200)