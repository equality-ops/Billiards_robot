"""Static text/AF/packaging checks only. Does NOT compile or execute C."""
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

rows = list(csv.reader((source / "ports/stm32/boards/stm32h743_af.csv").open()))
af = {r[1].strip(): {part.strip() for cell in r[2:18] for part in cell.split("/")}
      for r in rows[2:] if len(r) >= 18}
expected = {
    "PD14": "TIM4_CH3", "PA2": "TIM5_CH3", "PB8": "TIM16_CH1", "PB9": "TIM17_CH1",
    "PA0": "TIM2_CH1", "PA1": "TIM2_CH2", "PA6": "TIM3_CH1", "PA7": "TIM3_CH2",
    "PC6": "TIM8_CH1", "PC7": "TIM8_CH2", "PE9": "TIM1_CH1", "PE11": "TIM1_CH2",
    "PB13": "SPI2_SCK", "PB14": "SPI2_MISO", "PB15": "SPI2_MOSI",
    "PD8": "USART3_TX", "PD9": "USART3_RX", "PE8": "UART7_TX", "PE7": "UART7_RX",
}
for pin, signal in expected.items():
    assert signal in af[pin], (pin, signal)
for pin, options in {"PD14": (4,), "PA2": (2, 5, 15), "PB8": (4, 16), "PB9": (4, 17)}.items():
    supported = {int(m.group(1)) for fn in af[pin] if (m := re.fullmatch(r"TIM(\d+)_CH[1-4]", fn))}
    assert set(options) == supported, (pin, supported)
pins = {row[1].strip() for row in csv.reader((board / "pins.csv").open()) if len(row) >= 2}
new_pins = set(expected) | {"PD15", "PA3", "PD3", "PD5", "PC0", "PC1", "PC2", "PC3", "PB12", "PE4"}
assert new_pins <= pins, new_pins - pins
motor_timers, encoder_timers, ticker_timers = {4, 5, 16, 17}, {2, 3, 8, 1}, {12, 13, 14, 15}
assert len(motor_timers | encoder_timers | ticker_timers) == 12
reserved = {"PA11", "PA12", "PA13", "PA14", "PC13", "PE3", "PC14", "PC15",
            "PD6", "PB3", "PD7", "PB4", "PB6", "PB2", "PD11", "PD12", "PE2", "PD13",
            "PC8", "PC9", "PC10", "PC11", "PC12", "PD2", "PD4"}
assert not new_pins & reserved, new_pins & reserved
print("PASS: AF mappings, exported pins, disjoint default timers, board reserved pins")

main = (module / "modsmartcar.c").read_text()
extra = (module / "smartcar_extra.c").read_text()
imu = (module / "smartcar_imu.c").read_text()
wireless = (module / "smartcar_wireless.c").read_text()
# Regression for the V8 build failure: this convenience helper does not exist.
for file in module.glob("*.c"):
    assert not re.search(r"\bmp_raise_RuntimeError\s*\(", file.read_text()), file
for code in (imu, wireless):
    assert re.search(r"mp_raise_msg\s*\(\s*&mp_type_RuntimeError\s*,", code)
print("PASS: RuntimeError C API regression text checks (not compilation)")
mk = (module / "micropython.mk").read_text()
for name in ("modsmartcar.c", "smartcar_extra.c", "smartcar_imu.c", "smartcar_wireless.c"):
    assert "$(SMARTCAR_MOD_DIR)/" + name in mk
for name in ("MOTOR_CONTROLLER", "KEY_HANDLER", "IMU660RX", "IMU963RX", "WIRELESS_UART"):
    assert "MP_QSTR_" + name in main
    assert "MP_QSTR_" + name in extra  # seekfree exports same types
assert "MP_REGISTER_MODULE(MP_QSTR_seekfree, seekfree_module)" in extra
for name in ("smartcar_key_handler_capture_fast_obj", "smartcar_imu660rx_capture_fast_obj", "smartcar_imu963rx_capture_fast_obj"):
    assert name in main
assert "TIM_OCMODE_FORCED_ACTIVE" in extra
assert "smartcar_extra_init0();" in main
cfg = (board / "mpconfigboard.h").read_text()
assert "smartcar_extra_deinit_all(), boardctrl_start_soft_reset(state)" in cfg
for uart, tx, rx in ((3, "D8", "D9"), (7, "E8", "E7")):
    assert re.search(r"#define\s+MICROPY_HW_UART%d_TX\s+\(pin_%s\)" % (uart, tx), cfg)
    assert re.search(r"#define\s+MICROPY_HW_UART%d_RX\s+\(pin_%s\)" % (uart, rx), cfg)
assert "spi_obj[1]" in imu and "mp_hal_ticks_cpu() - start" in imu
assert "mp_raise_NotImplementedError" in wireless
assert "machine_uart_obj_all" in wireless
pinmap = (board / "machine_board.c").read_text()
for group in ("MOTOR", "KEY", "IMU", "WIRELESS"):
    assert "MP_QSTR_" + group in pinmap
limit = int(re.search(r"MACHINE_BOARD_MAX_TUPLE_ITEMS\s+\((\d+)\)", pinmap).group(1))
for array in re.findall(r"static const char \*const \w+\[\] = \{(.*?)\};", pinmap, re.S):
    assert len(re.findall(r'"(?:\\.|[^"\\])*"', array)) <= limit
print("PASS: C registration/roots/hooks/pinmap text checks (NOT C syntax validation)")

# Basic bracket check after stripping strings and comments; deliberately no claim of parsing C.
for file in list(module.glob("*.c")) + [board / "machine_board.c"]:
    code = file.read_text()
    code = re.sub(r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '', code, flags=re.S)
    stack = []
    for char in code:
        if char in "({[":
            stack.append(char)
        elif char in ")}]":
            assert stack and stack.pop() == dict(zip(")}]", "({["))[char], file
    assert not stack, file
print("PASS: balanced source delimiters")

for line in (release / "SOURCE_SHA256SUMS.txt").read_text().splitlines():
    digest, relative = line.split("  ", 1)
    assert hashlib.sha256((source / relative).read_bytes()).hexdigest() == digest, relative
for file in release.rglob("*"):
    # After the USER compiles, firmware artifacts at release root are expected.
    if file.is_file() and file.suffix in {".bin", ".hex", ".dfu", ".elf", ".map"}:
        print("NOTICE: firmware artifact exists (not created by this checker):", file)
print("PASS: snapshot SHA256 manifest")
