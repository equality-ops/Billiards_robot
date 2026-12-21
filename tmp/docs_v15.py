from pathlib import Path
import hashlib, difflib
r=Path('/mnt/d/Users/billiards_robot/firmware-V15.0')
def put(name,text): (r/name).write_text(text,encoding='utf-8')
put('README.txt','''firmware-V15.0 — VL53L4CD 直连 I2C2
日期：2026-10-15；基线：V14.0；板卡：WEACTSTUDIO_MINI_STM32H743 / STM32H743VIT6。

新增用法：
    from smartcar import DL1X
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    print(tof.read())  # mm；同时检查tof.status()[2]，0表示有效测距状态
    tof.deinit()

接线（先断电）：PB10 -> TOF SCL；PB11 -> TOF SDA；GND共地。
模块VCC/VIN按实物规格供电，SCL/SDA使用兼容3.3V的逻辑和合适上拉。
检查模块XSHUT处于有效高电平；本版不驱动或分配XSHUT引脚。
验收时移除TCA，直接接一只VL53L4CD，禁止把多只默认地址0x29的TOF直接并联。

旧用法DL1X(0)/DL1X(1)保持TCA CH0/CH1模式。DL1X()默认仍是TCA CH0，不是直连。
direct=True时channel只能省略或为0；这是内部资源槽，不代表TCA通道。
直连仍只支持I2C2，默认address=0x29，freq默认400000，可用100000。
mux_addr仍按0x70..0x77检查，直连时不使用；不要传None/0，直接省略即可。
单只直连与全部TCA模式DL1X互斥；直连期间TCA9548A构造/select/disable抛EBUSY。
不会自动探测模式或自动修改传感器地址。不支持多只直连、I2C1/3/4或XSHUT寻址。
若TCA还接着且之前打开过同地址下游通道，软件不能隔离这些硬件；请断电移除TCA。

保留C层ticker采集、V14默认软回调、引脚/定时器分配，以及V13传感器清理。
直连的初始化、采集、stop/start、失败回滚、deinit和软复位都不访问TCA地址。
DL1X.diagnostics()返回最近失败（不是当前状态），新增direct布尔字段；直连channel=-1。
同一时刻不要用独立machine.I2C(2)对象访问该总线，尤其不要与ticker采集并发。
硬中断C采集仍是有界但阻塞的I2C事务；100kHz会占用更长中断时间，应在实物测定周期。
V14软回调不是硬实时承诺；直连功能并未改变这个限制。

验收顺序：21扫描 -> 22直连测距 -> 23重复创建/读/停/启/释放 -> 24真实软复位 -> 25 ticker。
异常先保存DL1X.diagnostics()，再复位。不要把压力测试误认为真实软复位测试。
固件文件firmware.bin/hex/dfu/elf/map；BIN加载地址0x08000000。
source是25文件覆盖快照，不是完整MicroPython仓库；依赖版本见DEPENDENCIES.txt。
手动构建命令见BUILD_COMMANDS.txt；实际验证与硬件限制见VALIDATION.txt。
本次不自动烧录，不改欢迎语，不修改旧版目录和用户应用程序。
''')
put('CHANGELOG.txt','''V15.0 相对 V14.0 — 2026-10-15
- 仅修改smartcar_tof.c：新增DL1X(..., direct=False)关键字，channel缺省0。
- direct=True使用I2C2 PB10/PB11直连单只VL53L4CD，不进行任何TCA选择/关闭事务。
- 正常采集、初始化失败回滚、deinit及软复位共用模式感知的会话层。
- 直连与所有TCA模式DL1X互斥，重复直连构造被拒绝；TCA对象总线操作也受保护。
- diagnostics新增direct字段，直连channel=-1；info/help显示直连用法。
- 保留V14 ticker软回调、全部引脚/定时器、传感器算法、总线频率默认值及原TCA用法。
- 新增直连扫描、测距、生命周期、真实软复位和ticker示例；扩展实际C故障注入测试。
- 不支持多只同地址TOF直并、不添加其他I2C控制器、不自动驱动XSHUT或修改传感器地址。
''')
p=r/'PIN_ASSIGNMENT.txt'; p.write_text('''V15.0新增直连，不改变既有引脚/定时器分配。
直连：STM32 PB10 -> TOF SCL；PB11 -> TOF SDA；GND共地；VCC/VIN按模块规格。
SCL/SDA需兼容3.3V电平及上拉；XSHUT需按模块要求保持使能，本固件不控制XSHUT。
仅一只VL53L4CD直连I2C2，默认0x29。验收前断电移除TCA。
使用DL1X(direct=True)；旧DL1X(0)仍经TCA CH0。两种模式不可并用。

---- 以下继承V14的TCA模式及其他外设分配 ----
'''+p.read_text())
p=r/'API_COMPATIBILITY.txt'; p.write_text('''V15接口补充（优先于以下旧版说明）：
DL1X(channel=0, *, direct=False, capture_div=1, i2c=2, mux_addr=0x70,
     address=0x29, timing_budget=20, inter_measurement=0, start=True, freq=400000)
direct=True：单只TOF直连I2C2；省略channel或传0。mux_addr仍验证范围，但不访问该地址。
direct=False：旧TCA模式，channel=0..7，兼容所有旧调用。
重复直连、直连与TCA模式DL1X混用、重复mux通道：ValueError，构造前拒绝，不访问总线。
直连期间TCA9548A构造/select/disable：OSError(EBUSY)，包括之前构造的TCA对象。
释放直连对象后可重建；实际硬件必须与所选模式匹配，软件不会自动切换接线。
DL1X.diagnostics()新增direct布尔键，直连失败channel=-1；保存的是最近一次失败。
所有read/capture/get/ready/start/stop/status/deinit用法不变，ticker.capture_list可包含直连对象。
status中的valid表示已经缓存过样本，不代表测距质量；请另外检查range_status（第三项）。

---- 历史说明（其TCA必需的描述仅适用于direct=False） ----
'''+p.read_text())
p=r/'BOOT_REPL_MESSAGE.txt'; p.write_text(p.read_text().replace('V14','V15'))
put('BUILD_COMMANDS.txt','''V15.0手动构建（不烧录）：
PowerShell:
  wsl -d Ubuntu -u ku -- bash /mnt/d/Users/billiards_robot/firmware-V15.0/build_firmware.sh
活动源码：/home/ku/src/micropython；输出使用独立build-WEACTSTUDIO_MINI_STM32H743-V15.0。
脚本检查HEAD、25文件源码SHA256及DEPENDENCIES.txt，成功后保存bin/hex/dfu/elf/map。
脚本不自动覆盖活动源码；若校验不符，请先检查用户改动，不要直接强行覆盖。
本次只把V15修改的smartcar_tof.c同步到活动源码，其余24个快照文件保持V14原样。
禁止把旧版二进制当作新版本；不执行make clean/git reset/git clean/git push。
实际构建日志在BUILD_LOG.txt；产物哈希在FIRMWARE_SHA256SUMS.txt。
''')
put('tests/README.txt','''V15检查分类：
python3 tests/check_source.py --source-only：源码/接口/引脚/示例语法/哈希静态检查。
python3 tests/check_source.py：构建后同时检查产物存在。
python3 tests/test_tof_c_mock.py：提取实际C函数，经主机gcc+UBSan编译运行，模拟I2C事务。
覆盖原TCA路径与直连路径（各108项初始化事务故障），采集、回滚、停止、释放、软复位和模式互斥。
python3 tests/test_ticker_c_mock.py：保留V14调度器实际C分发测试，经主机gcc+UBSan运行。
python3 tests/test_protocol_reference.py / test_tof_reference.py：Python参考逻辑，不是设备测试。
python3 tests/check_artifacts.py：HEX/DFU校验和、地址及与BIN/ELF内容一致性、五种文件SHA256。
主机模拟不模拟真实STM32寄存器/中断时序，不证明板上测距、线路、负载或时序已通过。
''')
put('examples/21_tof_direct_scan.py','''# Run ALONE before creating DL1X; one VL53L4CD, no TCA, no ticker.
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
assert model == b"\\xeb\\xaa", "Expected VL53L4CD model EBAA"
print("PASS: address/model only, not a ranging test. Soft-reset before DL1X test.")
''')
put('examples/22_tof_direct_read.py','''# V15: one VL53L4CD directly on I2C2, PB10 SCL / PB11 SDA. No TCA.
from smartcar import DL1X
import time

tof = None
try:
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    tof.info()
    while True:
        distance = tof.read()
        status = tof.status()
        print("distance_mm=", distance, "range_status=", status[2], "status=", status)
        time.sleep_ms(100)
except OSError as exc:
    print("ERROR:", repr(exc), DL1X.diagnostics())
    raise
finally:
    if tof is not None:
        try:
            tof.deinit()
        except OSError as exc:
            print("CLEANUP ERROR:", repr(exc), DL1X.diagnostics())
            raise
''')
put('examples/23_tof_direct_lifecycle.py','''# Same-VM lifecycle test, NOT a physical soft-reset test. One direct VL53L4CD.
from smartcar import DL1X, TCA9548A
import time

for round_id in range(100):
    tof = None
    try:
        tof = DL1X(direct=True, freq=100000)
        for factory in (lambda: DL1X(direct=True), lambda: DL1X(1)):
            try:
                unexpected = factory()
            except ValueError:
                pass
            else:
                unexpected.deinit()
                raise AssertionError("Expected DL1X mode/ownership rejection")
        try:
            TCA9548A()
        except OSError as exc:
            assert exc.args[0] == 16, exc  # EBUSY, before any TCA I2C write
        else:
            raise AssertionError("Expected TCA guard")
        for _ in range(3):
            print("round", round_id, "mm", tof.read(), "status", tof.status())
        tof.stop()
        tof.start()
        tof.read()
    except OSError as exc:
        print("ERROR:", repr(exc), DL1X.diagnostics())
        raise
    finally:
        if tof is not None:
            tof.deinit()
    time.sleep_ms(10)
print("PASS: 100 direct create/read/stop/start/deinit rounds and mode guards")
''')
put('examples/24_tof_direct_soft_reset.py','''# Interactive acceptance: run, wait for samples, Ctrl+C then Ctrl+D.
# Repeat >=20 times without cycling sensor power. Intentionally no deinit/finally.
# Do NOT save as main.py during this test; soft reset must exercise firmware cleanup.
from smartcar import DL1X
import time

tof = DL1X(direct=True, freq=100000)
print("Ctrl+C then Ctrl+D, rerun without power cycling")
try:
    while True:
        print(tof.read(), tof.status())
        time.sleep_ms(100)
except OSError as exc:
    print("ERROR BEFORE RESET:", repr(exc), DL1X.diagnostics())
    raise
''')
put('examples/25_tof_direct_ticker.py','''# Direct C capture; foreground reads cache. No other I2C2 access while running.
from smartcar import DL1X, ticker
import time

tof = None
pit = None
try:
    tof = DL1X(direct=True, timing_budget=20, freq=100000)
    pit = ticker(2)  # TIM14, unchanged from V14
    pit.capture_list(tof)
    pit.start(50)  # C capture works WITHOUT any Python callback
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < 10000:
        print("cached_mm=", tof.get(), "status=", tof.status())
        time.sleep_ms(200)
    pit.stop()
    status = tof.status()
    print("FINAL:", status, DL1X.diagnostics())
    assert status[0] > 0 and status[1] == 0, "Check sensor/bus diagnostics"
finally:
    if pit is not None:
        pit.stop()  # stop capture before deinitializing sensor
    if tof is not None:
        tof.deinit()
''')
p=r/'examples/README.txt'; p.write_text('''V15新增（先只接一只TOF，断开TCA）：
21_tof_direct_scan.py：100kHz扫描和EBAA型号读取；只测试总线，不能代替测距。
22_tof_direct_read.py：前台测距；关注range_status，不只看数字。
23_tof_direct_lifecycle.py：100轮重建/停止/启动/释放，检查混用拒绝。
24_tof_direct_soft_reset.py：真实Ctrl+D软复位验收，刻意不使用finally清理。
25_tof_direct_ticker.py：C中断采集与前台缓存读取，先50ms周期验证。
不要把测试自动写入板上main.py。其它示例沿用旧版，其DL1X(0/1)仍需要TCA。

'''+p.read_text())
source=r/'source'
files=sorted(p for p in source.rglob('*') if p.is_file())
assert len(files)==25,len(files)
put('SOURCE_SHA256SUMS.txt',''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(source).as_posix()+'\n' for p in files))
rel='ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c'
old=(r.parent/'firmware-V14.0/source'/rel).read_text(); new=(source/rel).read_text()
put('SOURCE_CHANGES.patch',''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+rel,tofile='b/'+rel)))
