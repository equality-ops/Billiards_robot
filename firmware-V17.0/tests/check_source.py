"""V17 static source/package checks only; this file does not compile or access hardware."""
import sys
import ast
import csv
import hashlib
import re
from pathlib import Path

release = Path(__file__).resolve().parents[1]
source = release / "source"
board = source / "ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743"
module = board / "usermods/smartcar"
tof_path = module / "smartcar_tof.c"
mod_path = module / "modsmartcar.c"
extra_path = module / "smartcar_extra.c"
header_path = module / "smartcar_extra.h"
mk_path = module / "micropython.mk"

examples = sorted((release / "examples").glob("*.py"))
assert len(examples) >= 14, len(examples)
for example in examples:
    ast.parse(example.read_text(encoding="utf-8-sig"), filename=str(example))
print("PASS: example Python AST (no hardware execution)")

rows = list(csv.reader((source / "ports/stm32/boards/stm32h743_af.csv").open(encoding="utf-8")))
af = {
    row[1].strip(): {
        part.strip()
        for cell in row[2:18]
        for part in cell.split("/")
        if part.strip()
    }
    for row in rows[2:]
    if len(row) >= 18
}
assert "I2C2_SCL" in af["PB10"], sorted(af["PB10"])
assert "I2C2_SDA" in af["PB11"], sorted(af["PB11"])
pins = {
    row[1].strip()
    for row in csv.reader((board / "pins.csv").open(encoding="utf-8"))
    if len(row) >= 2
}
assert {"PB10", "PB11"} <= pins
print("PASS: I2C2 PB10/PB11 AF and exported board pins")

tof = tof_path.read_text(encoding="utf-8")
mod = mod_path.read_text(encoding="utf-8")
extra = extra_path.read_text(encoding="utf-8")
header = header_path.read_text(encoding="utf-8")
mk = mk_path.read_text(encoding="utf-8")

for token in [
    "#define TOF_COUNT (8)",
    "#define TOF_DEFAULT_MUX_ADDR (0x70)",
    "#define TOF_DEFAULT_SENSOR_ADDR (0x29)",
    "#define TOF_I2C_FREQ (400000)",
    "i2c_init(I2C2, pin_B10, pin_B11, tof_bus_frequency, 10)",
    "MP_QSTR_capture_div", "MP_QSTR_timing_budget", "MP_QSTR_inter_measurement",
    "MP_QSTR_capture", "MP_QSTR_get", "MP_QSTR_read", "MP_QSTR_ready",
    "MP_QSTR_start", "MP_QSTR_stop", "MP_QSTR_status", "MP_QSTR_deinit",
    "MP_QSTR_select", "MP_QSTR_disable", "MP_QSTR_mask",
    "channel must be 0..7", "TCA9548A requires I2C2 and address 0x70..0x77",
    "smartcar_tof_deinit_all", "smartcar_tof_init0",
]:
    assert token in tof, token
assert "tof_status_map[24]" in tof
assert "tof_init_sequence" in tof
assert "TOF method requires foreground context" in tof
assert "MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_tof_owner[TOF_COUNT])" in tof
assert "mp_raise_RuntimeError" not in tof
print("PASS: DL1X/TCA9548A API, addresses, I2C2 binding and bounded C path")

for token in [
    "smartcar_dl1x_type", "smartcar_tca9548a_type",
    "MP_QSTR_DL1X", "MP_QSTR_TOF_VL53L4CD", "MP_QSTR_TCA9548A",
    "smartcar_tof_capture_fast_obj(capture)",
    "capture object must be ADC_Group, encoder, KEY_HANDLER, IMU or DL1X",
]:
    assert token in mod, token
assert mod.count("MP_QSTR_DL1X") >= 1
assert mod.count("MP_QSTR_TCA9548A") >= 1
assert re.search(r"mp_obj_is_type\(capture, &smartcar_dl1x_type\).*?smartcar_tof_capture_fast_obj\(capture\)", mod, re.S)
print("PASS: smartcar exports and ticker.capture_list DL1X dispatch")

assert "smartcar_tof.c" in mk
for token in ["smartcar_tof_init0();", "smartcar_tof_deinit_all();"]:
    assert token in extra, token
for token in ["extern const mp_obj_type_t smartcar_dl1x_type;", "extern const mp_obj_type_t smartcar_tca9548a_type;"]:
    assert token in header, token
print("PASS: build inclusion and soft-reset resource cleanup hooks")

# Basic balanced-delimiter check after stripping comments and string/char literals.
for file in list(module.glob("*.c")) + [board / "machine_board.c", source / "ports/stm32/machine_uart.c"]:
    code = file.read_text(encoding="utf-8")
    code = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', "", code, flags=re.S)
    stack = []
    pairs = {")": "(", "}": "{", "]": "["}
    for char in code:
        if char in "({[":
            stack.append(char)
        elif char in ")}]":
            assert stack and stack.pop() == pairs[char], file
    assert not stack, file
print("PASS: balanced C delimiters (not a compiler)")

hash_lines = (release / "SOURCE_SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
assert len(hash_lines) == 25, len(hash_lines)
for line in hash_lines:
    digest, relative = line.split("  ", 1)
    snapshot_file = source / relative
    assert snapshot_file.is_file(), relative
    assert hashlib.sha256(snapshot_file.read_bytes()).hexdigest() == digest, relative
assert len([p for p in source.rglob("*") if p.is_file()]) == 25
print("PASS: 25-file source snapshot SHA256")

if "--source-only" not in sys.argv:
    for name in ["firmware.bin", "firmware.hex", "firmware.dfu", "firmware.elf", "firmware.map"]:
        path = release / name
        assert path.is_file() and path.stat().st_size > 0, name
    print("PASS: V17 firmware artifact set present and non-empty")

for name in ["README.txt", "CHANGELOG.txt", "API_COMPATIBILITY.txt", "PIN_ASSIGNMENT.txt", "BUILD_COMMANDS.txt", "build_firmware.sh"]:
    assert (release / name).is_file(), name
assert "make clean" not in (release / "build_firmware.sh").read_text(encoding="utf-8")
assert "build-WEACTSTUDIO_MINI_STM32H743-V17.0" in (release / "build_firmware.sh").read_text(encoding="utf-8")
print("PASS: release documentation and non-clean isolated build script")

assert "init_args[9] = mp_const_true" in mod  # C capture stays hard
assert "MP_QSTR_hard, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false}" in mod
assert "MP_QSTR_max_pending" in mod and "MP_QSTR_stats" in mod
assert "self->dispatch == job" in mod
assert "mp_sched_schedule" in mod and "smartcar_ticker_counter_inc(&job->dropped)" in mod
assert "gc_unlock(" not in mod and "gc_lock(" not in mod
cfg=(board / "mpconfigboard.h").read_text()
assert "smartcar_ticker_deinit_all(), smartcar_extra_deinit_all(), boardctrl_start_soft_reset(state)" in cfg
print("PASS: V17 deferred default, bounded notification accounting, preserved hard capture and cleanup chain")

assert "MP_QSTR_direct, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false}" in tof
assert "MP_QSTR_channel, MP_ARG_INT, {.u_int = 0}" in tof
assert "tof_slot_available(v[ARG_direct].u_bool, channel)" in tof
assert "self->direct = v[ARG_direct].u_bool" in tof
assert "ret == 0 && !self->direct" in tof
assert "int close_ret = tof_session_close(self)" in tof
assert tof.count("if (tof_has_direct_owner())") == 3
assert "mp_obj_new_bool(d.direct)" in tof
assert "self->direct ? -1 : self->channel" in tof
print("PASS: V17 direct API, routing, exclusive ownership, TCA guards and diagnostic mode")

for enum_block, array_block in re.findall(r'enum \{([^}]+)\};\s*static const mp_arg_t allowed\[\] = \{(.*?)\n    \};', tof, re.S):
    enum_names = re.findall(r'ARG_(\w+)', enum_block)
    array_names = re.findall(r'\{MP_QSTR_(\w+),', array_block)
    assert enum_names == array_names, (enum_names, array_names)
print("PASS: TOF/TCA argument enum ordering matches runtime argument table")

transport = tof[tof.index("static int tof_wait("):tof.index("static int tca_write(")]
for token in ["I2C_CR2_RELOAD", "tof_i2c_address", "tof_wait(0, start, budget)", "tof_trace.cr2 = I2C2->CR2", "spins--"]:
    assert token in transport, token
assert "tof_wait(I2C_ISR_TXE, start, budget)" in transport
assert "tof_wait(I2C_ISR_TXIS" not in transport
assert "HAL_GetTick(" not in transport and "mp_handle_pending(" not in transport
for field in ["transport", "phase", "byte_index", "cr2"]:
    assert "MP_QSTR_" + field in tof
assert 'mp_obj_new_str("reload-v17", 10)' in tof
print("PASS: V17 reload transport, bounded no-SysTick wait and diagnostic fields")
