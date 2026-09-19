from machine import I2C, IIC

# I2C1: SCL=PB8, SDA=PB9
i2c1 = I2C(1, freq=400_000)
print("I2C1 devices:", i2c1.scan())

# IIC 是本固件增加的 I2C 别名。
# IIC2: SCL=PB10, SDA=PB11
iic2 = IIC(2, freq=100_000)
print("IIC2 devices:", iic2.scan())