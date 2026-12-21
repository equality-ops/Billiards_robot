# STM32H743 MicroPython 固件接口说明 V17.0

> **适用固件**：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6
>
> **接口基线**：`firmware-V17.0` 源码快照（25 文件覆盖快照）
>
> **文档日期**：2026-10-17（北京时间）
>
> **文档状态**：V17.0 接口修订版。保留原说明书结构，补齐 V12 至 V17 的 TOF、ticker 和验收说明。以本板源码为准，不代表硬件验收完成。

---

## 1. 重要说明

本固件不是 RT1021 固件的直接复制版本，而是基于 MicroPython STM32 端口，为 STM32H743VIT6 和 WEACTSTUDIO_MINI 板卡适配的版本。RT1021 说明书中的示例可以作为 API 设计参考，但不能直接把其中的引脚编号、定时器编号或外设复用关系套用到 STM32H743。

本文档区分三类结论：

- **源码实现**：以 V17.0 的板级配置及 C 扩展为准；该交付的 25 个源文件与 WSL 活动源码在本次文档更新时逐文件核对一致。
- **已有验证记录**：V17 的静态检查、主机 C 模拟和 ARM 编译通过，构建完成于 2026-10-17 15:10:22 +08:00。详见第 9 章。
- **硬件验证**：V17 交付记录明确未烧录、未实物测距，也未完成真实软复位、IRQ 压力和电气时序验收。编译通过不能证明实机问题已解决。

V17 针对旧固件中“标准 machine.I2C 能读取 0xEBAA，而 DL1X 在型号读取阶段 NACK”的差异调整 I2C 传输层；这不是已经由实物验证的根因定论。V17 仅改变 smartcar_tof.c 的固件实现，不重新分配引脚或定时器。

**本次只更新说明书和 PDF，不执行 make、C 编译、烧录或硬件测试。** 原说明书保存在本目录 archive/pre-V17.0-20261017 中。使用前应检查电源、电平、共地及外设冲突。

### 1.1 阅读导航

| 需求 | 章节 |
|---|---|
| 常用原生外设与引脚 | 第 3、4、6 章 |
| ticker 默认软回调、统计与清理 | 5.4 |
| 单颗 TOF 直连与多路 TCA 测距 | 5.9、5.10 |
| V17 诊断字段与 NACK 排查 | 5.9、8.7 至 8.9 |
| 上板验收顺序与构建记录 | 第 9 章 |
| V11 至 V17 迁移摘要 | 第 12 章 |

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
# 保存为板上 /flash/boot.py
import time
import pyb
from machine import Pin

k1 = Pin("C13", Pin.IN, pull=Pin.PULL_DOWN)
time.sleep_ms(50)
if k1.value():
    pyb.main("")             # 跳过 main.py，进入 REPL
else:
    pyb.main("/flash/main.py")
```

不同硬件的按键有效电平可能不同；本板 K1 在板级配置中为 PC13，按下时读到高电平。

### 2.3 软复位

软复位是重新初始化 MicroPython 虚拟机和 Python 堆，但通常不等同于重新上电，也不一定会让 MCU 完成与硬复位完全相同的外围复位。Thonny 中的 `Ctrl+D` 通常会触发软复位。

本固件对 smartcar 对象提供了软复位清理：

- VM 清理前先停止 ticker，并使旧回调会话失效；随后重新初始化根对象、定时器所有权和捕获列表。
- 电机 PWM 在 VM 清理前被拉低，避免旧对象继续驱动电机。
- 编码器、ticker、motor 的资源登记会恢复为空闲状态。
- IMU 和无线串口的模块级状态会重新初始化。
- TOF 在旧对象仍有效时尽力停止测距、清中断并关闭已使用的 TCA 通道，然后释放占用记录；直连模式不访问 TCA。
- 总线故障时清理可能失败；软复位不能替代外部模块断电，也不能保证恢复电气锁死。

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

```text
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

**V17 注意**：PB10/PB11 同时是 DL1X 的固定总线。原生 I2C2 示例只能独立运行，不得与 DL1X 或 TOF ticker 并发。I2C1 的 PB8/PB9 与 MOTOR2/MOTOR3 等功能也有复用冲突。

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
from smartcar import DL1X, TOF_VL53L4CD, TCA9548A
```

参考 PDF 中的部分传感器类来自 `seekfree`。本固件将新扩展类同时导出到 `seekfree`，因此下面的导入也可用：

```python
from seekfree import MOTOR_CONTROLLER, KEY_HANDLER
from seekfree import IMU660RX, IMU963RX, WIRELESS_UART
```

`ticker`、`ADC_Group` 和 `encoder` 从 `smartcar` 导入。`seekfree` 还导出 `DL1X`、`TCA9548A`，但不导出 `TOF_VL53L4CD` 别名；推荐统一使用 `smartcar`。

### 5.1 设计原则

smartcar 的快速采集路径使用 C 实现，减少 Python 查找和对象分配开销，但这不意味着所有操作都可以在硬中断中执行：

- 中断/快速采集函数不应 `print()`。
- 显式 `hard=True` 的硬中断回调应保持极短，通常只设置标志位，不得分配堆内存。
- V17 的 `ticker.callback()` 默认是 VM 延后软回调，可以分配对象，但必须有界执行；不能视作硬实时 PID 调度。
- `get()`、`status()` 和 `read()` 会创建 Python 对象，应在主循环中调用。
- SPI/I2C 采集有有界轮询时间，仍占用硬中断时间；Python 回调改软并不会把 C 采集移出中断。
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

`ticker` 是周期 C 采集和 Python 回调对象。逻辑编号与默认定时器如下；V17 未改变这项分配。

| 对象 | 定时器 |
|---|---|
| `ticker(0)` | TIM12 |
| `ticker(1)` | TIM13 |
| `ticker(2)` | TIM14 |
| `ticker(3)` | TIM6 |

TIM7 保持空闲。可显式传 `timer=`，但必须检查与其他资源的冲突。

```python
from smartcar import ticker
pit = ticker(0, timer=12)
```

#### 方法与采集对象

```python
pit.callback(func, hard=False, max_pending=64)
pit.callback(None)  # 取消 Python 回调，不等于停止 C 采集
pit.capture_list(obj1, obj2)  # 传入 1 至 8 个对象，不是一个列表
pit.start(period_ms)
pit.stop()
pit.ticks()
pit.timer()
pit.stats()
```

`capture_list()` 支持 ADC_Group、encoder、KEY_HANDLER、IMU660RX、IMU963RX、DL1X（含 TOF_VL53L4CD 别名）。不支持 MOTOR_CONTROLLER、WIRELESS_UART 或 TCA9548A。

#### 默认软回调与显式硬回调

- 从 V14 起，`callback(func)` 等价于 `callback(func, hard=False, max_pending=64)`。回调仍接收 ticker 对象。
- 底层定时器和 C 采集始终在硬中断执行；先采集，再产生 Python 回调通知。不设置 Python 回调也能完成 C 采集。
- 软回调由 VM 延后执行，允许创建列表、字符串等 Python 对象，但存在延迟和抖动。多个 Python 回调不会并行运行。
- `hard=True` 才使用旧的硬中断上下文；不得在其中分配对象、执行阻塞读取或打印。`max_pending` 对硬模式的通知积压不生效。
- `max_pending` 范围 1..65535，默认 64，是通知数上限，**不是样本队列容量**。积压满时丢弃新通知；`get()` 只返回最近缓存，不能重放每次历史样本。
- 每个会话最多一个已排队或正在执行的调度任务，每次调度只处理一次通知；全局队列满时在后续 IRQ 重试。

#### stats 字段

| 字段 | 含义 |
|---|---|
| `ticks` | 本次 start 后的硬中断次数，32 位可回绕 |
| `pending` | 当前会话尚未开始的通知，不含正在执行的回调 |
| `executed` | 已开始执行的软回调次数，包括最后抛异常的一次 |
| `dropped` | 达到 max_pending 后丢弃的新通知 |
| `cancelled` | 停止、切换或异常等取消的待处理通知 |
| `schedule_full` | 全局调度队列满的尝试次数，不等于丢失通知数 |
| `errors` | 默认软回调未捕获异常次数 |
| `max_pending` | 当前通知积压上限 |
| `hard / queued / running / callback_enabled` | 模式及状态标志，取 0 或 1 |

除 ticks 外的统计计数到 UINT32_MAX 后饱和。`stats()` 创建字典，只在前台或软回调读取，不能在硬回调中使用。queued 也可能表示尚未消费的旧任务；配置切换或异常后不能机械地用计数相减判断丢帧。

#### 示例：编码器采集与默认软回调

```python
from smartcar import ticker, encoder
import time

enc = encoder("A0", "A1")
pit = None
latest = None

def on_tick(t):
    global latest
    latest = (t.ticks(), enc.get())  # 默认软回调允许创建元组

try:
    pit = ticker(1)
    pit.capture_list(enc)
    pit.callback(on_tick)
    pit.start(10)
    while True:
        print(latest, pit.stats())
        time.sleep_ms(200)
finally:
    if pit is not None:
        pit.stop()
    enc.deinit()
```

#### 生命周期、异常和软复位

`start()`、替换 callback 会创建新会话并清零回调统计；ticks 只在 start 时清零。stop、callback(None)、替换回调或重启会取消旧 pending，旧任务不能再执行用户回调；已经执行中的回调不会被强制中止。

默认软回调抛出未捕获异常时，只禁用出错会话的 Python 回调，**C 采集仍继续**。停止采集必须调用 `pit.stop()`；不能依赖异常自动停止传感器或电机。

软复位起点先停止 ticker 并使旧任务失效，再进入电机、TOF 等清理链。应用层仍应按“先停 ticker，再释放被采集对象”的顺序使用 try/finally。`ticker(n) is already running` 通常意味着同编号旧对象尚未停止，不能靠反复构造绕过。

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

### 5.9 `DL1X` 与 `TOF_VL53L4CD`

这两个名称在 smartcar 中指向同一个类型，用于 VL53L4CD 测距，距离单位为 mm。支持 I2C2 单颗直连或经 TCA9548A 通道访问；不会自动识别并切换接线模式。

#### 构造与参数

```python
from smartcar import DL1X, TOF_VL53L4CD

# 调用形式，按实际接线选择 direct 和 channel
# DL1X(channel=0, *, capture_div=1, i2c=2,
#      mux_addr=0x70, address=0x29, timing_budget=20,
#      inter_measurement=0, start=True, direct=False,
#      freq=400000)
```

| 参数 | 默认值 | 范围及含义 |
|---|---|---|
| `channel` | 0 | TCA 下游 0..7；直连必须省略或传 0 |
| `direct` | False | True 为单颗直连；False 为 TCA 模式 |
| `capture_div` | 1 | 1..65535，capture/C ticker 捕获分频 |
| `i2c` | 2 | 只支持 I2C2，PB10/PB11 |
| `mux_addr` | 0x70 | 0x70..0x77；直连也校验范围，但不会访问该地址 |
| `address` | 0x29 | 7 位地址 0x08..0x77；此参数不负责给传感器改地址 |
| `timing_budget` | 20 | 10..200 ms |
| `inter_measurement` | 0 | 0 为连续测量；否则为 timing_budget..65535 ms |
| `start` | True | 初始化后开始测距；False 仍执行 VHV 校准，随后保持停止 |
| `freq` | 400000 | 只允许 100000 或 400000；首次验收建议显式 100000 |

**`DL1X()` 仍然是 TCA CH0，不是直连。** 单颗直连必须写 `direct=True`。所有活动 DL1X 使用相同的共享总线频率。构造含硬件初始化与校准，可能让前台/REPL 等待约 2 秒或更久，不应在回调内反复构造。

#### 接线和互斥规则

| 模式 | 连接 |
|---|---|
| 单颗直连 | PB10 接模块 SCL；PB11 接 SDA；共地；仅一颗默认地址 0x29 的 VL53L4CD |
| TCA 多路 | PB10/PB11 接 TCA 上游 SCL/SDA，各传感器接不同 SCn/SDn 通道 |

模块供电按实物规格，SCL/SDA 必须兼容 3.3V。固件不驱动 XSHUT、不自动改地址；多颗同址器件不能直接并在同一总线上。直连验收前断电移除 TCA，并确保 XSHUT 按模块要求保持使能。

重复直连、直连与 TCA 模式 DL1X 混用、重复占用同一逻辑通道，会在构造阶段被拒绝。当前占用表按 0..7 通道管理，不应理解为支持多颗 MUX 各自独立的八通道命名空间。直连存续期间，TCA9548A 的构造、select、disable 抛 OSError(EBUSY)。

DL1X 的内部锁只覆盖该驱动，不保护独立的 `machine.I2C(2)`。不要与扫描脚本、其他 I2C2 任务或另一个驱动并发使用总线。

#### 方法

| 方法 | 行为 |
|---|---|
| `capture()` | 按 capture_div 分频，数据就绪时更新缓存；返回 None，不等待每次都产生新数据 |
| `get()` | 返回最近缓存距离；尚无缓存时返回 None；不发起总线读取 |
| `read()` | 前台等待并返回新样本，绕过 capture_div；故障/超时抛 OSError；不保证 range_status 为 0 |
| `ready()` | 访问总线查询新数据是否就绪 |
| `start()` / `stop()` | 启动/停止测距；stop 不等于释放对象 |
| `status()` | 返回六项元组，定义见下表 |
| `deinit()` | 停止、清理并释放占用；总线清理失败仍可能抛 OSError |
| `info()` / `help()` | 打印状态、版本标识及用法 |
| `DL1X.diagnostics()` | 不访问硬件即可查询最近失败，可在构造失败后调用 |

read 的等待循环预算为 max(200, timing_budget + inter_measurement + 100) 次，每次未获得样本后延时约 1ms；总线操作另有耗时，不是严格的整次调用墙钟上限。

`deinit()` 若因锁竞争返回 EBUSY，尚未完成释放，应先停止并发采集再重试；若已进入总线清理阶段，则即使停止/关闭 MUX 失败也会释放该对象并报告错误。不要把释放成功视作外部硬件已经恢复。

#### status 与测距质量

```text
(samples, errors, range_status, last_errno, valid, ranging)
```

| 项目 | 含义 |
|---|---|
| `samples` | 成功发布到缓存的样本次数 |
| `errors` | 驱动记录的采集错误次数 |
| `range_status` | 传感器测距状态；接受测距前另外检查等于 0 |
| `last_errno` | 对象最近记录的错误码 |
| `valid` | 曾成功缓存过样本，不等于本次测距质量有效 |
| `ranging` | 驱动记录的测距运行状态 |

get/read 返回数值、samples 增长或 valid=True，只证明存在传输成功的样本；不能代替 range_status 和实际目标距离检查。

#### 示例：单颗直连测距

```python
from smartcar import DL1X
import time

print(DL1X.diagnostics())
assert DL1X.diagnostics().get("transport") == "reload-v17"
tof = None
try:
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    for _ in range(100):
        distance = tof.read()
        state = tof.status()
        print("mm=", distance, "range_status=", state[2])
        time.sleep_ms(100)
except OSError:
    print("failure before cleanup:", DL1X.diagnostics())
    raise
finally:
    if tof is not None:
        tof.deinit()
```

先打印失败诊断再清理：后续独立清理失败可能更新最近失败记录。finally 内的 deinit 也可能抛异常；需要分别记录两类错误时，使用交付示例 27 的完整写法。

#### V17 diagnostics 字段

| 字段 | 说明 |
|---|---|
| `transport` | V17 为 reload-v17，用于确认该传输实现已装入固件 |
| `stage` | 业务阶段，例如 model-id、configuration、start、deinit-stop |
| `phase` | 传输阶段，见下一段 |
| `reg` | 目标寄存器；65535 表示 MUX 或无寄存器 |
| `address` | 最近失败所记录的 7 位设备地址 |
| `direct` / `channel` | 失败模式与通道；直连诊断 channel=-1 |
| `errno` | 最近保存的错误码；尚无会话失败时为 0 |
| `isr` / `cr2` | 恢复前保存的 I2C 寄存器快照 |
| `byte_index` | 当前写段或读段的零基字节位置；地址/非数据阶段为 -1 |
| `model_id` | 型号读取阶段读到的值；其他阶段可能为 0 |
| `cleanup_errno` | 该次会话清理出错时的错误码；0 不保证外设电气状态正常 |
| `freq` | 查询时驱动的当前共享配置频率，并非独立保存的历史失败频率 |

phase 的取值包括 validate、bus-idle、write-address、write-ready、write-byte、read-address、read-byte、read-reload、stop、done。

诊断保存的是**最近一次已记录失败**，不是实时健康状态。成功操作不会清除历史失败；软复位后重新初始化。参数错误、锁竞争以及独立 TCA 操作并非都会写入这份诊断。

若 stage=model-id、phase=done 且 model_id 不是 0xEBAA，应按型号不匹配分析，而不是直接断言 I2C NACK。发生传输错误时保留完整字典，不要只截取 errno。

#### 与 ticker 配合

可用 `pit.capture_list(tof)` 由 C 硬中断采集，前台读取缓存。无需设置 Python callback。先独立完成前台测距，再执行 examples/25_tof_direct_ticker.py。

逐字节 I2C 轮询仍会占用 IRQ 时间，可能产生时钟拉伸。可加大 ticker 周期或 capture_div，但多个对象的分频相位可能重合；不建议八颗传感器全部按 10ms 同步捕获。必须实测最坏耗时，不能把默认软回调当作总线异步化。

### 5.10 `TCA9548A`

用于独立诊断或选择一个 TCA 下游通道。普通 DL1X TCA 模式会自动选择并关闭通道，无需额外创建 TCA 对象。

```python
from smartcar import TCA9548A

# 仅在没有直连 DL1X、没有并发采集的独立诊断中运行
mux = TCA9548A(address=0x70, i2c=2, freq=100000)
try:
    mux.select(0)
    print(mux.mask())  # 该对象记录的控制字
finally:
    mux.disable()
```

| 接口 | 含义 |
|---|---|
| `TCA9548A(*, address=0x70, i2c=2, freq=400000)` | 地址 0x70..0x77，仅 I2C2；频率 100000/400000；构造时关闭全部通道 |
| `select(channel)` | 选择 0..7 中一个通道，不是任意位掩码多通道同时使能 |
| `disable()` | 关闭全部通道 |
| `mask()` | 返回该对象保存的控制字，不读取硬件，不能表示其他对象操作后的实时总线状态 |
| `info()` / `help()` | 信息与帮助 |

该类型没有 deinit 方法，独立诊断结束调用 disable。不要在活动 DL1X 采集中手动切换通道；即使有内部事务锁，也不应让其他代码改变会话预期的总线路由。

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
| DL1X + 独立 machine.I2C(2) 并发 | 同用 PB10/PB11，原生对象不受 TOF 内部锁保护 |
| 直连 DL1X + TCA 模式 DL1X | 逻辑资源互斥，且接线方案不同 |

---

### 6.4 TOF 接线资源

I2C2 固定 PB10=SCL、PB11=SDA，默认频率 400kHz，首次验收建议 100kHz。TCA 默认地址 0x70，VL53L4CD 默认地址 0x29；通道 0..7 分别选择控制字 0x01..0x80。IMU 默认 SPI2，不占用 I2C2。

V17 不增加 XSHUT 引脚，也不改变第 6.1 节的定时器。使用前同时检查模块上拉、电平和共地；软件互斥不能解决接线错误。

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

### 8.7 TOF 构造失败或型号阶段 NACK

1. 单颗直连必须显式 direct=True；默认 DL1X() 会访问 TCA CH0。
2. 独立运行 examples/21_tof_direct_scan.py，检查 0x29 和 16 位寄存器 0x010F 的两字节型号 0xEBAA；此检查不是测距验收。
3. 结束标准 I2C 测试后软复位，且按第 9.3 节先做完整断电启动，避免旧 main.py、ticker 或 I2C 对象并发。
4. 检查 DL1X.diagnostics() 的 transport 是否为 reload-v17，再运行示例 27。
5. 失败时在清理之前记录完整诊断及接线、供电、测试频率；区分 stage 与 phase。

标准 I2C 能读型号只说明该条路径在当时通信成功，不能证明 DL1X 初始化和连续测距已通过。V17 的 RELOAD、START/AUTOEND 和 STOP/PE 调整是针对性修正，不是实物根因已被证明。

### 8.8 TOF 占用、超时与无效距离

- 资源占用：先停止 ticker、释放旧 DL1X；不要直连和 TCA 混用，也不要重复注册同一通道。
- 频率错误：仅支持 100000/400000，活动会话需要相同频率；V16 修复的历史 direct/freq 错位不应通过随意改参数绕开。
- read 超时：检查是否 start=False 或已 stop、数据是否就绪、总线是否被其他代码占用，并结合 diagnostics 判断。
- get 为 None：尚无缓存样本；读取数值但 range_status 非 0：不能当作有效距离送入控制闭环。
- BUSY 或线路锁死：有界等待只能避免无限卡住；固件不提供 GPIO 解锁 SDA/SCL 或自动 XSHUT 复位。

### 8.9 ticker 回调延迟、丢通知或停止响应

检查 stats 的 pending、dropped、schedule_full、errors；缩短回调工作量并增加周期。max_pending 不是历史数据缓冲。软回调异常只关闭该回调，C 采集仍会运行；停止采集需 pit.stop。不要为了消除延迟直接把含 print、元组创建或阻塞 I/O 的代码切到 hard=True。

---

## 9. 构建记录、烧录信息与验收

### 9.1 V17 已有交付记录

| 项目 | 记录 |
|---|---|
| 板卡 / MCU | WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6 |
| MicroPython HEAD | 52b5fbcb4b7961356c83ba0c533ee42acdfa0169 |
| WSL 源码 | /home/ku/src/micropython |
| 独立构建目录 | ports/stm32/build-WEACTSTUDIO_MINI_STM32H743-V17.0 |
| 完成时间 | 2026-10-17 15:10:22 +08:00 |
| BIN 大小 | 434396 字节 |
| BIN 加载地址 | 0x08000000 |
| 产物 | firmware.bin / .hex / .dfu / .elf / .map |

BIN SHA-256（连续 64 位字符）：

```text
308414dc5cd77343999ceb4865ad38c17a901d0998df220145abd11883d6e1df
```

已有日志记录静态检查通过、7 个协议参考测试及 3 个 TOF 参考测试通过；主机实际 C 模拟覆盖 ticker、构造参数、直连/TCA 生命周期、108 项各模式初始化故障回滚，以及 72 组传输与 63 组故障/超时场景。主机模拟不是实际 I2C 电气测试。

ARM 构建和产物检查记录通过，成功构建日志无 warning/error。HEX/DFU/ELF 对应的 BIN 内容及五文件哈希均有验证记录。负向回归中“故意损坏实现后测试失败”是预期结果，不应误读为正式固件构建失败。

本次文档更新仅复核源码快照和文件哈希，不重新执行上述 C 测试、ARM 编译或烧录。**V17 上板验证尚未完成。**

### 9.2 手动构建说明

只有明确需要重新编译时，才在 WSL 手动运行交付脚本；下列命令仅供说明，本次未执行：

```bash
bash /mnt/d/Users/billiards_robot/firmware-V17.0/build_firmware.sh
```

脚本默认使用 $HOME/src/micropython，可通过 MICROPYTHON_SRC 指定完整源码仓库。脚本校验上游 HEAD、25 文件快照、参考文件及构建依赖；运行主机 C 测试和负向回归后，在专用 V17 构建目录执行 ARM 构建，并在校验成功后保存五类产物及日志。

**注意：运行该脚本会更新 V17 目录中的日志、构建记录和成功产物，并归档旧 BUILD_COMPLETED 标记；不是只读验证。** 若要修改固件源码，应遵守项目版本规则创建下一版本目录，不应把新功能直接覆盖进 V17。交付 source 只是覆盖快照，不能脱离指定上游和依赖单独编译。

bin 需指定加载地址；hex 带地址；dfu 带 DFU 封装和目标地址；elf 用于符号/段分析；map 用于链接布局检查。本说明书不自动操作烧录器。

### 9.3 建议的实机验收顺序

| 顺序 | 操作 / 示例 | 观察重点 |
|---|---|---|
| 1 | 用户手动烧录本版固件，再将主控和传感器完整断电重启 | 断开 TCA，单颗直连，停止其他 main.py 外设任务 |
| 2 | 独立运行 21_tof_direct_scan.py（可选对照） | 地址 0x29、型号 EBAA；结束后软复位，不并发测试 |
| 3 | 27_tof_v17_acceptance.py | transport=reload-v17；构造成功；100 次读取；检查 range_status 和实际距离 |
| 4 | 26_tof_direct_constructor.py、23_tof_direct_lifecycle.py | 参数组合、占用拒绝、释放与重建 |
| 5 | 24_tof_direct_soft_reset.py | 按示例要求执行真实软复位，不能用普通函数调用替代 |
| 6 | 25_tof_direct_ticker.py | C 采集、缓存、错误计数、停止后的资源释放 |
| 7 | 切回实际 TCA 接线后运行 11 至 17 示例 | 通道隔离、双路诊断、重建及软复位 |
| 8 | 最后接入电机等负载 | 电源干扰、IRQ 最坏耗时、长期测距和必要的逻辑分析仪波形 |

示例位于 D:/Users/billiards_robot/firmware-V17.0/examples。执行前阅读各脚本接线和交互要求，不要一次性顺序导入全部测试文件。测试电机前固定车辆并确保能安全停止。

验收记录应分别填写“静态检查、主机模拟、ARM 构建、烧录、单传感器、软复位、ticker、负载联调”的结果。未测试的项目标注未执行，不用其他阶段的通过代替。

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
11. TOF 只支持 I2C2；直连只支持单颗同址器件，不支持自动 XSHUT、自动改地址或 GPIO 总线解锁。
12. TOF 内部总线锁不覆盖独立 machine.I2C(2)，不支持两者并发访问。
13. TOF 的 valid 表示缓存存在，不能代替 range_status==0 或实际距离检查；未提供完整 ST ULD、滤波、串扰/偏移标定。
14. ticker 软回调有延迟和有界积压；C 采集仍是硬中断中的有界阻塞，不保证无丢通知或硬实时控制。
15. V17 传输修正尚未实机验收，不应在未验证测距的情况下直接用于自主运动闭环。

---

## 11. 参考源码和交付文件

### 11.1 源码位置

完整工作仓库：

```text
\\wsl.localhost\Ubuntu\home\ku\src\micropython
```

交付覆盖快照根目录：

```text
D:/Users/billiards_robot/firmware-V17.0/source
```

下列路径相对于该覆盖快照根目录：

```text
ports/stm32/modmachine.c
ports/stm32/machine_uart.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/machine_board.c
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/mpconfigboard.h
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/mpconfigboard.mk
ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/pins.csv
```

smartcar 扩展位于上述板级目录的 usermods/smartcar/：

| 文件 | 主要内容 |
|---|---|
| modsmartcar.c | ADC_Group、encoder、ticker、模块导出 |
| smartcar_extra.c / .h | 电机、按键、扩展清理与 seekfree 导出 |
| smartcar_imu.c | IMU 采集 |
| smartcar_wireless.c | 串口与协议层 |
| smartcar_tof.c | DL1X、TCA9548A、V17 传输及诊断 |

### 11.2 版本资料

以下均位于 D:/Users/billiards_robot/firmware-V17.0/：

| 文件 | 用途 |
|---|---|
| README.txt、CHANGELOG.txt | 本版目标、使用入口与相对 V16 的变更 |
| API_COMPATIBILITY.txt | 累积接口变化；较新版本说明优先于其中历史说明 |
| PIN_ASSIGNMENT.txt | 引脚及资源分配 |
| VALIDATION.txt | 静态、主机、ARM 及未执行硬件项目的边界 |
| BUILD_INFO.txt、BUILD_COMPLETED.txt | 构建身份与成功完成标记 |
| DEPENDENCIES.txt | 构建依赖提交 |
| SOURCE_SHA256SUMS.txt、FIRMWARE_SHA256SUMS.txt | 源码与五类固件产物哈希 |
| tests/、examples/ | 主机检查脚本和上板示例；部分 tests 会调用 C 编译器 |
| build_firmware.sh | 手动构建与校验脚本，不是只读检查 |

### 11.3 示例索引

| 编号 | 内容 |
|---|---|
| 01 至 10 | 电机、按键、IMU、无线、资源冲突及编码器 |
| 11 至 14 | TCA 单路/多路测距、ticker 与 MUX 诊断 |
| 15 至 17 | 双路诊断、重建压力与 TOF 软复位 |
| 18 至 20 | ticker 默认软回调、生命周期、显式硬回调 |
| 21 至 25 | 直连扫描、测距、生命周期、软复位与 ticker |
| 26 | 直连构造参数验收 |
| 27 | V17 传输标识、直连构造与连续测距验收 |

## 12. 版本记录与迁移重点

| 版本 | 主要变化 |
|---|---|
| V11 | TIM8 PC6/PC7 硬件编码器与 UART6 双向保护；既有 smartcar 外设与软复位清理 |
| V12 | 新增 I2C2、TCA9548A、VL53L4CD 与 ticker TOF 捕获 |
| V13 | 修正初始化/VHV 流程；增加诊断、失败回滚、隔离错误传播与清理 |
| V14 | ticker 默认延后软回调，加入有界 pending、统计、会话失效和先停 ticker 的软复位顺序 |
| V15 | 新增 direct=True 单颗直连，保留默认 TCA 模式与原引脚 |
| V16 | 修复活动 WSL 源码 direct/freq 参数枚举错位，增加构造负向回归；V15 交付快照原本已为正确顺序 |
| V17 | 仅修改 smartcar_tof.c：逐字节 RELOAD、独立 START、延后 AUTOEND、STOP 后关闭 PE；新增传输阶段诊断和实际 C 传输模拟 |

从 V11 文档迁移时最重要的两点：callback(func) 现在默认软回调；TOF 单颗直连必须显式 direct=True，DL1X() 仍表示 TCA CH0。

V17 保留 CPU 周期计时和有限轮询，不在硬 IRQ 里调用依赖 HAL_GetTick 的标准阻塞 I2C 函数。故障恢复保留 NACK 优先、过早 STOP 报错、ARLO 后不主动 STOP 及恢复前寄存器快照；这些行为改善可诊断性，但不保证修复物理线路故障。

本次说明书修订以 2026-10-17 的 V17 源码、交付文档和日志为依据。之前的 V11 基线 Markdown/PDF 已备份；未修改 firmware-V1.0 至 firmware-V17.0、Code 或 WSL 固件源码。

---

**结束**
