from machine import Pin, SPI

# SPI2: SCK=PB13, MOSI=PB15, MISO=PB14, CS=PB12
spi = SPI(2, baudrate=1_000_000, polarity=0, phase=0)
cs = Pin("SPI2_NSS", Pin.OUT, value=1)
print(spi)

# 示例事务：具体命令必须按外部 SPI 芯片的数据手册修改。
cs.value(0)
spi.write(b"\x9f")
data = spi.read(3, 0xff)
cs.value(1)
print(data)