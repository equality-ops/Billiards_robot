"""Unit tests for FOPDT identification, SIMC synthesis, and step metrics."""

from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.identifier import compute_simc_pid, fopdt_step_response, identify_fopdt
from core.metrics import STYLE_PRESETS, analyze_step_response


class TestIdentifierAndMetrics(unittest.TestCase):
    def test_fopdt_identification_accuracy(self) -> None:
        t = np.arange(0.0, 1.5, 0.01)
        true_k = 0.045
        true_tau = 0.18
        true_theta = 0.03
        step_pwm = 2500.0
        rng = np.random.default_rng(123)
        y = fopdt_step_response(t, true_k, true_tau, true_theta, step_pwm, 0.0) + rng.normal(0, 0.25, size=len(t))

        model = identify_fopdt(t, y, step_pwm=step_pwm, initial_vel=0.0)
        self.assertAlmostEqual(model.gain_k, true_k, delta=0.003)
        self.assertAlmostEqual(model.tau, true_tau, delta=0.02)
        self.assertAlmostEqual(model.dead_time, true_theta, delta=0.015)
        self.assertGreater(model.r2, 0.99)

        kp_c, ki_c, kd_c = compute_simc_pid(model, "PI", "conservative", "dt_sec", 0.01)
        kp_a, ki_a, kd_a = compute_simc_pid(model, "PI", "aggressive", "dt_sec", 0.01)
        self.assertGreater(kp_a, kp_c)
        self.assertEqual(kd_c, 0.0)

        kp_tick, ki_tick, _ = compute_simc_pid(model, "PI", "balanced", "per_tick", 0.01)
        kp_sec, ki_sec, _ = compute_simc_pid(model, "PI", "balanced", "dt_sec", 0.01)
        self.assertAlmostEqual(kp_tick, kp_sec, places=6)
        self.assertAlmostEqual(ki_tick, ki_sec * 0.01, places=6)

    def test_step_metrics_and_style_ranking(self) -> None:
        t = np.arange(0.0, 1.5, 0.01)
        # Clean overdamped response (0% overshoot)
        y_clean = 100.0 * (1.0 - np.exp(-t / 0.15))
        # Underdamped response (~18% overshoot)
        y_over = 100.0 * (1.0 - np.exp(-t / 0.12) * (np.cos(14.0 * t) + 0.1 * np.sin(14.0 * t)))
        pwm = np.full_like(t, 2200.0)
        iterm = np.full_like(t, 2000.0)

        m_clean = analyze_step_response(t, y_clean, pwm, iterm, target_speed=100.0, weights=STYLE_PRESETS["conservative"])
        m_over = analyze_step_response(t, y_over, pwm, iterm, target_speed=100.0, weights=STYLE_PRESETS["conservative"])

        self.assertTrue(m_clean.valid)
        self.assertLess(m_clean.overshoot_pct, 1.0)
        self.assertLess(m_clean.steady_state_error_pct, 1.0)
        self.assertGreater(m_over.overshoot_pct, 10.0)
        self.assertLess(m_clean.cost, m_over.cost)


if __name__ == "__main__":
    unittest.main()
