"""ASCII line-delimited UART protocol encoder/decoder for wheel PID tuning."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Optional, Union


@dataclass(slots=True)
class TelemetryFrame:
    """Single telemetry sample sent from MCU to PC."""

    ts_ms: int
    wheel: int
    target: float
    actual: float
    pwm: float
    i_term: float
    p_term: Optional[float] = None
    d_term: Optional[float] = None
    pc_time: float = 0.0


@dataclass(slots=True)
class AckFrame:
    """Command acknowledgment frame sent from MCU to PC."""

    cmd: str


@dataclass(slots=True)
class ErrFrame:
    """Error notification frame sent from MCU to PC."""

    reason: str


ParsedFrame = Union[TelemetryFrame, AckFrame, ErrFrame]


def parse_line(line: str, pc_time: Optional[float] = None) -> Optional[ParsedFrame]:
    """Parse one ASCII line from MCU.

    Returns TelemetryFrame / AckFrame / ErrFrame, or None if the line is
    empty, malformed, or unrelated debug text.
    """
    text = line.strip()
    if not text:
        return None

    if text.startswith("DATA,"):
        parts = text.split(",")
        if len(parts) < 7:
            return None
        try:
            ts_ms = int(float(parts[1]))
            wheel = int(parts[2])
            target = float(parts[3])
            actual = float(parts[4])
            pwm = float(parts[5])
            i_term = float(parts[6])
            p_term = float(parts[7]) if len(parts) >= 8 and parts[7] != "" else None
            d_term = float(parts[8]) if len(parts) >= 9 and parts[8] != "" else None
        except ValueError:
            return None
        return TelemetryFrame(
            ts_ms=ts_ms,
            wheel=wheel,
            target=target,
            actual=actual,
            pwm=pwm,
            i_term=i_term,
            p_term=p_term,
            d_term=d_term,
            pc_time=time.perf_counter() if pc_time is None else pc_time,
        )

    if text.startswith("ACK,"):
        return AckFrame(cmd=text[4:].strip())

    if text.startswith("ERR,"):
        return ErrFrame(reason=text[4:].strip())

    return None


def cmd_wheel(wheel_id: int) -> str:
    return f"WHEEL,{int(wheel_id)}\n"


def cmd_mode(mode: str) -> str:
    mode_upper = mode.strip().upper()
    if mode_upper not in ("OPEN", "CLOSED", "STOP"):
        raise ValueError(f"Unsupported mode: {mode}")
    return f"MODE,{mode_upper}\n"


def cmd_pid(wheel_id: int, kp: float, ki: float, kd: float) -> str:
    return f"PID,{int(wheel_id)},{kp:.6f},{ki:.6f},{kd:.6f}\n"


def cmd_target(wheel_id: int, speed: float) -> str:
    return f"TARGET,{int(wheel_id)},{speed:.4f}\n"


def cmd_pwm(wheel_id: int, duty: float) -> str:
    return f"PWM,{int(wheel_id)},{duty:.2f}\n"


def cmd_reset_i(wheel_id: int) -> str:
    return f"RESET_I,{int(wheel_id)}\n"


def cmd_stop() -> str:
    return "STOP\n"
