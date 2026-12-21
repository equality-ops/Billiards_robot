from pathlib import Path
import shutil, re, hashlib, json
R=Path(r'D:\Users\billiards_robot')
D=R/'firmware_instruction'; P=D/'STM32H743_MicroPython_固件接口说明.md'
old=P.read_text(encoding='utf-8-sig')
backup=D/'archive/pre-V17.0-20261017'
backup.mkdir(parents=True,exist_ok=True)
for ext in ('md','pdf'):
    p=P.with_suffix('.'+ext); q=backup/p.name
    if q.exists():
        raise RuntimeError('Backup exists; inspect before rerunning: '+str(q))
    shutil.copy2(p,q)
s=old
s=s.replace('# STM32H743 MicroPython 固件接口说明（草案）','# STM32H743 MicroPython 固件接口说明 V17.0',1)
s=s.replace('**接口基线**：`firmware-V11.0` 源码快照','**接口基线**：`firmware-V17.0` 源码快照（25 文件覆盖快照）',1)
s=s.replace('**文档日期**：2026-09-22','**文档日期**：2026-10-17（北京时间）',1)
s=s.replace('**文档状态**：草案。本文档根据 RT1021 MicroPython 固件接口说明书的组织方式编写，但接口、引脚、定时器和资源限制以本 STM32H743 定制固件源码为准。','**文档状态**：V17.0 接口修订版。保留原说明书结构，补齐 V12 至 V17 的 TOF、ticker 和验收说明。以本板源码为准，不代表硬件验收完成。',1)
a=s.index('本文档分为三类信息：'); b=s.index('\n---',a)
s=s[:a]+'''本文档区分三类结论：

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
''' + s[b:]
# Actual boot.py behavior, rather than an example which merely prints and still starts main.py.
a=s.index('```python\nfrom machine import Pin',s.index('### 2.2')); b=s.index('\n```',a+10)+4
s=s[:a]+'''```python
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
```'''+s[b:]
s=s.replace('- ticker 的 Python 根对象、定时器所有权和捕获列表会重新初始化。','- VM 清理前先停止 ticker，并使旧回调会话失效；随后重新初始化根对象、定时器所有权和捕获列表。',1)
s=s.replace('- IMU 和无线串口的模块级状态会重新初始化。','- IMU 和无线串口的模块级状态会重新初始化。\n- TOF 在旧对象仍有效时尽力停止测距、清中断并关闭已使用的 TCA 通道，然后释放占用记录；直连模式不访问 TCA。\n- 总线故障时清理可能失败；软复位不能替代外部模块断电，也不能保证恢复电气锁死。',1)
s=s.replace('from smartcar import IMU660RX, IMU963RX, WIRELESS_UART\n```','from smartcar import IMU660RX, IMU963RX, WIRELESS_UART\nfrom smartcar import DL1X, TOF_VL53L4CD, TCA9548A\n```',1)
s=s.replace('`ticker`、`ADC_Group` 和 `encoder` 主要从 `smartcar` 导入。','`ticker`、`ADC_Group` 和 `encoder` 从 `smartcar` 导入。`seekfree` 还导出 `DL1X`、`TCA9548A`，但不导出 `TOF_VL53L4CD` 别名；推荐统一使用 `smartcar`。',1)
s=s.replace('- 中断回调中只设置标志位。','- 显式 `hard=True` 的硬中断回调应保持极短，通常只设置标志位，不得分配堆内存。\n- V17 的 `ticker.callback()` 默认是 VM 延后软回调，可以分配对象，但必须有界执行；不能视作硬实时 PID 调度。',1)
s=s.replace('- SPI 采集有有界轮询时间，仍可能占用中断时间。','- SPI/I2C 采集有有界轮询时间，仍占用硬中断时间；Python 回调改软并不会把 C 采集移出中断。',1)
a=s.index('### 5.4 `ticker`'); b=s.index('### 5.5 ',a)
s=s[:a]+'''### 5.4 `ticker`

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

'''+s[b:]
# New TOF API sections before resource chapter.
a=s.index('## 6. ')
s=s[:a]+'''### 5.9 `DL1X` 与 `TOF_VL53L4CD`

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

'''+s[a:]
s=s.replace('| KEY_HANDLER + ADC C0..C3 | KEY_HANDLER 使用 PC0..PC3 |','| KEY_HANDLER + ADC C0..C3 | KEY_HANDLER 使用 PC0..PC3 |\n| DL1X + 独立 machine.I2C(2) 并发 | 同用 PB10/PB11，原生对象不受 TOF 内部锁保护 |\n| 直连 DL1X + TCA 模式 DL1X | 逻辑资源互斥，且接线方案不同 |',1)
a=s.index('## 7. ')
s=s[:a]+'''### 6.4 TOF 接线资源

I2C2 固定 PB10=SCL、PB11=SDA，默认频率 400kHz，首次验收建议 100kHz。TCA 默认地址 0x70，VL53L4CD 默认地址 0x29；通道 0..7 分别选择控制字 0x01..0x80。IMU 默认 SPI2，不占用 I2C2。

V17 不增加 XSHUT 引脚，也不改变第 6.1 节的定时器。使用前同时检查模块上拉、电平和共地；软件互斥不能解决接线错误。

---

'''+s[a:]
a=s.index('## 9. ')
s=s[:a]+'''### 8.7 TOF 构造失败或型号阶段 NACK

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

'''+s[a:]
a=s.index('## 9. '); b=s.index('## 10. ',a)
s=s[:a]+'''## 9. 构建记录、烧录信息与验收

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

'''+s[b:]
s=s.replace('10. 所有高频应用都应先使用较大的周期进行测试，再根据实测中断耗时逐步提高频率。','''10. 所有高频应用都应先使用较大的周期进行测试，再根据实测中断耗时逐步提高频率。
11. TOF 只支持 I2C2；直连只支持单颗同址器件，不支持自动 XSHUT、自动改地址或 GPIO 总线解锁。
12. TOF 内部总线锁不覆盖独立 machine.I2C(2)，不支持两者并发访问。
13. TOF 的 valid 表示缓存存在，不能代替 range_status==0 或实际距离检查；未提供完整 ST ULD、滤波、串扰/偏移标定。
14. ticker 软回调有延迟和有界积压；C 采集仍是硬中断中的有界阻塞，不保证无丢通知或硬实时控制。
15. V17 传输修正尚未实机验收，不应在未验证测距的情况下直接用于自主运动闭环。''',1)
a=s.index('## 11. ')
s=s[:a]+'''## 11. 参考源码和交付文件

### 11.1 源码位置

完整工作仓库：

```text
\\\\wsl.localhost\\Ubuntu\\home\\ku\\src\\micropython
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
'''
# Clarify sharing in native I2C section without disturbing original examples.
pos=s.index('#### 构造和使用',s.index('### 4.6'))
s=s[:pos]+'''**V17 注意**：PB10/PB11 同时是 DL1X 的固定总线。原生 I2C2 示例只能独立运行，不得与 DL1X 或 TOF ticker 并发。I2C1 的 PB8/PB9 与 MOTOR2/MOTOR3 等功能也有复用冲突。

'''+s[pos:]
P.write_text(s,encoding='utf-8')
print('Updated:',P)
print('Backup:',backup)
print('Lines:',len(s.splitlines()))
