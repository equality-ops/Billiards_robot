# V2.0 change log

Date: 2026-09-18

## Fixed

- Fixed `OverflowError: overflow converting long int to machine word` when constructing `encoder("A0", "A1")`.
- TIM2 is a 32-bit timer. V1.0 passed `0xffffffff` into a signed MicroPython integer argument.
- V2.0 uses `0x7fffffff` as the auto-reload value and performs direction-aware modular delta calculation using the actual ARR.

## Unchanged

- PA0/PA1 still use TIM2 CH1/CH2 hardware quadrature mode.
- `ticker(0..3)` still use TIM12/TIM13/TIM14/TIM15 and do not conflict with TIM2.
- Firmware flash start remains `0x08000000`.

## Validation

Compilation and static verification passed. Hardware functions still need on-board verification.
