"""Virtual DC motor + positional PID simulator speaking the exact UART protocol."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import random
from typing import Deque, List


@dataclass
class WheelSimState:
    """Physical and controller state of one simulated wheel."""

    gain_k: float = 0.045          # steady speed / pwm (e.g. pwm=2500 -> ~112.5 counts/tick)
    tau: float = 0.16              # mechanical time constant (s)
    delay_steps: int = 2           # transport delay in ticks (2 * 10ms = 20ms)
    deadzone_pwm: float = 120.0    # Coulomb friction deadzone
    pwm_limit: float = 10000.0
    noise_std: float = 0.35

    mode: str = "STOP"             # OPEN | CLOSED | STOP
    kp: float = 0.0
    ki: float = 0.0
    kd: float = 0.0
    target: float = 0.0
    open_pwm: float = 0.0

    vel: float = 0.0
    pwm: float = 0.0
    i_term: float = 0.0
    p_term: float = 0.0
    d_term: float = 0.0
    prev_err: float = 0.0
    pwm_queue: Deque[float] = field(default_factory=lambda: deque([0.0, 0.0], maxlen=8))


class VirtualCarSimulator:
    """Simulates a 4-wheel STM32H743 smartcar communicating via ASCII UART lines."""

    def __init__(
        self,
        dt_ms: int = 10,
        discretization: str = "dt_sec",
        seed: int = 42,
    ) -> None:
        self.dt_ms = dt_ms
        self.dt_s = dt_ms / 1000.0
        self.discretization = discretization
        self.rng = random.Random(seed)
        self.ts_ms = 0
        self.active_wheel = 0

        # Slightly different motor parameters per wheel to mimic real hardware variation
        self.wheels: List[WheelSimState] = [
            WheelSimState(gain_k=0.045, tau=0.16, delay_steps=2, deadzone_pwm=120.0),
            WheelSimState(gain_k=0.042, tau=0.19, delay_steps=2, deadzone_pwm=150.0),
            WheelSimState(gain_k=0.048, tau=0.14, delay_steps=1, deadzone_pwm=100.0),
            WheelSimState(gain_k=0.040, tau=0.21, delay_steps=3, deadzone_pwm=140.0),
        ]
        for w in self.wheels:
            w.pwm_queue = deque([0.0] * max(1, w.delay_steps), maxlen=max(1, w.delay_steps))

    def handle_command(self, line: str) -> str:
        """Process one PC->MCU command line and return an ACK/ERR response line."""
        text = line.strip()
        if not text:
            return ""
        parts = text.split(",")
        cmd = parts[0].upper()

        try:
            if cmd == "STOP":
                for w in self.wheels:
                    w.mode = "STOP"
                    w.target = 0.0
                    w.open_pwm = 0.0
                    w.pwm = 0.0
                    w.i_term = 0.0
                    w.prev_err = 0.0
                return "ACK,STOP\n"

            if cmd == "WHEEL" and len(parts) >= 2:
                wid = int(parts[1])
                if 0 <= wid < len(self.wheels):
                    self.active_wheel = wid
                    return f"ACK,WHEEL,{wid}\n"
                return "ERR,INVALID_WHEEL\n"

            if cmd == "MODE" and len(parts) >= 2:
                mode = parts[1].upper()
                if mode not in ("OPEN", "CLOSED", "STOP"):
                    return "ERR,INVALID_MODE\n"
                w = self.wheels[self.active_wheel]
                w.mode = mode
                if mode == "STOP":
                    w.target = 0.0
                    w.open_pwm = 0.0
                    w.i_term = 0.0
                    w.prev_err = 0.0
                return f"ACK,MODE,{mode}\n"

            if cmd == "PID" and len(parts) >= 5:
                wid = int(parts[1])
                w = self.wheels[wid]
                w.kp = float(parts[2])
                w.ki = float(parts[3])
                w.kd = float(parts[4])
                return f"ACK,PID,{wid}\n"

            if cmd == "TARGET" and len(parts) >= 3:
                wid = int(parts[1])
                w = self.wheels[wid]
                w.target = float(parts[2])
                return f"ACK,TARGET,{wid}\n"

            if cmd == "PWM" and len(parts) >= 3:
                wid = int(parts[1])
                w = self.wheels[wid]
                w.open_pwm = max(-w.pwm_limit, min(w.pwm_limit, float(parts[2])))
                return f"ACK,PWM,{wid}\n"

            if cmd == "RESET_I" and len(parts) >= 2:
                wid = int(parts[1])
                w = self.wheels[wid]
                w.i_term = 0.0
                w.prev_err = 0.0
                return f"ACK,RESET_I,{wid}\n"
        except (ValueError, IndexError):
            return "ERR,PARSE_ERROR\n"

        return f"ERR,UNKNOWN_CMD,{cmd}\n"

    def step(self) -> str:
        """Advance simulation by one tick (dt_ms) and return active wheel DATA line."""
        self.ts_ms += self.dt_ms
        dt = self.dt_s

        for w in self.wheels:
            # 1. Compute control PWM
            if w.mode == "STOP":
                u_cmd = 0.0
                w.p_term = 0.0
                w.d_term = 0.0
            elif w.mode == "OPEN":
                u_cmd = w.open_pwm
                w.p_term = 0.0
                w.d_term = 0.0
            else:
                err = w.target - w.vel
                w.p_term = w.kp * err
                if self.discretization == "per_tick":
                    i_next = w.i_term + w.ki * err
                    w.d_term = w.kd * (err - w.prev_err)
                else:
                    i_next = w.i_term + w.ki * err * dt
                    w.d_term = w.kd * (err - w.prev_err) / dt

                # Anti-windup clamping
                i_limit = w.pwm_limit * 0.85
                w.i_term = max(-i_limit, min(i_limit, i_next))
                u_cmd = max(-w.pwm_limit, min(w.pwm_limit, w.p_term + w.i_term + w.d_term))
                w.prev_err = err

            w.pwm = u_cmd

            # 2. Transport delay + Coulomb deadzone + first-order motor plant
            u_delayed = w.pwm_queue[0]
            w.pwm_queue.append(u_cmd)

            if abs(u_delayed) <= w.deadzone_pwm:
                u_eff = 0.0
            else:
                u_eff = u_delayed - (w.deadzone_pwm if u_delayed > 0 else -w.deadzone_pwm)

            dv = (w.gain_k * u_eff - w.vel) / max(w.tau, 1e-4)
            w.vel += dv * dt

        aw = self.wheels[self.active_wheel]
        meas_vel = aw.vel + self.rng.gauss(0.0, aw.noise_std)
        return (
            f"DATA,{self.ts_ms},{self.active_wheel},"
            f"{aw.target:.3f},{meas_vel:.3f},{aw.pwm:.2f},"
            f"{aw.i_term:.2f},{aw.p_term:.2f},{aw.d_term:.2f}\n"
        )
