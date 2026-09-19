from machine import I2C

# I2C1: SCL=PB8, SDA=PB9
i2c1 = I2C(1, freq=400_000)
print("I2C1 devices:", i2c1.scan())

# I2C2: SCL=PB10, SDA=PB11
i2c2 = I2C(2, freq=100_000)
print("I2C2 devices:", i2c2.scan())
