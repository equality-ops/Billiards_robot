# Run ALONE before creating DL1X; one VL53L4CD, no TCA, no ticker.
from machine import I2C
import time

i2c = I2C(2, freq=100000)  # PB10 SCL, PB11 SDA
time.sleep_ms(100)
addresses = i2c.scan()
print("I2C2:", ["0x%02X" % a for a in addresses])
if 0x29 not in addresses:
    raise OSError("No sensor at 0x29: check power, ground, SCL/SDA, pullups and XSHUT")
model = i2c.readfrom_mem(0x29, 0x010F, 2, addrsize=16)
print("Model ID:", "%02X%02X" % (model[0], model[1]))
assert model == b"\xeb\xaa", "Expected VL53L4CD model EBAA"
print("PASS: address/model only, not a ranging test. Soft-reset before DL1X test.")
