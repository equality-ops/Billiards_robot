# smartcar V2.0 pin and timer assignment

## Hardware ticker timers

| smartcar id | STM32 timer |
|---:|---|
| 0 | TIM12 |
| 1 | TIM13 |
| 2 | TIM14 |
| 3 | TIM15 |

These timers are kept separate from the recommended encoder timers.

## Recommended hardware quadrature encoder pairs

| Encoder | PhaseA | PhaseB | Timer |
|---|---|---|---|
| 1 | A0 / PA0 | A1 / PA1 | TIM2 CH1/CH2 |
| 2 | A6 / PA6 | A7 / PA7 | TIM3 CH1/CH2 |
| 3 | C6 / PC6 | C7 / PC7 | TIM8 CH1/CH2 |
| 4 | E9 / PE9 | E11 / PE11 | TIM1 CH1/CH2 |

Only use a pair if those pins are not being used by another peripheral in your own project.

Notes:

- PC6/PC7 can also be USART6 pins.
- PE11 can also be SPI4 NSS.
- Calling `encoder.deinit()` releases the smartcar timer or EXTI resource.

## Recommended ADC inputs

Start with:

```text
C0/PC0, C1/PC1, C2/PC2, C3/PC3, C4/PC4, C5/PC5
```

The code checks the actual generated STM32 pin metadata. `ADC_Group(1)` only accepts ADC1-capable pins; `ADC_Group(2)` only accepts ADC2-capable pins.

## Board resources deliberately avoided

| Function | Pins |
|---|---|
| USB FS | PA11, PA12 |
| SWD debug | PA13, PA14 |
| K1 button | PC13 |
| User LED | PE3 |
| SPI flash | PD6, PB3, PD7, PB4 |
| QSPI/ROM filesystem | PB6, PB2, PD11, PD12, PE2, PD13 |
| SD card | PC8, PC9, PC10, PC11, PC12, PD2, PD4 |

Do not reuse these pins unless you intentionally disable the corresponding board feature.

## Pulse-plus-direction fallback

If the two constructor pins are not CH1 and CH2 of one encoder-capable timer:

- PhaseA becomes a rising-edge EXTI pulse input.
- PhaseB becomes a digital direction input.
- If the sign is opposite to your motor direction, pass `invert=True`.

Example:

```python
enc = encoder("A2", "A3", invert=True, capture_div=1)
```
