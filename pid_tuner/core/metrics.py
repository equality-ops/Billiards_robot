"""Step-response performance metrics and cost function for PID auto-tuning."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Sequence

import numpy as np


@dataclass(slots=True)
class CostWeights:
    """Weights for the composite step-response cost function."""

    w_overshoot: float = 3.0
    w_settling: float = 2.0
    w_rise: float = 0.8
    w_ess: float = 4.0
    w_itae: float = 1.5
    w_chatter: float = 1.0
    w_saturation: float = 0.8


STYLE_PRESETS: Dict[str, CostWeights] = {
    "conservative": CostWeights(
        w_overshoot=6.0,
        w_settling=1.5,
        w_rise=0.4,
        w_ess=4.5,
        w_itae=1.2,
        w_chatter=1.8,
        w_saturation=1.2,
    ),
    "balanced": CostWeights(
        w_overshoot=3.0,
        w_settling=2.2,
        w_rise=0.9,
        w_ess=4.0,
        w_itae=1.6,
        w_chatter=1.0,
        w_saturation=0.8,
    ),
    "aggressive": CostWeights(
        w_overshoot=1.2,
        w_settling=3.5,
        w_rise=2.0,
        w_ess=3.5,
        w_itae=2.2,
        w_chatter=0.5,
        w_saturation=0.4,
    ),
}

STYLE_LABELS: Dict[str, str] = {
    "conservative": "稳健无超调",
    "balanced": "均衡快速",
    "aggressive": "激进响应",
}


@dataclass(slots=True)
class StepMetrics:
    """Computed closed-loop step response metrics."""

    target: float
    rise_time: float
    settling_time: float
    overshoot_pct: float
    steady_state_error_pct: float
    itae: float
    pwm_chatter: float
    pwm_saturation_ratio: float
    i_term_peak: float
    oscillation_count: int
    diverged: bool
    valid: bool
    cost: float
    reason: str = ""


def analyze_step_response(
    times: Sequence[float],
    actuals: Sequence[float],
    pwms: Sequence[float],
    i_terms: Sequence[float],
    target_speed: float,
    base_speed: float = 0.0,
    pwm_limit: float = 10000.0,
    settle_band_pct: float = 3.0,
    weights: CostWeights | None = None,
    diverged: bool = False,
    reason: str = "",
) -> StepMetrics:
    """Analyze a closed-loop step response and compute its composite cost."""
    w = weights if weights is not None else STYLE_PRESETS["balanced"]
    t = np.asarray(times, dtype=float)
    y = np.asarray(actuals, dtype=float)
    u = np.asarray(pwms, dtype=float)
    iterm = np.asarray(i_terms, dtype=float)

    step_delta = float(target_speed - base_speed)
    step_mag = abs(step_delta)

    if len(t) < 5 or step_mag < 1e-6:
        return StepMetrics(
            target=target_speed,
            rise_time=99.0,
            settling_time=99.0,
            overshoot_pct=100.0,
            steady_state_error_pct=100.0,
            itae=99.0,
            pwm_chatter=1.0,
            pwm_saturation_ratio=1.0,
            i_term_peak=float(np.max(np.abs(iterm))) if len(iterm) else 0.0,
            oscillation_count=0,
            diverged=True,
            valid=False,
            cost=1e6,
            reason=reason or "Insufficient samples or zero step",
        )

    t = t - t[0]
    duration = max(float(t[-1]), 1e-3)
    direction = 1.0 if step_delta > 0 else -1.0

    # Normalized response: 0 at base_speed, 1 at target_speed
    y_norm = (y - base_speed) * direction / step_mag
    err_norm = 1.0 - y_norm

    # Rise time: 10% -> 90%
    idx_10 = np.where(y_norm >= 0.10)[0]
    idx_90 = np.where(y_norm >= 0.90)[0]
    if len(idx_10) > 0 and len(idx_90) > 0 and idx_90[0] >= idx_10[0]:
        rise_time = float(t[idx_90[0]] - t[idx_10[0]])
    else:
        rise_time = duration

    # Overshoot %
    peak_norm = float(np.max(y_norm))
    overshoot_pct = max(0.0, (peak_norm - 1.0) * 100.0)

    # Settling time (last exit from +/- settle_band_pct%)
    band = settle_band_pct / 100.0
    outside = np.where(np.abs(err_norm) > band)[0]
    if len(outside) == 0:
        settling_time = 0.0
    elif outside[-1] == len(t) - 1:
        settling_time = duration
    else:
        settling_time = float(t[outside[-1] + 1])

    # Steady-state error over last 20% of window
    tail_start = max(0, int(len(t) * 0.80))
    steady_state_error_pct = float(abs(np.mean(err_norm[tail_start:])) * 100.0)

    # Normalized ITAE (time-weighted absolute normalized error, normalized by duration^2)
    dt_arr = np.diff(t)
    if len(dt_arr) > 0:
        t_mid = 0.5 * (t[:-1] + t[1:])
        e_mid = 0.5 * (np.abs(err_norm[:-1]) + np.abs(err_norm[1:]))
        itae = float(np.sum(t_mid * e_mid * dt_arr) / (duration * duration))
    else:
        itae = 1.0

    # PWM chatter & saturation
    pwm_scale = max(abs(pwm_limit), 1.0)
    if len(u) > 1:
        pwm_chatter = float(np.mean(np.abs(np.diff(u))) / pwm_scale)
    else:
        pwm_chatter = 0.0
    pwm_saturation_ratio = float(np.mean(np.abs(u) >= 0.98 * pwm_scale))
    i_term_peak = float(np.max(np.abs(iterm))) if len(iterm) else 0.0

    # Oscillation count: sign changes of error after first crossing 85%
    oscillation_count = 0
    idx_85 = np.where(y_norm >= 0.85)[0]
    if len(idx_85) > 0:
        post_err = err_norm[idx_85[0] :]
        # Ignore tiny noise within +/- 1.5%
        sig = np.where(np.abs(post_err) > 0.015, np.sign(post_err), 0.0)
        nz = sig[sig != 0.0]
        if len(nz) > 1:
            oscillation_count = int(np.sum(nz[:-1] * nz[1:] < 0))

    # Detect divergence or excessive oscillation
    if not diverged:
        if overshoot_pct > 80.0 or peak_norm > 1.8 or np.min(y_norm) < -0.5:
            diverged = True
            reason = reason or f"Excessive overshoot/divergence ({overshoot_pct:.1f}%)"
        elif oscillation_count >= 10 and steady_state_error_pct > 5.0:
            diverged = True
            reason = reason or f"Sustained oscillation ({oscillation_count} crossings)"

    # Composite cost (all terms scaled to roughly O(0..10) for normal responses)
    cost = (
        w.w_overshoot * (overshoot_pct / 10.0)
        + w.w_settling * (settling_time / duration) * 5.0
        + w.w_rise * (rise_time / duration) * 3.0
        + w.w_ess * (steady_state_error_pct / 5.0)
        + w.w_itae * (itae * 10.0)
        + w.w_chatter * (pwm_chatter * 10.0)
        + w.w_saturation * (pwm_saturation_ratio * 2.0)
        + 0.35 * max(0, oscillation_count - 2)
    )

    if diverged:
        cost += 500.0

    return StepMetrics(
        target=target_speed,
        rise_time=rise_time,
        settling_time=settling_time,
        overshoot_pct=overshoot_pct,
        steady_state_error_pct=steady_state_error_pct,
        itae=itae,
        pwm_chatter=pwm_chatter,
        pwm_saturation_ratio=pwm_saturation_ratio,
        i_term_peak=i_term_peak,
        oscillation_count=oscillation_count,
        diverged=diverged,
        valid=not diverged,
        cost=float(cost),
        reason=reason,
    )
