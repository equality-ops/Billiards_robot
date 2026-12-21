"""Open-loop FOPDT system identification and SIMC initial PID synthesis."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence, Tuple

import numpy as np
from scipy.optimize import least_squares


@dataclass(slots=True)
class FOPDTModel:
    """First-Order Plus Dead-Time model: G(s) = K * exp(-theta * s) / (tau * s + 1)."""

    gain_k: float
    tau: float
    dead_time: float
    r2: float
    steady_vel: float
    step_pwm: float
    dt_sample: float


def fopdt_step_response(
    t: np.ndarray, k: float, tau: float, theta: float, step_u: float, y0: float
) -> np.ndarray:
    """Evaluate FOPDT step response at timestamps t (seconds, starting at 0)."""
    dt_eff = np.maximum(t - theta, 0.0)
    return y0 + k * step_u * (1.0 - np.exp(-dt_eff / max(tau, 1e-4)))


def identify_fopdt(
    times: Sequence[float],
    actuals: Sequence[float],
    step_pwm: float,
    initial_vel: float = 0.0,
) -> FOPDTModel:
    """Fit a FOPDT model to open-loop step response data."""
    t = np.asarray(times, dtype=float)
    y = np.asarray(actuals, dtype=float)

    if len(t) < 8:
        raise ValueError("辨识采样点过少，请检查串口数据速率或延长辨识时长。")
    if abs(step_pwm) < 1e-6:
        raise ValueError("开环阶跃 PWM 幅值不能为 0。")

    t = t - t[0]
    dt_sample = float(np.median(np.diff(t))) if len(t) > 1 else 0.01

    # Estimate steady-state velocity from the final 20% of the curve
    tail_idx = max(1, int(len(y) * 0.80))
    steady_vel = float(np.median(y[tail_idx:]))
    delta_y = steady_vel - initial_vel

    if abs(delta_y) < 1e-4:
        raise ValueError("开环阶跃下轮速几乎无变化，请检查电机供电、PWM 幅值或编码器连接。")

    k_init = delta_y / step_pwm

    # Estimate dead_time (10% crossing) and tau (63.2% crossing)
    y_norm = (y - initial_vel) / delta_y
    idx_10 = np.where(y_norm >= 0.10)[0]
    idx_63 = np.where(y_norm >= 0.632)[0]
    t10 = float(t[idx_10[0]]) if len(idx_10) > 0 else 0.01
    t63 = float(t[idx_63[0]]) if len(idx_63) > 0 else max(float(t[-1]) * 0.3, 0.05)

    theta_init = float(np.clip(max(0.0, t10 - 0.1 * max(t63 - t10, 0.01)), 0.0, min(0.5, float(t[-1]) * 0.4)))
    tau_init = float(np.clip(max(t63 - theta_init, 0.01), 0.005, 5.0))

    # Bound gain K to keep same sign as observed step response
    k_abs = abs(k_init)
    if k_init > 0:
        lb = [k_abs * 0.2, 0.005, 0.0]
        ub = [k_abs * 3.0, 10.0, min(1.0, float(t[-1]) * 0.5)]
    else:
        lb = [-k_abs * 3.0, 0.005, 0.0]
        ub = [-k_abs * 0.2, 10.0, min(1.0, float(t[-1]) * 0.5)]

    x0 = [
        float(np.clip(k_init, lb[0], ub[0])),
        float(np.clip(tau_init, lb[1], ub[1])),
        float(np.clip(theta_init, lb[2], ub[2])),
    ]

    def residual(params: np.ndarray) -> np.ndarray:
        pred = fopdt_step_response(t, params[0], params[1], params[2], step_pwm, initial_vel)
        return pred - y

    res = least_squares(residual, x0=x0, bounds=(lb, ub), loss="soft_l1", max_nfev=300)
    k_fit, tau_fit, theta_fit = [float(v) for v in res.x]

    pred = fopdt_step_response(t, k_fit, tau_fit, theta_fit, step_pwm, initial_vel)
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - ss_res / max(ss_tot, 1e-12)

    return FOPDTModel(
        gain_k=k_fit,
        tau=tau_fit,
        dead_time=theta_fit,
        r2=float(np.clip(r2, -1.0, 1.0)),
        steady_vel=steady_vel,
        step_pwm=step_pwm,
        dt_sample=dt_sample,
    )


def compute_simc_pid(
    model: FOPDTModel,
    controller_type: str = "PI",
    style: str = "balanced",
    discretization: str = "dt_sec",
    dt_s: float | None = None,
) -> Tuple[float, float, float]:
    """Compute initial positional PI/PID gains using SIMC (Skogestad IMC) rules.

    Args:
        model: Identified FOPDT model.
        controller_type: "PI" or "PID".
        style: "conservative", "balanced", or "aggressive".
        discretization:
            - "dt_sec": MCU uses integral += err * dt, deriv = (err - prev) / dt
            - "per_tick": MCU uses integral += err, deriv = err - prev
        dt_s: Sampling period in seconds (defaults to model.dt_sample).

    Returns:
        (kp, ki, kd) in MCU's expected scaling.
    """
    lambda_map = {
        "conservative": 1.2,
        "balanced": 0.7,
        "aggressive": 0.4,
    }
    lam = lambda_map.get(style, 0.7)

    tau = max(model.tau, 0.01)
    theta = max(model.dead_time, 0.002)
    k_abs = max(abs(model.gain_k), 1e-6)
    dt = max(dt_s if dt_s is not None else model.dt_sample, 1e-4)

    tau_c = max(lam * max(tau, theta), 1.5 * dt)

    # Parallel continuous-time SIMC formula
    kp = tau / (k_abs * (tau_c + theta))
    ti = min(tau, 4.0 * (tau_c + theta))
    ki_cont = kp / max(ti, 1e-4)

    if controller_type.upper() == "PID":
        td = min(0.5 * theta, 0.12 * tau)
        if style == "conservative":
            td *= 0.5
        kd_cont = kp * td
    else:
        kd_cont = 0.0

    if discretization == "per_tick":
        ki = ki_cont * dt
        kd = kd_cont / dt
    else:
        ki = ki_cont
        kd = kd_cont

    return float(kp), float(ki), float(kd)
