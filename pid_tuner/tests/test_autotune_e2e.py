"""End-to-end closed-loop auto-tuning tests using VirtualCarSimulator."""

from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.exporter import (
    export_telemetry_csv,
    export_tuning_report_json,
    export_tuning_report_png,
)
from core.serial_worker import SerialTransport
from core.tuner import AutoTuneConfig, AutoTunerEngine


class TestAutoTuneEndToEnd(unittest.TestCase):
    def _run_e2e_case(self, controller_type: str, style: str, discretization: str = "dt_sec") -> None:
        transport = SerialTransport()
        transport.connect_simulator(dt_ms=10, discretization=discretization, real_time=False, seed=42)

        done_evt = threading.Event()
        result_box = {}
        collected_frames = []
        transport.add_telemetry_listener(lambda f: collected_frames.append(f))

        def on_finished(ok, msg, best):
            result_box["ok"] = ok
            result_box["msg"] = msg
            result_box["best"] = best
            done_evt.set()

        tuner = AutoTunerEngine(transport=transport, on_finished=on_finished)
        cfg = AutoTuneConfig(
            wheel_id=0,
            controller_type=controller_type,
            style=style,
            discretization=discretization,
            run_open_loop_id=True,
            open_loop_pwm=2500.0,
            id_duration_s=1.2,
            run_closed_loop_opt=True,
            target_speed=100.0,
            eval_duration_s=1.4,
            settle_timeout_s=1.5,
            max_iterations=8,
            pwm_limit=10000.0,
            max_safe_speed=350.0,
            use_mcu_timestamps=True,
        )

        try:
            tuner.start(cfg)
            self.assertTrue(done_evt.wait(timeout=15.0), "Auto-tuning timed out")
            self.assertTrue(result_box.get("ok"), f"Auto-tuning failed: {result_box.get('msg')}")
            self.assertIsNotNone(tuner.last_model)
            best = result_box.get("best")
            self.assertIsNotNone(best)
            assert best is not None
            self.assertTrue(best.metrics.valid)
            self.assertLess(best.metrics.steady_state_error_pct, 3.0)
            self.assertLess(best.metrics.overshoot_pct, 12.0 if style == "aggressive" else 6.0)
            self.assertLess(best.metrics.settling_time, 1.2)

            # Verify exporters work end-to-end on real session outputs
            with tempfile.TemporaryDirectory() as tmpdir:
                csv_p = export_telemetry_csv(Path(tmpdir) / "telemetry.csv", collected_frames[:200])
                json_p = export_tuning_report_json(
                    Path(tmpdir) / "report.json", cfg, tuner.last_model, tuner.trials, best
                )
                png_p = export_tuning_report_png(Path(tmpdir) / "report.png", tuner.trials, best)
                self.assertGreater(csv_p.stat().st_size, 100)
                self.assertGreater(json_p.stat().st_size, 100)
                self.assertGreater(png_p.stat().st_size, 1000)
        finally:
            transport.disconnect()

    def test_pi_balanced_dt_sec(self) -> None:
        self._run_e2e_case("PI", "balanced", "dt_sec")

    def test_pid_conservative_dt_sec(self) -> None:
        self._run_e2e_case("PID", "conservative", "dt_sec")

    def test_pi_aggressive_per_tick(self) -> None:
        self._run_e2e_case("PI", "aggressive", "per_tick")

    def test_emergency_stop_interrupts_session(self) -> None:
        transport = SerialTransport()
        transport.connect_simulator(dt_ms=10, discretization="dt_sec", real_time=True, seed=7)
        done_evt = threading.Event()
        tx_log = []
        transport.add_raw_tx_listener(lambda s: tx_log.append(s))

        tuner = AutoTunerEngine(transport=transport, on_finished=lambda ok, msg, best: done_evt.set())
        cfg = AutoTuneConfig(
            wheel_id=0,
            run_open_loop_id=True,
            id_duration_s=2.0,
            run_closed_loop_opt=True,
            max_iterations=10,
        )
        try:
            tuner.start(cfg)
            time.sleep(0.35)
            tuner.stop(emergency=True)
            self.assertTrue(done_evt.wait(timeout=3.0), "E-STOP did not stop tuner promptly")
            time.sleep(0.05)
            self.assertIn("STOP", tx_log)
        finally:
            transport.disconnect()


if __name__ == "__main__":
    unittest.main()
