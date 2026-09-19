# STM32H743 MicroPython firmware V2.0 - smartcar C extension

Build date: 2026-09-18
Target board: WEACTSTUDIO_MINI_STM32H743
MCU: STM32H743VIT6
Flash start address: 0x08000000

## 1. What is included

This firmware keeps the existing `test` C module and adds the following C module:

```python
from smartcar import ticker, ADC_Group, encoder
```

The `smartcar` implementation follows section 3.2 of the RT1021-144Pin MicroPython firmware interface manual.

Implemented API:

- `ticker(id)`, id 0 to 3
- `ticker.callback(handler)`
- `ticker.start(period_ms)`
- `ticker.stop()`
- `ticker.ticks()`
- `ticker.capture_list(obj1, ..., obj8)`
- `ADC_Group(id)`, id 1 or 2
- `ADC_Group.init(id, period=..., average=...)`
- `ADC_Group.addch(pin_name)`
- `ADC_Group.capture()`, `get()`, `read()`
- `PMODE0` to `PMODE3`
- `AVG1`, `AVG4`, `AVG8`, `AVG16`, `AVG32`
- `encoder(PhaseA, PhaseB, invert=False, capture_div=1)`
- `encoder.capture()`, `get()`, `read()`
- extra safety method: `encoder.deinit()`

## 2. Simple explanation

- `ticker` uses an STM32 hardware timer. It is not a normal Python polling loop. The hardware produces an interrupt periodically.
- Before each user callback, `ticker` calls the C capture routine of every object in `capture_list`.
- `ADC_Group` reads several ADC channels in C and stores their latest 12-bit values (0 to 4095).
- `encoder` first tries to use the STM32 hardware quadrature-encoder mode. If the two pins do not form CH1/CH2 of one supported timer, it automatically falls back to pulse-plus-direction mode: PhaseA is the rising-edge pulse input and PhaseB is the direction input.

## 3. Important real-time rule

The ticker callback runs as a hard interrupt. Keep it extremely short:

```python
flag = False

def on_tick(t):
    global flag
    flag = True
```

Do not use `print`, create lists/strings, access files, sleep, or perform slow communication in the callback. Put that work in the main loop after checking a flag.

The original manual recommends a ticker period of at least 5 ms. This firmware accepts 1 ms or more, but 5 ms or more is still recommended, especially when ADC channels are captured.

## 4. capture_list compatibility

This V2.0 firmware accepts `ADC_Group` and `encoder` objects in `ticker.capture_list()`.

The RT1021 manual also names `seekfree` sensor objects. Those classes are outside the `smartcar` module and are not implemented in this version, so unknown object types are rejected instead of being called unsafely from the interrupt.

## 5. Firmware files

- `firmware.bin`: raw binary. When programming manually, set address to `0x08000000`.
- `firmware.hex`: Intel HEX; the address is already included in the file.
- `firmware.dfu`: STM32 DfuSe package; the included element starts at `0x08000000`.
- `firmware.elf`: symbols and debug information, useful with ST-Link/GDB.
- `firmware.map`: linker map, useful for checking memory and symbols.

Do not concatenate or flash all three formats. Choose one format that matches the programmer.

## 6. First check after flashing

Open Thonny and select the MicroPython (generic) interpreter and the board's USB serial port, then run:

```python
import smartcar
from smartcar import ticker, ADC_Group, encoder
print(smartcar)
print(ticker, ADC_Group, encoder)
```

If all three names print without `ImportError`, the C module is present.


## V2.0 fix

V2.0 fixes construction of an encoder on a 32-bit STM32 timer, especially `encoder("A0", "A1")` on TIM2. V1.0 attempted to pass the unsigned value `0xffffffff` through MicroPython's signed `MP_ARG_INT` conversion and raised:

```text
OverflowError: overflow converting long int to machine word
```

V2.0 uses a machine-word-safe TIM2 auto-reload value and calculates forward/reverse wrap from the actual ARR value. This keeps PA0/PA1 hardware quadrature mode and does not change the ticker timer assignment.

## 7. Validation status

- Full firmware compilation: passed
- `smartcar` module registration in generated module table: passed
- GC root registration for interrupt-owned objects: passed
- ELF symbol check: passed
- DFU start address check (`0x08000000`): passed
- Hardware functional test: not performed automatically

Therefore: compilation and static verification passed; hardware functions still need on-board verification.
