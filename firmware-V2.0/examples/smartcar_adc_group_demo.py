from smartcar import ADC_Group
import time

# Both pins must be valid channels of the selected ADC peripheral.
adc = ADC_Group(1)
adc.addch("C0")
adc.addch("C1")

ADC_Group.init(
    1,
    period=ADC_Group.PMODE3,
    average=ADC_Group.AVG16,
)

while True:
    print(adc.read())  # two values, each normally 0..4095
    time.sleep_ms(100)