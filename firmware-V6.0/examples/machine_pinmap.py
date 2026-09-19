import machine

print("all groups:")
print(machine.pinmap())

for group in ("PIN", "UART", "SPI", "I2C", "ADC", "PWM", "RESERVED"):
    value = machine.pinmap(group)
    print("\n", group)
    print(value)

print("pinmap test passed")
