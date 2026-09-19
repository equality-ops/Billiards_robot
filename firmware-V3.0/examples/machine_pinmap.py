import machine

print("all groups:")
print(machine.pinmap())

for group in ("PIN", "UART", "SPI", "I2C", "IIC", "ADC", "PWM", "RESERVED"):
    print("\n", group)
    print(machine.pinmap(group))