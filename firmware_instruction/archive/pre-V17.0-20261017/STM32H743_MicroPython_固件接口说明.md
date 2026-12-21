# STM32H743 MicroPython 固件接口说明（草案）

> **适用固件**：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6
>
> **接口基线**：`firmware-V11.0` 源码快照
>
> **文档日期**：2026-09-22
>
> **文档状态**：草案。本文档根据 RT1021 MicroPython 固件接口说明书的组织方式编写，但接口、引脚、定时器和资源限制以本 STM32H743 定制固件源码为准。

---

## 1. 重要说明

本固件不是 RT1021 固件的直接复制版本，而是基于 MicroPython STM32 端口，为 STM32H743VIT6 和 WEACTSTUDIO_MINI 板卡适配的版本。RT1021 说明书中的示例可以作为 API 设计参考，但不能直接把其中的引脚编号、定时器编号或外设复用关系套用到 STM32H743。

本文档分为三类信息：

- **已实现接口**：V11.0 源码中已有对应 C 实现。
- **板级固定分配**：当前板卡源码和 `machine.pinmap()` 中记录的默认资源。
- **验证状态**：V11.0 交付时完成了静态检查；本说明书不把静态检查等同于编译成功或硬件验证成功。

V11.0 的验证结论：

- 已完成源码快照、Python 示例 AST 语法检查、资源分配静态检查和 C 源码基础括号检查。
- **未在本次文档生成过程中重新编译固件、烧录固件或进行上板测试。**
- 使用前应按本板实际接线检查电源、电平、共地、USB、串口和外设冲突。

---

## 2. 固件启动和文件系统

### 2.1 启动文件

MicroPython 通常按照以下顺序处理启动脚本：

1. 启动时先执行根目录中的 `boot.py`（如果存在）。
2. 随后执行根目录中的 `main.py`（如果存在）。
3. 如果脚本执行完毕，设备进入 REPL；如果脚本进入无限循环，REPL 可能暂时无法使用。

`boot.py` 适合放置底层初始化、USB/网络配置等启动前逻辑；`main.py` 适合放置应用程序。若只存在其中一个文件，只执行存在的那个文件；若两个文件都存在，通常是 `boot.py` 先执行，然后执行 `main.py`。

### 2.2 REPL 和安全启动

为了避免 `main.py` 死循环导致无法修改程序，可以采用以下方式：

- 在 `main.py` 的循环中加入退出条件，例如检测 K1 按键或串口命令。
- 用 Thonny 发送软复位（Ctrl+D）前，先停止应用对象并释放定时器、串口、SPI 等资源。
- 如果固件/板卡提供安全启动或跳过 `main.py` 的方式，先进入安全模式，再通过 REPL 修改或删除 `main.py`。
- 暂时将 `main.py` 改名为其他文件，例如 `main.bak`，确认设备可以进入 REPL 后再修改程序。

示例：通过板载 K1（PC13）作为启动保护：

```python
from machine import Pin
import time

k1 = Pin("C13", Pin.IN, Pin.PULL_DOWN)

# 按下 K1 时不启动应用
if k1.value():
    print("safe mode: application skipped")
else:
    print("application start")
    # run_application()
```

不同硬件的按键有效电平可能不同；本板 K1 在板级配置中为 PC13，按下时读到高电平。

### 2.3 软复位

软复位是重新初始化 MicroPython 虚拟机和 Python 堆，但通常不等同于重新上电，也不一定会让 MCU 完成与硬复位完全相同的外围复位。Thonny 中的 `Ctrl+D` 通常会触发软复位。

本固件对 smartcar 对象提供了软复位清理：

- ticker 的 Python 根对象、定时器所有权和捕获列表会重新初始化。
- 电机 PWM 在 VM 清理前被拉低，避免旧对象继续驱动电机。
- 编码器、ticker、motor 的资源登记会恢复为空闲状态。
- IMU 和无线串口的模块级状态会重新初始化。

应用程序仍应显式执行 `stop()`、`deinit()`，尤其是正在发送数据、运行长时间回调或操作外部设备时。

---

## 3. 板卡概要和固定资源

### 3.1 板卡基本信息

| 项目 | 配置 |
|---|---|
| 板卡 | `WEACTSTUDIO_MINI_STM32H743` |
| MCU | `STM32H743VIT6` |
| CPU 时钟 | 源码目标为 480 MHz 配置 |
| USB FS | PA11 = USB_DM，PA12 = USB_DP |
| 调试接口 | PA13 = SWDIO，PA14 = SWCLK |
| 板载 K1 | PC13，按下为高电平 |
| 板载 LED | PE3，源码定义为 `LED_BLUE` |
| 用户存储 | 外部 SPI Flash / QSPI Flash；另有 microSD |

### 3.2 查询板卡资源

本固件增加了 `machine.pinmap()`：

```python
import machine

print(machine.pinmap())              # 查询全部分组
print(machine.pinmap("PIN"))        # GPIO 名称
print(machine.pinmap("UART"))       # UART 引脚
print(machine.pinmap("SPI"))        # SPI 引脚
print(machine.pinmap("I2C"))        # I2C 引脚
print(machine.pinmap("ADC"))        # ADC 引脚
print(machine.pinmap("PWM"))        # PWM 引脚
print(machine.pinmap("RESERVED"))   # 板级保留资源
print(machine.pinmap("MOTOR"))
print(machine.pinmap("ENCODER"))
print(machine.pinmap("TICKER"))
print(machine.pinmap("KEY"))
print(machine.pinmap("IMU"))
print(machine.pinmap("WIRELESS"))
```

本接口返回的是元组和字典。如果一次在 REPL 中打印所有分组，输出内容可能较多；建议一次只查询一个分组。

当前支持的分组名称为：

```text
PIN / UART / SPI / I2C / ADC / PWM / RESERVED
MOTOR / ENCODER / TICKER / KEY / IMU / WIRELESS
```

`IIC` 不再作为单独别名；请统一使用 `I2C`。

---

## 4. `machine` 库

`machine` 是 MicroPython 的底层硬件接口模块。本板使用 STM32 原生外设驱动，并根据板卡配置提供固定的默认引脚。

```python
import machine
```

### 4.1 `machine.Pin`

#### 构造

```python
from machine import Pin

pin = Pin(id, mode, pull=None, value=None, drive=0, alt=-1)
```

常用模式和常量：

```python
Pin.IN
Pin.OUT
Pin.OPEN_DRAIN
Pin.PULL_UP
Pin.PULL_DOWN
Pin.PULL_NONE
Pin.IRQ_RISING
Pin.IRQ_FALLING
Pin.IRQ_HIGH_LEVEL
Pin.IRQ_LOW_LEVEL
```

STM32H743 推荐使用板卡丝印对应的字符串名称，例如 `"A0"`、`"C13"`、`"E3"`。

#### 常用方法

```python
p.value()          # 读取电平
p.value(1)         # 设置输出电平
p.on()             # 输出高
p.off()            # 输出低
p.high()           # 输出高
p.low()            # 输出低
p.toggle()         # 翻转输出
p.init(...)        # 重新配置
p.irq(...)         # 配置外部中断
p.mode()           # 查询模式（以当前端口实现为准）
p.pull()           # 查询上下拉（以当前端口实现为准）
p.af()             # 查询复用功能（以当前端口实现为准）
```

#### GPIO 示例

```python
from machine import Pin
import time

led = Pin("E3", Pin.OUT, value=0)
key = Pin("C13", Pin.IN, Pin.PULL_DOWN)

for _ in range(5):
    led.toggle()
    print("K1 =", key.value())
    time.sleep_ms(200)
```

#### GPIO 中断示例

```python
from machine import Pin

irq_flag = False

def on_key(pin):
    global irq_flag
    irq_flag = True

key = Pin("C13", Pin.IN, Pin.PULL_DOWN)
key.irq(handler=on_key, trigger=Pin.IRQ_RISING)
```

中断回调中不要打印、分配大对象、读写文件或执行长时间计算。推荐只设置标志位，在主循环中处理实际工作。

---

### 4.2 `machine.ADC`

用于读取 STM32H743 的 ADC 通道。当前板级常用 ADC 引脚包括：

```text
A0 A1 A2 A3 A4 A5 A6 A7
B0 B1
C0 C1 C2 C3 C4 C5
```

#### 构造和读取

```python
from machine import ADC

adc = ADC("A0")
value = adc.read_u16()       # 0..65535
```

常用方法：

```python
adc.init(...)
adc.deinit()
adc.read_u16()
adc.read_uv()                # 如果当前构建启用该方法
```

示例：

```python
from machine import ADC
import time

adc = ADC("A0")
while True:
    print(adc.read_u16())
    time.sleep_ms(100)
```

注意：ADC 引脚不能同时被配置成数字输出、编码器、按键或其他复用外设。`ADC_Group` 使用的是 C 层快速采集接口，见第 5.2 节。

---

### 4.3 `machine.PWM`

用于使用 STM32 定时器输出 PWM。PWM 引脚必须具备对应的 `TIMx_CHy` 复用功能。

#### 构造

```python
from machine import Pin, PWM

pwm = PWM(Pin("D14"), freq=20000, duty_u16=0)
```

常用属性和方法：

```python
pwm.freq()                 # 查询频率
pwm.freq(20000)            # 设置频率
pwm.duty_u16()             # 查询 0..65535 占空比
pwm.duty_u16(32768)        # 设置占空比
pwm.duty_ns(1000)          # 用纳秒设置高电平宽度
pwm.init(...)
pwm.deinit()
```

示例：

```python
from machine import Pin, PWM
import time

pwm = PWM(Pin("D14"), freq=1000, duty_u16=0)
for duty in (0, 16000, 32000, 48000, 65535):
    pwm.duty_u16(duty)
    time.sleep_ms(300)
pwm.deinit()
```

资源注意：`D14/D15` 是 `MOTOR_CONTROLLER(0)` 的默认 PWM/DIR 组合，使用普通 `machine.PWM("D14")` 时不要再创建 MOTOR0。

---

### 4.4 `machine.UART`

#### 板级默认引脚

| UART | TX | RX | 备注 |
|---|---|---|---|
| UART1 | PA9 | PA10 | 普通串口 |
| UART2 | PA2 | PA3 | 普通串口 |
| UART3 | PD8 | PD9 | WIRELESS_UART 默认端口 |
| UART4 | PD1 | PD0 | 普通串口 |
| UART5 | PB13 | PB12 | 与 IMU 的 SPI2 引脚冲突 |
| UART6 | PC6 | PC7 | 与 ENCODER2/TIM8 互斥 |
| UART7 | PE8 | PE7 | WIRELESS_UART 可选端口 |
| UART8 | PE1 | PE0 | 普通串口 |

#### 构造和使用

```python
from machine import UART

uart = UART(2, 115200, bits=8, parity=None, stop=1,
            timeout=100, timeout_char=10)
uart.write(b"hello\r\n")
line = uart.readline()
uart.deinit()
```

常用方法：

```python
uart.init(...)
uart.deinit()
uart.any()
uart.read([n])
uart.readinto(buf[, nbytes])
uart.readline()
uart.write(buf)
uart.flush()
uart.sendbreak()
uart.irq(...)
```

#### UART6 与 TIM8 编码器冲突

PC6/PC7 同时具有以下复用功能：

```text
PC6 = USART6_TX / TIM8_CH1
PC7 = USART6_RX / TIM8_CH2
```

因此：

- 先初始化 UART6，再创建 `encoder("C6", "C7")`，会报资源冲突。
- 先创建 C6/C7 编码器，再初始化 UART6，也会报资源冲突。
- 必须先对现有对象调用 `deinit()`，释放引脚和外设后再切换。

示例：

```python
from machine import UART

uart6 = UART(6, 115200)
# 此时不能再创建 encoder("C6", "C7")

uart6.deinit()
```

---

### 4.5 `machine.SPI`

#### 板级 SPI 分配

| SPI | SCK | MOSI | MISO | NSS/CS | 备注 |
|---|---|---|---|---|---|
| SPI1 | PB3 | PD7 | PB4 | PD6 | 板载 SPI Flash，保留 |
| SPI2 | PB13 | PB15 | PB14 | PB12 | IMU660/963RX 使用 |
| SPI3 | PB3 | PB5 | PB4 | PA4 | 与板载存储资源共享，保留 |
| SPI4 | PE12 | PE14 | PE13 | PE4 | 可作为用户 SPI；PE4 是 IMU963 CS |

SPI1、SPI3 与板载存储资源存在冲突，不建议在应用中随意重配置。

#### 构造和使用

```python
from machine import SPI, Pin

spi = SPI(2, baudrate=10_000_000, polarity=0, phase=0,
          bits=8, firstbit=SPI.MSB,
          sck=Pin("B13"), mosi=Pin("B15"), miso=Pin("B14"))
cs = Pin("B12", Pin.OUT, value=1)

cs(0)
spi.write_readinto(b"\x80\x0F", bytearray(2))
cs(1)
spi.deinit()
```

常用方法：

```python
spi.init(...)
spi.deinit()
spi.read(nbytes, write=0)
spi.readinto(buf, write=0)
spi.write(buf)
spi.write_readinto(out, in_)
```

IMU 类已经直接占用 SPI2；使用 IMU 时不应再通过 `machine.SPI(2)` 初始化同一总线。

---

### 4.6 `machine.I2C`

#### 板级默认引脚

| I2C | SCL | SDA |
|---|---|---|
| I2C1 | PB8 | PB9 |
| I2C2 | PB10 | PB11 |

#### 构造和使用

```python
from machine import I2C, Pin

i2c = I2C(1, scl=Pin("B8"), sda=Pin("B9"), freq=400000)
print(i2c.scan())

# 向地址 0x68 的寄存器 0x10 写一个字节
i2c.writeto_mem(0x68, 0x10, b"\x01")
value = i2c.readfrom_mem(0x68, 0x10, 1)
```

常用方法：

```python
i2c.init(...)
i2c.deinit()
i2c.scan()
i2c.readfrom(addr, nbytes)
i2c.readfrom_into(addr, buf)
i2c.writeto(addr, buf, stop=True)
i2c.readfrom_mem(addr, memaddr, nbytes)
i2c.readfrom_mem_into(addr, memaddr, buf)
i2c.writeto_mem(addr, memaddr, buf)
```

I2C 总线需要外部上拉；连接多个设备时要确认地址不同，并确认没有和 PWM、电机或 CAN 引脚复用冲突。

---

### 4.7 `machine.Timer`

`machine.Timer` 是 STM32 原生定时器接口，适合普通周期回调；smartcar 的 `ticker` 是另一套带采集列表和资源登记的高实时性接口。

示例：

```python
from machine import Timer

counter = 0

def on_timer(t):
    global counter
    counter += 1

t = Timer(6)
t.init(freq=100, callback=on_timer)
```

常用方法包括：

```python
t.init(...)
t.deinit()
t.callback(func)
t.freq([value])
t.prescaler([value])
t.period([value])
t.counter([value])
t.source_freq()
t.channel(...)
```

普通 `machine.Timer` 与 smartcar 对象共用 STM32 定时器资源。不要使用已经分配给 smartcar 的定时器，否则可能发生硬件重配置。

---

### 4.8 `machine.DAC`

本板启用 DAC。具体可用 DAC 通道以 STM32H743 芯片和当前端口构建为准。常见接口形式：

```python
from machine import DAC

dac = DAC(1)
dac.write(128)
dac.deinit()
```

STM32 端口还可能提供噪声、三角波和定时输出接口：

```python
dac.noise(1000)
dac.triangle(1000)
dac.write_timed(buf, timer)
```

使用前建议在 REPL 执行 `help(DAC)`，确认当前构建导出的构造参数和方法。

---

### 4.9 `machine.RTC`

本板启用 RTC。STM32 端口使用日期时间元组配置和读取时间：

```python
from machine import RTC

rtc = RTC()
print(rtc.datetime())
rtc.datetime((2026, 9, 22, 2, 12, 30, 0, 0))
```

另外可根据构建支持使用：

```python
rtc.init(...)
rtc.wakeup(...)
rtc.calibration(...)
rtc.info()
```

日期时间元组的具体字段顺序以当前固件 `help(RTC)` 为准。

---

### 4.10 `machine.WDT`

用于在程序失控时自动复位：

```python
from machine import WDT

wdt = WDT(timeout=2000)
while True:
    # 主循环必须定期喂狗
    wdt.feed()
```

不要在可能长时间阻塞、调试单步或等待用户输入的代码中盲目启用很短的看门狗超时。

---

### 4.11 `machine.SDCard`

本板启用 SDMMC microSD：

```text
CK  = PC12
CMD = PD2
D0  = PC8
D1  = PC9
D2  = PC10
D3  = PC11
DETECT = PD4
```

构造方式随当前 MicroPython 版本而定，常见形式：

```python
from machine import SDCard

sd = SDCard()
```

挂载示例：

```python
import os
from machine import SDCard

sd = SDCard()
os.mount(sd, "/sd")
print(os.listdir("/sd"))
```

如果启动时显示 `can't mount SD card`，不一定表示主程序失败；请先确认是否插入 SD 卡、卡座检测脚电平和供电是否正常。

---

### 4.12 `machine.CAN` 和其他构建相关接口

板级配置声明了：

```text
CAN1_TX = PB9
CAN1_RX = PB8
```

由于 CAN、I2C1、MOTOR2/MOTOR3 和部分 PWM 复用资源可能重叠，使用前应通过 `machine.pinmap()` 和芯片数据手册核对复用关系。

某些 MicroPython 构建还可能包含 I2C target、I2S、SoftI2C、SoftSPI 等接口；它们是否导出取决于构建选项。建议用以下方式确认当前固件：

```python
import machine
print(dir(machine))
help(machine)
```

---

### 4.13 `machine` 模块级函数

当前板级源码明确增加或启用的常用入口包括：

```python
machine.info()
machine.rng()
machine.sleep(ms)
machine.disable_irq()
machine.enable_irq(state)
machine.reset()
machine.soft_reset()
machine.freq()
machine.pinmap()
```

关闭中断示例：

```python
import machine

state = machine.disable_irq()
try:
    # 只执行很短的临界区
    pass
finally:
    machine.enable_irq(state)
```

不要长时间关闭中断，否则会影响 USB、串口、定时器、系统节拍和其他实时任务。

---

## 5. `smartcar` 库

导入方式：

```python
from smartcar import ticker, ADC_Group, encoder
from smartcar import MOTOR_CONTROLLER, KEY_HANDLER
from smartcar import IMU660RX, IMU963RX, WIRELESS_UART
```

参考 PDF 中的部分传感器类来自 `seekfree`。本固件将新扩展类同时导出到 `seekfree`，因此下面的导入也可用：

```python
from seekfree import MOTOR_CONTROLLER, KEY_HANDLER
from seekfree import IMU660RX, IMU963RX, WIRELESS_UART
```

`ticker`、`ADC_Group` 和 `encoder` 主要从 `smartcar` 导入。

### 5.1 设计原则

smartcar 的快速采集路径使用 C 实现，减少 Python 查找和对象分配开销，但这不意味着所有操作都可以在硬中断中执行：

- 中断/快速采集函数不应 `print()`。
- 中断回调中只设置标志位。
- `get()`、`status()` 和 `read()` 会创建 Python 对象，应在主循环中调用。
- SPI 采集有有界轮询时间，仍可能占用中断时间。
- 多个高频中断可能互相延迟或合并，必须实测最坏情况。

### 5.2 `ADC_Group`

用于把同一个 ADC 外设下的多个通道组织起来，通过 C 代码批量采集。

#### 构造

```python
from smartcar import ADC_Group

adc_group = ADC_Group(1)
adc_group.addch("A0")
adc_group.addch("A1")
ADC_Group.init(1, period=ADC_Group.PMODE3,
               average=ADC_Group.AVG16)
```

`ADC_Group` 只能把同一个 ADC 模块的通道放在同一组中。当前实现支持 ADC1 和 ADC2，实际可用引脚应结合 `machine.pinmap("ADC")` 核对。

#### 常量

```python
ADC_Group.PMODE0
ADC_Group.PMODE1
ADC_Group.PMODE2
ADC_Group.PMODE3
ADC_Group.AVG1
ADC_Group.AVG4
ADC_Group.AVG8
ADC_Group.AVG16
ADC_Group.AVG32
```

#### 方法

```python
adc_group.addch(pin)
adc_group.capture()
values = adc_group.get()
values = adc_group.read()
```

- `capture()`：触发一次转换，把结果写入 C 缓冲区。
- `get()`：读取最近一次转换结果，不主动触发转换。
- `read()`：触发转换并返回最新结果。

#### 示例

```python
from smartcar import ADC_Group

adc = ADC_Group(1)
adc.addch("A0")
adc.addch("A1")
ADC_Group.init(1, period=ADC_Group.PMODE3,
               average=ADC_Group.AVG16)

print(adc.read())
```

将 `ADC_Group` 放入 ticker：

```python
from smartcar import ADC_Group, ticker

adc = ADC_Group(1)
adc.addch("A0")
adc.addch("A1")
ADC_Group.init(1)

pit = ticker(0)
pit.capture_list(adc)
pit.start(10)
```

---

### 5.3 `encoder`

用于正交编码器 AB 相采集。推荐引脚使用 STM32 定时器编码器模式硬件 x4 解码。

#### 构造

```python
from smartcar import encoder

enc = encoder("A0", "A1", invert=False, capture_div=1)
```

也可以显式指定定时器：

```python
enc = encoder("C6", "C7", invert=False,
              capture_div=1, timer=8)
```

参数：

| 参数 | 说明 |
|---|---|
| `phase_a` | A 相引脚名 |
| `phase_b` | B 相引脚名 |
| `invert` | 是否反向计数 |
| `capture_div` | 每多少次 capture 更新一次数据，范围 1..65535 |
| `timer` | 可选硬件定时器编号；不传时按推荐引脚自动选择 |

#### 默认编码器分配

| 编码器 | A 相 | B 相 | 默认定时器 | 实现 |
|---|---|---|---|---|
| ENCODER0 | PA0 | PA1 | TIM2 | TIM2_CH1/CH2，硬件 x4 |
| ENCODER1 | PA6 | PA7 | TIM3 | TIM3_CH1/CH2，硬件 x4 |
| ENCODER2 | PC6 | PC7 | TIM8 | TIM8_CH1/CH2，硬件 x4 |
| ENCODER3 | PE9 | PE11 | TIM1 | TIM1_CH1/CH2，硬件 x4 |

#### 方法

```python
enc.capture()
count = enc.get()
count = enc.read()
timer_id = enc.timer()
enc.deinit()
```

- `capture()`：请求一次采集。
- `get()`：读取当前计数，不主动触发采集。
- `read()`：采集并返回计数。
- `timer()`：返回当前实际使用的 TIM 编号。
- `deinit()`：停止并释放资源。

#### 示例：编码器 + ticker

```python
from smartcar import encoder, ticker
import time

enc = encoder("A0", "A1", invert=False, capture_div=1)
pit = ticker(1)
pit.capture_list(enc)
pit.start(10)

try:
    for _ in range(100):
        print("delta/count =", enc.get())
        time.sleep_ms(50)
finally:
    pit.stop()
    enc.deinit()
```

#### UART6 互斥

`encoder("C6", "C7")` 使用 TIM8，同时占用 PC6/PC7；UART6 也使用 PC6/PC7。两者不可同时初始化。必须先释放其中一个对象。

---

### 5.4 `ticker`

`ticker` 是 smartcar 的周期采集和回调对象。构造参数是逻辑编号，也可以用 `timer=` 显式指定定时器。

```python
from smartcar import ticker

pit = ticker(1)
```

#### 默认定时器

| ticker | 默认定时器 |
|---|---|
| `ticker(0)` | TIM12 |
| `ticker(1)` | TIM13 |
| `ticker(2)` | TIM14 |
| `ticker(3)` | TIM6 |

TIM7 保持空闲。构造时也可以显式指定 `timer=6`、`timer=12` 等有效定时器，但必须避免和其他 smartcar 对象冲突。

```python
pit = ticker(0, timer=12)
```

#### 方法

```python
pit.callback(func)
pit.capture_list(obj1, obj2, ...)
pit.start(period_ms)
pit.stop()
pit.ticks()
pit.timer()
```

`capture_list()` 当前最多绑定 8 个对象，支持：

- `ADC_Group`
- `encoder`
- `KEY_HANDLER`
- `IMU660RX`
- `IMU963RX`

不支持把 `MOTOR_CONTROLLER` 或 `WIRELESS_UART` 放入采集列表。

#### 示例：定时采集并回调

```python
from smartcar import ticker, encoder

enc = encoder("A0", "A1")
ready = False

def on_tick(t):
    global ready
    ready = True

pit = ticker(1)
pit.capture_list(enc)
pit.callback(on_tick)
pit.start(10)

try:
    while True:
        if ready:
            ready = False
            print("encoder =", enc.get())
finally:
    pit.stop()
    enc.deinit()
```

#### 软复位注意事项

如果看到：

```text
ticker(1) is already running
```

通常表示同一 ticker 编号的旧对象仍被资源登记表或定时器占用。V11 已在端口初始化阶段清理 smartcar 根对象，并在软复位前停止电机 PWM；应用层仍建议使用 `try/finally` 调用 `pit.stop()`。

---

### 5.5 `MOTOR_CONTROLLER`

控制一组“PWM + DIR”电机接口。当前实现不是双 PWM H 桥接口，不包含专用死区、过流保护、闭环控制或硬件急停。

#### 构造

```python
from smartcar import MOTOR_CONTROLLER

motor = MOTOR_CONTROLLER(index=0, freq=20000,
                         duty=0, invert=False)
```

也可用位置参数：

```python
motor = MOTOR_CONTROLLER(0, 20000)
```

参数：

| 参数 | 范围/说明 |
|---|---|
| `index` | 0~3 |
| `freq` | 1..100000 Hz |
| `duty` | -10000..10000，默认 0 |
| `invert` | 反向逻辑 |
| `timer` | 可选自定义定时器，必须和 PWM 引脚存在有效复用 |

#### 默认引脚和定时器

| 电机 | PWM | DIR | 默认定时器/通道 | 资源备注 |
|---|---|---|---|---|
| MOTOR0 | PD14 | PD15 | TIM4_CH3 | 与普通 PWM0/PWM1 资源冲突 |
| MOTOR1 | PE5 | PE6 | TIM15_CH1 | 与部分 SPI4 复用冲突 |
| MOTOR2 | PB8 | PD3 | TIM16_CH1 | 与 I2C1/CAN1 资源冲突 |
| MOTOR3 | PB9 | PD5 | TIM17_CH1 | 与 I2C1/CAN1 资源冲突 |

#### 方法和常量

```python
motor.duty()          # 读取当前 duty
motor.duty(3000)      # 正转/方向由符号和 invert 决定
motor.timer()         # 查询定时器编号
motor.info()
motor.help()
motor.deinit()
```

索引常量：

```python
MOTOR_CONTROLLER.PWM_D14_DIR_D15
MOTOR_CONTROLLER.PWM_E5_DIR_E6
MOTOR_CONTROLLER.PWM_B8_DIR_D3
MOTOR_CONTROLLER.PWM_B9_DIR_D5
```

#### 示例

```python
from smartcar import MOTOR_CONTROLLER
import time

motor = MOTOR_CONTROLLER(
    MOTOR_CONTROLLER.PWM_D14_DIR_D15,
    freq=20000,
    duty=0,
)

try:
    motor.duty(2500)
    time.sleep_ms(1000)
    motor.duty(-2500)
    time.sleep_ms(1000)
finally:
    motor.duty(0)
    motor.deinit()
```

构造时如果直接传入非零 `duty`，电机可能立即转动。调试时建议始终从 `duty=0` 开始，并确认电机驱动器已经正确接地。

---

### 5.6 `KEY_HANDLER`

提供 4 组低有效按键的 C 层消抖、短按和长按检测。当前默认引脚为：

```text
KEY1 = PC0
KEY2 = PC1
KEY3 = PC2
KEY4 = PC3
```

按键一端接 GPIO，另一端接地；固件使用上拉输入。

板载 K1 为 PC13，不属于 `KEY_HANDLER` 的四组外接按键。

#### 构造

```python
from smartcar import KEY_HANDLER

keys = KEY_HANDLER(period=10)
```

`period` 为计划调用 `capture()` 的周期，范围 1..100 ms。建议让 `ticker.start(period)` 与它一致。

#### 状态定义

| 返回值 | 含义 |
|---|---|
| 0 | 无事件 |
| 1 | 短按释放 |
| 2 | 长按 |

默认参数：

- 消抖约 100 ms。
- 长按约 500 ms。
- `get()` 返回 4 项新列表 `[KEY1, KEY2, KEY3, KEY4]`。
- 长按尚未释放时，清除操作不会强制删除长按状态。

#### 方法

```python
keys.capture()
keys.get()
keys.read()
keys.clear()
keys.clear(1)       # 只清 KEY1
keys.get_period()
keys.info()
keys.help()
keys.deinit()
```

#### 示例：使用 ticker 扫描

```python
from smartcar import KEY_HANDLER, ticker

keys = KEY_HANDLER(period=10)
pit = ticker(0)
pit.capture_list(keys)
pit.start(10)

try:
    while True:
        state = keys.get()
        if state[0] == 1:
            print("KEY1 short press")
            keys.clear(1)
        elif state[0] == 2:
            print("KEY1 long press")
            keys.clear(1)
finally:
    pit.stop()
    keys.deinit()
```

漏掉过短的扫描周期可能无法恢复已经发生的短脉冲；应优先降低主循环负担、保持 ticker 周期稳定，并在主循环读取事件。

---

### 5.7 `IMU660RX` 和 `IMU963RX`

当前 C 实现针对以下器件系列：

- `IMU660RX`：IMU660RB，底层使用 LSM6DSR。
- `IMU963RX`：IMU963RA，包含 LSM6DSR 和 QMC5883L 磁力计通路。

`RX` 是接口系列名称，不代表所有后缀传感器都使用同一寄存器协议。当前实现不会对未确认的型号伪造数据。

#### 引脚

两类 IMU 共用 SPI2：

```text
SPI2_SCK  = PB13
SPI2_MISO = PB14
SPI2_MOSI = PB15
IMU660RX_CS = PB12
IMU963RX_CS = PE4
```

SPI2 同时与 UART5、SPI2 原生接口共享引脚；使用 IMU 时建议把 SPI2 保留给 IMU C 驱动。

#### 构造

```python
from smartcar import IMU660RX, IMU963RX

imu660 = IMU660RX(capture_div=1)
imu963 = IMU963RX(capture_div=1)
```

`capture_div` 范围为 1..65535。ticker 每触发 `capture_div` 次才更新一次传感器数据。

#### 方法

```python
imu.capture()
values = imu.get()
values = imu.read()
imu.status()
imu.info()
imu.help()
imu.deinit()
```

返回数据：

- IMU660RX：`[ax, ay, az, gx, gy, gz]`
- IMU963RX：`[ax, ay, az, gx, gy, gz, mx, my, mz]`

这些是原始有符号 16 位数，不是已经转换成国际单位的浮点量。

`status()` 返回：

```text
(samples, errors, mag_updates, last_errno)
```

#### 示例：手动读取

```python
from smartcar import IMU660RX

imu = IMU660RX(capture_div=1)
try:
    print(imu.read())
    print("status =", imu.status())
finally:
    imu.deinit()
```

#### 示例：ticker 采集

```python
from smartcar import IMU963RX, ticker

imu = IMU963RX(capture_div=1)
pit = ticker(2)
pit.capture_list(imu)
pit.start(10)

try:
    # get() 只读取缓存，不会在这里重新发起 SPI 事务
    print(imu.get())
finally:
    pit.stop()
    imu.deinit()
```

限制：

- `init`、`deinit`、`read` 和手动 `capture` 必须在前台上下文调用。
- ticker 快速路径不分配 Python 对象，也不在中断中抛异常；错误通过 `status()` 统计。
- 当前没有 DMA、姿态融合、标定、角度计算或 SI 单位转换。
- 读取频率高于传感器 ODR 不会提高物理数据更新率。
- 两个 IMU 共用 SPI2，总线访问由 C 层锁保护。

---

### 5.8 `WIRELESS_UART`

提供两组串口和逐飞助手风格的数据收发接口。它只是 UART 协议层，不包含无线芯片射频初始化、AT 指令、信道配置或 RTS/CTS 驱动。

#### 默认端口

| 参数 `uart` | TX | RX | 默认波特率 |
|---|---|---|---|
| 3 | PD8 | PD9 | 460800 |
| 7 | PE8 | PE7 | 460800 |

两路可以同时创建，但每一路只能有一个活动对象。

#### 构造

```python
from smartcar import WIRELESS_UART

wireless = WIRELESS_UART(460800)
wireless7 = WIRELESS_UART(460800, uart=7)
```

波特率范围：1200..3000000，格式为 8N1。

#### 方法

```python
wireless.send_str("hello")
wireless.send_bytearray(buf, length)
wireless.receive_bytearray(buf, length)
wireless.send_oscilloscope(d1, d2, ...)
wireless.data_analysis()
wireless.get_data()
wireless.send_ccd_image(index)
wireless.uart()
wireless.info()
wireless.help()
wireless.deinit()
```

`send_oscilloscope()` 支持 1..8 个数字，底层使用 float32 小端格式和帧校验。`data_analysis()` 解析接收流中的调参帧，返回 8 项更新标志；`get_data()` 返回 8 个调参浮点缓存。

#### 示例

```python
from smartcar import WIRELESS_UART
import time

wireless = WIRELESS_UART(460800, uart=3)
rx = bytearray(64)

try:
    wireless.send_str("hello from STM32H743\r\n")
    wireless.send_oscilloscope(1.0, 2.0, 3.0)

    while True:
        n = wireless.receive_bytearray(rx, len(rx))
        if n:
            print("received", n, rx[:n])
        flags = wireless.data_analysis()
        if any(flags):
            print("parameters", wireless.get_data())
        time.sleep_ms(10)
finally:
    wireless.deinit()
```

`send_ccd_image()` 当前只保留接口入口；项目没有提供 CCD 图像缓冲区，因此调用时会抛出 `NotImplementedError`。

原始 `receive_bytearray()` 和 `data_analysis()` 消费同一接收流，不应在同一程序中无规则混用，否则可能提前消费另一接口需要的数据。

---

## 6. 定时器、引脚和外设资源总表

### 6.1 smartcar 默认定时器

| 对象 | 默认资源 |
|---|---|
| ENCODER0 | TIM2 |
| ENCODER1 | TIM3 |
| ENCODER2 | TIM8 |
| ENCODER3 | TIM1 |
| ticker(0) | TIM12 |
| ticker(1) | TIM13 |
| ticker(2) | TIM14 |
| ticker(3) | TIM6 |
| MOTOR0 | TIM4 |
| MOTOR1 | TIM15 |
| MOTOR2 | TIM16 |
| MOTOR3 | TIM17 |

默认集合之间不重叠：

```text
ENCODER = {TIM1, TIM2, TIM3, TIM8}
TICKER  = {TIM6, TIM12, TIM13, TIM14}
MOTOR   = {TIM4, TIM15, TIM16, TIM17}
```

但是，显式传入 `timer=` 后可能破坏默认集合的互斥关系。固件会对 smartcar 对象登记的定时器进行冲突检查；普通 `machine.Timer` 或其他原生外设并不是完全相同的全局资源锁管理器，因此用户仍要自行避免重复初始化。

### 6.2 板级保留引脚

以下引脚不建议作为普通 GPIO 使用：

```text
PA11/PA12 = USB FS
PA13/PA14 = SWD 调试
PB2/B3/B4/B6/D6/D7/D11/D12/D13/E2 = 板载 Flash/QSPI
PC8/PC9/PC10/PC11/PC12/PD2/PD4 = microSD
PE3 = 板载 LED
PC13 = 板载 K1
```

使用前请再次执行：

```python
import machine
print(machine.pinmap("RESERVED"))
```

### 6.3 复用冲突示例

| 资源组合 | 冲突原因 |
|---|---|
| UART6 + `encoder("C6", "C7")` | PC6/PC7 同时是 USART6 和 TIM8 CH1/CH2 |
| IMU + UART5 | PB12/PB13 被 SPI2/IMU 使用 |
| MOTOR0 + 普通 PWM D14 | 共享 TIM4/PWM 通道资源 |
| MOTOR1 + SPI4 相关配置 | PE5/PE6 存在复用冲突 |
| MOTOR2/MOTOR3 + I2C1/CAN1 | PB8/PB9 是共享复用引脚 |
| SPI1/SPI3 + 板载存储 | 板上 Flash/存储资源占用引脚 |
| KEY_HANDLER + ADC C0..C3 | KEY_HANDLER 使用 PC0..PC3 |

---

## 7. 综合示例

### 7.1 电机、编码器和 ticker

```python
from smartcar import MOTOR_CONTROLLER, encoder, ticker
import time

motor = MOTOR_CONTROLLER(0, 20000, duty=0)
enc = encoder("A0", "A1")
pit = ticker(1)
pit.capture_list(enc)
pit.start(10)

try:
    motor.duty(2000)
    for _ in range(100):
        print("count =", enc.get())
        time.sleep_ms(20)
finally:
    motor.duty(0)
    pit.stop()
    enc.deinit()
    motor.deinit()
```

### 7.2 按键控制 LED

```python
from machine import Pin
from smartcar import KEY_HANDLER, ticker

led = Pin("E3", Pin.OUT, value=0)
keys = KEY_HANDLER(10)
pit = ticker(0)
pit.capture_list(keys)
pit.start(10)

try:
    while True:
        state = keys.get()
        if state[0] == 1:
            led.toggle()
            keys.clear(1)
finally:
    pit.stop()
    keys.deinit()
```

### 7.3 IMU + 无线输出

```python
from smartcar import IMU660RX, WIRELESS_UART, ticker
import time

imu = IMU660RX()
wireless = WIRELESS_UART(460800, uart=3)
pit = ticker(2)
pit.capture_list(imu)
pit.start(10)

try:
    for _ in range(100):
        data = imu.get()
        wireless.send_oscilloscope(data[0], data[1], data[2])
        time.sleep_ms(20)
finally:
    pit.stop()
    imu.deinit()
    wireless.deinit()
```

---

## 8. 错误排查

### 8.1 `pin map tuple too large`

这通常是旧版本 `machine.pinmap()` 临时数组容量不足，或者一次性打印全部分组造成的问题。建议：

```python
print(machine.pinmap("UART"))
print(machine.pinmap("ENCODER"))
```

不要把多个大对象拼成一个超长元组再打印。

### 8.2 `ticker(n) is already running`

排查顺序：

1. 检查代码中是否重复创建同一 ticker 编号。
2. 检查同一个 `timer=` 是否同时被 encoder、motor、ticker 使用。
3. 确认旧程序退出前调用 `stop()`。
4. 通过 Ctrl+D 软复位后重新运行；V11 已包含 smartcar 模块级初始化清理。
5. 如果仍然出现，先硬复位，并检查是否存在未释放的普通 `machine.Timer`。

### 8.3 `Timer(x) is already used by smartcar`

表示 smartcar 的资源登记表已经有对象占用该定时器。先调用对应对象的 `deinit()`，或改用未占用的定时器。

### 8.4 `UART6 already uses C6/C7` / `C6/C7 already used by smartcar encoder`

这是预期的保护行为，不是 UART 或编码器驱动本身损坏。释放当前对象后再切换：

```python
uart6.deinit()
# 或
enc.deinit()
```

### 8.5 IMU 读取失败

检查：

- IMU 电源电压和地线。
- PB13/PB14/PB15 的 SPI2 连接方向。
- CS 是否连接到 PB12 或 PE4。
- 未使用的 IMU CS 是否保持高电平。
- 是否同时初始化了 UART5 或原生 SPI2。
- 芯片型号是否确实为当前实现支持的 IMU660RB/IMU963RA。

### 8.6 Thonny 无法连接

先区分三种情况：

- Bootloader/DFU 可见，但正常运行不可见：检查固件 USB、USB 线、PA11/PA12、`main.py` 是否死循环或异常关闭 USB。
- 固件运行且 LED 闪烁，但无串口：可能是程序占满 CPU、禁用了 USB 相关资源或未进入 REPL。
- 软复位后异常：先进入安全模式，停止 ticker、motor、UART、SPI，再修改 `main.py`。

---

## 9. 编译、烧录和验证说明

本文档生成没有重新编译固件。若要编译 V11 源码，应在 WSL 中进入源码的 STM32 端口目录，执行与板卡匹配的命令，例如：

```bash
cd ~/src/micropython/ports/stm32
make BOARD=WEACTSTUDIO_MINI_STM32H743 -j2
```

构建产物一般位于：

```text
build-WEACTSTUDIO_MINI_STM32H743/firmware.bin
build-WEACTSTUDIO_MINI_STM32H743/firmware.hex
build-WEACTSTUDIO_MINI_STM32H743/firmware.dfu
build-WEACTSTUDIO_MINI_STM32H743/firmware.elf
```

文件用途：

- `.bin`：裸二进制镜像，烧录工具需要用户指定起始地址，STM32 常用 `0x08000000`。
- `.hex`：带地址信息的 Intel HEX 文件。
- `.dfu`：包含 DFU 封装和目标地址，适用于对应的 STM32 DFU 下载工具。
- `.elf`：带符号和段信息的调试/分析文件，通常不直接用于普通 DFU 烧录。

编译成功、烧录成功和硬件功能验证是三个不同结论。建议分别记录：

```text
静态检查：源码、配置、示例语法和资源关系
编译验证：C 编译、链接、固件文件生成
硬件验证：USB、REPL、按键、编码器、PWM、UART、SPI、IMU 实际测试
```

---

## 10. 当前版本限制

1. 本文档描述的是 STM32H743 定制固件，不是 RT1021 固件的逐字翻译。
2. `machine` 原生外设仍受 STM32 复用矩阵和板载存储占用影响。
3. `smartcar` C 驱动只对明确支持的对象和资源进行保护；不能自动识别所有第三方 C 模块或用户直接写寄存器的行为。
4. UART6 与 PC6/PC7 编码器是硬件复用二选一，不能同时使用。
5. IMU 当前返回原始数据，没有姿态融合、单位换算和自动标定。
6. MOTOR_CONTROLLER 当前是 PWM + DIR 模式，不是完整的双 PWM 电机驱动协议。
7. KEY_HANDLER 的四个默认按键是 PC0..PC3，板载 K1 PC13 需要使用 `machine.Pin` 单独读取。
8. WIRELESS_UART 仅实现 UART 和协议数据层，不负责无线模块射频配置。
9. `send_ccd_image()` 没有项目级图像采集缓冲区，当前不可用于真正发送 CCD 图像。
10. 所有高频应用都应先使用较大的周期进行测试，再根据实测中断耗时逐步提高频率。

---

## 11. 参考源码和相关文件

当前接口实现可在 V11 源码快照中查看：

```text
ports/stm32/modmachine.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/machine_board.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/mpconfigboard.h
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/modsmartcar.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_extra.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_imu.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_wireless.c
```

建议同时查看：

```text
PIN_ASSIGNMENT.txt
API_COMPATIBILITY.txt
VALIDATION.txt
```

---

## 12. 版本记录

### V11.0

- 固定板卡为 WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6。
- 增加 `machine.pinmap()` 板级资源查询。
- 提供 smartcar 的 ticker、ADC_Group、encoder、MOTOR_CONTROLLER、KEY_HANDLER、IMU660RX、IMU963RX 和 WIRELESS_UART 接口。
- 编码器默认使用 PA0/PA1、PA6/PA7、PC6/PC7、PE9/PE11。
- 增加 UART6 与 PC6/PC7 TIM8 编码器的双向冲突保护。
- 增加软复位时 smartcar 资源清理和电机 PWM 安全关断。
- 本版本交付资料以静态检查为主，未在本文件生成过程中重新编译或烧录。

---

**结束**
