"""Data export utilities (CSV telemetry, JSON summary, Matplotlib PNG report)."""

from __future__ import annotations

import csv
from dataclasses import asdict
import json
from pathlib import Path
from typing import Optional, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .identifier import FOPDTModel
from .protocol import TelemetryFrame
from .tuner import AutoTuneConfig, TuningTrial


def export_telemetry_csv(path: str | Path, frames: Sequence[TelemetryFrame]) -> Path:
    """Export raw telemetry frames to a UTF-8 CSV file."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["ts_ms", "wheel", "target", "actual", "pwm", "i_term", "p_term", "d_term"])
        for fr in frames:
            writer.writerow([
                fr.ts_ms,
                fr.wheel,
                f"{fr.target:.4f}",
                f"{fr.actual:.4f}",
                f"{fr.pwm:.2f}",
                f"{fr.i_term:.2f}",
                "" if fr.p_term is None else f"{fr.p_term:.2f}",
                "" if fr.d_term is None else f"{fr.d_term:.2f}",
            ])
    return out


def export_tuning_report_json(
    path: str | Path,
    config: Optional[AutoTuneConfig],
    model: Optional[FOPDTModel],
    trials: Sequence[TuningTrial],
    best_trial: Optional[TuningTrial],
) -> Path:
    """Export tuning configuration, FOPDT model, and iteration history as JSON."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "config": asdict(config) if config is not None else None,
        "fopdt_model": asdict(model) if model is not None else None,
        "best_trial": (
            {
                "iteration": best_trial.iteration,
                "kp": best_trial.kp,
                "ki": best_trial.ki,
                "kd": best_trial.kd,
                "metrics": asdict(best_trial.metrics),
            }
            if best_trial is not None
            else None
        ),
        "trials": [
            {
                "iteration": tr.iteration,
                "kp": tr.kp,
                "ki": tr.ki,
                "kd": tr.kd,
                "metrics": asdict(tr.metrics),
            }
            for tr in trials
        ],
    }
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def export_tuning_report_png(
    path: str | Path,
    trials: Sequence[TuningTrial],
    best_trial: Optional[TuningTrial],
) -> Path:
    """Render a high-DPI comparison PNG of initial vs best step response and cost convergence."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(3, 1, figsize=(9.5, 8.5), dpi=150)

    # 1. Speed step response comparison
    ax0 = axes[0]
    if trials:
        first = trials[0]
        if first.times:
            ax0.plot(first.times, first.actuals, label=f"Iter 1 (Kp={first.kp:.2f}, Ki={first.ki:.2f})", alpha=0.6, linestyle="--")
    if best_trial is not None and best_trial.times:
        ax0.plot(
            best_trial.times,
            best_trial.actuals,
            label=f"Best Iter {best_trial.iteration} (Kp={best_trial.kp:.2f}, Ki={best_trial.ki:.2f}, Kd={best_trial.kd:.3f})",
            linewidth=2.0,
            color="#007acc",
        )
        ax0.axhline(best_trial.metrics.target, color="#e63946", linestyle=":", linewidth=1.4, label="Target")
    ax0.set_title("Closed-Loop Step Response Comparison")
    ax0.set_ylabel("Speed")
    ax0.grid(True, alpha=0.3)
    ax0.legend(loc="lower right", fontsize=8)

    # 2. Best trial PWM & I-term
    ax1 = axes[1]
    if best_trial is not None and best_trial.times:
        ax1.plot(best_trial.times, best_trial.pwms, label="PWM Output", color="#2a9d8f", linewidth=1.5)
        ax1.plot(best_trial.times, best_trial.i_terms, label="Integral Term (I)", color="#f4a261", linewidth=1.5)
    ax1.set_title("Best Trial Control Effort (PWM & Integral Term)")
    ax1.set_ylabel("PWM / I-term")
    ax1.set_xlabel("Time (s)")
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc="best", fontsize=8)

    # 3. Cost convergence
    ax2 = axes[2]
    if trials:
        iters = [t.iteration for t in trials]
        costs = [min(t.metrics.cost, 100.0) for t in trials]
        ax2.plot(iters, costs, marker="o", linewidth=1.5, color="#457b9d")
        if best_trial is not None:
            ax2.scatter([best_trial.iteration], [min(best_trial.metrics.cost, 100.0)], color="#e63946", s=60, zorder=5)
    ax2.set_title("Optimization Cost Convergence")
    ax2.set_xlabel("Iteration")
    ax2.set_ylabel("Cost (capped at 100)")
    ax2.grid(True, alpha=0.3)

    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)
    return out
