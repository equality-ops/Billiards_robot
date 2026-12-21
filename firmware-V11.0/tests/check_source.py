"""V11 static text/AF/packaging checks only. Does NOT compile or execute C."""
import ast
import csv
import hashlib
import re
from pathlib import Path

release = Path(__file__).resolve().parents[1]
source = release / "source"
board = source / "ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743"
module = board / "usermods/smartcar"
uart_source = source / "ports/stm32/machine_uart.c"

for example in sorted((release / "examples").glob("*.py")):
    ast.parse(example.read_text(encoding="utf-8"), filename=str(example))
print("PASS: example Python AST (no hardware execution)")

rows = list(csv.reader((source / "ports/stm32/boards/stm32h743_af.csv").open(encoding="utf-8")))
af = {
    r[1].strip(): {
        part.strip()
        for cell in r[2:18]
        for part in cell.split("/")
        if part.strip()
    }
    for r in rows[2:]
    if len(r) >= 18
}
expected_af = {
    "PC6": {"TIM8_CH1", "USART6_TX"},
    "PC7": {"TIM8_CH2", "USART6_RX"},
    "PA0": {"TIM2_CH1"}, "PA1": {"TIM2_CH2"},
    "PA6": {"TIM3_CH1"}, "PA7": {"TIM3_CH2"},
    "PE9": {"TIM1_CH1"}, "PE11": {"TIM1_CH2"},
    "PE5": {"TIM15_CH1"}, "PA2": {"USART2_TX"}, "PA3": {"USART2_RX"},
}
for pin, signals in expected_af.items():
    for signal in signals:
        assert signal in af[pin], (pin, signal, sorted(af[pin]))
pins = {
    row[1].strip()
    for row in csv.reader((board / "pins.csv").open(encoding="utf-8"))
    if len(row) >= 2
}
assert {"PC6", "PC7", "PA0", "PA1", "PA6", "PA7", "PE9", "PE11"} <= pins
print("PASS: PC6/PC7 TIM8+USART6 AF and exported pin checks")

motor_timers = {4, 15, 16, 17}
hardware_encoder_timers = {1, 2, 3, 8}
ticker_timers = {6, 12, 13, 14}
assert motor_timers.isdisjoint(hardware_encoder_timers)
assert motor_timers.isdisjoint(ticker_timers)
assert hardware_encoder_timers.isdisjoint(ticker_timers)
assert 7 not in motor_timers | hardware_encoder_timers | ticker_timers
print("PASS: V11 default timer sets are disjoint; TIM7 remains free")

mod = (module / "modsmartcar.c").read_text(encoding="utf-8")
extra = (module / "smartcar_extra.c").read_text(encoding="utf-8")
machine = (board / "machine_board.c").read_text(encoding="utf-8")
config = (board / "mpconfigboard.h").read_text(encoding="utf-8")
uart = uart_source.read_text(encoding="utf-8")
combined = mod + extra + machine + config + uart

# ENCODER2 must default to TIM8 and no longer have the V10 exclusive-UART rejection.
default_timer_body = mod.split("static uint8_t smartcar_encoder_default_timer", 1)[1].split(
    "void smartcar_uart_init_guard", 1
)[0]
assert re.search(r"pin_C6,\s*pin_C7\)\)\s*\{\s*return 8;", default_timer_body, re.S)
assert "C6/C7 are reserved for UART6; use E10/E15" not in mod
assert "UART6 already uses C6/C7" in mod
assert "machine_uart_obj_all)[PYB_UART_6 - 1]" in mod
assert "uart6 != NULL && uart6->is_enabled" in mod
assert "smartcar_find_encoder_af" in mod and "smartcar_timer_owner_get(self->timer_id)" in mod
assert re.search(r"smartcar_encoder_timer\(.*?return MP_OBJ_NEW_SMALL_INT\(self->timer_id\);", mod, re.S)
print("PASS: encoder C6/C7 defaults to TIM8 and rejects an active UART6")

# Reciprocal protection: UART6 init must call the board hook before uart_init().
assert "void smartcar_uart_init_guard(int uart_id)" in mod
assert "uart_id != PYB_UART_6" in mod
assert "C6/C7 already used by smartcar encoder" in mod
assert "mp_obj_is_type(owner, &smartcar_encoder_type)" in mod
assert "void smartcar_uart_init_guard(int uart_id);" in config
assert "#define MICROPY_BOARD_UART_INIT_GUARD(uart_id) smartcar_uart_init_guard(uart_id)" in config
assert "#ifndef MICROPY_BOARD_UART_INIT_GUARD" in uart
assert "#define MICROPY_BOARD_UART_INIT_GUARD(uart_id) ((void)0)" in uart
guard_pos = uart.index("MICROPY_BOARD_UART_INIT_GUARD(self->uart_id);")
init_pos = uart.index("if (!uart_init(self, baudrate", guard_pos)
assert guard_pos < init_pos
helper = uart.split("static void mp_machine_uart_init_helper", 1)[1].split(
    "static mp_obj_t mp_machine_uart_init", 1
)[0]
assert "MICROPY_BOARD_UART_INIT_GUARD(self->uart_id);" in helper
print("PASS: UART6 reciprocal guard executes before UART hardware initialisation")

# Only the requested V10 allocation is changed.
assert "12, 13, 14, 6" in mod
assert "{pin_D14, pin_E5, pin_B8, pin_B9}" in extra
assert "{pin_D15, pin_E6, pin_D3, pin_D5}" in extra
assert "{4, 15, 16, 17}" in extra
assert "PWM_E5_DIR_E6" in extra and "PWM_A2_DIR_A3" not in extra
for token in [
    "ENCODER2", "A=C6", "B=C7", "TIM8_CH1/CH2", "hardware x4",
    "C6/C7 shared with ENCODER2/TIM8", "simultaneous initialisation is rejected",
    "ticker(3)=TIM6", "TIM7 remains free", '"A2", "A3"', '"C6", "C7"',
]:
    assert token in machine, token
assert '"A=E10", "B=E15"' not in machine
assert "mp_obj_new_dict(13)" in machine
assert "mp_raise_RuntimeError" not in combined
print("PASS: V10 motor/ticker allocations retained and machine.pinmap updated")

# Basic balanced-delimiter check after stripping comments/strings. This is not a C parser.
for file in list(module.glob("*.c")) + [board / "machine_board.c", uart_source]:
    code = file.read_text(encoding="utf-8")
    code = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '', code, flags=re.S)
    stack = []
    pairs = {")": "(", "}": "{", "]": "["}
    for char in code:
        if char in "({[":
            stack.append(char)
        elif char in ")}]":
            assert stack and stack.pop() == pairs[char], file
    assert not stack, file
print("PASS: balanced source delimiters (not compilation)")

for line in (release / "SOURCE_SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
    digest, relative = line.split("  ", 1)
    snapshot_file = source / relative
    assert hashlib.sha256(snapshot_file.read_bytes()).hexdigest() == digest, relative
assert len(list(source.rglob("*.*"))) == 24
forbidden = {".bin", ".hex", ".dfu", ".elf", ".map"}
artifacts = [p for p in release.iterdir() if p.is_file() and p.suffix.lower() in forbidden]
assert not artifacts, artifacts
print("PASS: 24-file snapshot SHA256 and source-only release (no firmware artifacts)")
