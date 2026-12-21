"""V10 static text/AF/packaging checks only. Does NOT compile or execute C."""
import ast
import csv
import hashlib
import re
from pathlib import Path

release = Path(__file__).resolve().parents[1]
source = release / "source"
board = source / "ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743"
module = board / "usermods/smartcar"

for example in sorted((release / "examples").glob("*.py")):
    ast.parse(example.read_text(encoding="utf-8"), filename=str(example))
print("PASS: example Python AST (no hardware execution)")

rows = list(csv.reader((source / "ports/stm32/boards/stm32h743_af.csv").open(encoding="utf-8")))
af = {r[1].strip(): {part.strip() for cell in r[2:18] for part in cell.split("/") if part.strip()}
      for r in rows[2:] if len(r) >= 18}
expected_af = {
    "PE5": "TIM15_CH1", "PA0": "TIM2_CH1", "PA1": "TIM2_CH2",
    "PA6": "TIM3_CH1", "PA7": "TIM3_CH2", "PE9": "TIM1_CH1",
    "PE11": "TIM1_CH2", "PA2": "USART2_TX", "PA3": "USART2_RX",
    "PC6": "USART6_TX", "PC7": "USART6_RX",
}
for pin, signal in expected_af.items():
    assert signal in af[pin], (pin, signal, sorted(af[pin]))
pins = {row[1].strip() for row in csv.reader((board / "pins.csv").open(encoding="utf-8")) if len(row) >= 2}
assert {"PE5", "PE6", "PE10", "PE15", "PA2", "PA3", "PC6", "PC7"} <= pins
print("PASS: AF and exported pin checks")

motor_timers = {4, 15, 16, 17}
hardware_encoder_timers = {1, 2, 3}
ticker_timers = {6, 12, 13, 14}
assert motor_timers.isdisjoint(hardware_encoder_timers)
assert motor_timers.isdisjoint(ticker_timers)
assert hardware_encoder_timers.isdisjoint(ticker_timers)
assert 7 not in motor_timers | hardware_encoder_timers | ticker_timers
print("PASS: default timer sets are disjoint; TIM7 remains free")

mod = (module / "modsmartcar.c").read_text(encoding="utf-8")
extra = (module / "smartcar_extra.c").read_text(encoding="utf-8")
machine = (board / "machine_board.c").read_text(encoding="utf-8")
combined = mod + extra + machine

required_mod = [
    "12, 13, 14, 6", "GPIO_MODE_IT_RISING_FALLING", "transition[16]",
    "C6/C7 are reserved for UART6; use E10/E15", "nlr_push(&nlr)",
    "smartcar_exti_encoder)[phase_a->pin]", "return mp_const_none;",
]
for token in required_mod:
    assert token in mod, token
assert "pin_C6, pin_C7" in mod
default_timer_body = mod.split("static uint8_t smartcar_encoder_default_timer", 1)[1].split("static bool smartcar_find_encoder_af", 1)[0]
assert "pin_C6" not in default_timer_body and "pin_C7" not in default_timer_body
assert re.search(r"smartcar_encoder_timer\(.*?if \(!self->hardware_mode\).*?return mp_const_none;", mod, re.S)
assert "{pin_D14, pin_E5, pin_B8, pin_B9}" in extra
assert "{pin_D15, pin_E6, pin_D3, pin_D5}" in extra
assert "{4, 15, 16, 17}" in extra
assert "PWM_E5_DIR_E6" in extra
assert "PWM_A2_DIR_A3" not in extra
for token in ["ENCODER2", "A=E10", "B=E15", "software x4", "timer()=None",
              "ticker(3)=TIM6", "TIM7 remains free", '"A2", "A3"', '"C6", "C7"']:
    assert token in machine, token
assert "mp_obj_new_dict(13)" in machine
assert "mp_raise_RuntimeError" not in combined
print("PASS: V10 source allocation and RuntimeError regression text checks")

# Basic balanced-delimiter check after stripping comments/strings. This is not a C parser.
for file in list(module.glob("*.c")) + [board / "machine_board.c"]:
    code = file.read_text(encoding="utf-8")
    code = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '', code, flags=re.S)
    stack = []
    pairs = {")": "(", "}": "{", "]": "["}
    for char in code:
        if char in "({[":
            stack.append(char)
        elif char in ")} ]".replace(" ", ""):
            assert stack and stack.pop() == pairs[char], file
    assert not stack, file
print("PASS: balanced source delimiters (not compilation)")

for line in (release / "SOURCE_SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
    digest, relative = line.split("  ", 1)
    assert hashlib.sha256((source / relative).read_bytes()).hexdigest() == digest, relative
forbidden = {".bin", ".hex", ".dfu", ".elf", ".map"}
artifacts = [p for p in release.iterdir() if p.is_file() and p.suffix.lower() in forbidden]
assert not artifacts, artifacts
print("PASS: snapshot SHA256 and source-only release (no firmware artifacts)")
