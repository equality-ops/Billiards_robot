import machine

# V4.0 regression test: V3.0 failed while building the 43-item PWM tuple.
print("all groups:")
print(machine.pinmap())

for group in ("PIN", "UART", "SPI", "I2C", "IIC", "ADC", "PWM", "RESERVED"):
    value = machine.pinmap(group)
    print("\n", group)
    print(value)

print("\nIIC alias:", machine.IIC is machine.I2C)
print("pinmap regression test passed")
