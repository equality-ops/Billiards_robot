"""Two-stage PID Auto-Tuning state machine: FOPDT identification + closed-loop optimization."""

from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time
from typing import Callable, List, Optional, Tuple

import numpy as np

from .identifier import FOPDTModel, compute_simc_pid, identify_fopdt
from .metrics import CostWeights, STYLE_PRESETS, StepMetrics, analyze_step_response
from .protocol import (
    TelemetryFrame,
    cmd_mode,
    cmd_pid,
    cmd_pwm,
    cmd_reset_i,
    cmd_stop,
    cmd_target,
    cmd_wheel,
)
from .serial_worker import SerialTransport


@dataclass
class AutoTuneConfig:
    """Configuration for an auto-tuning session."""

    wheel_id: int = 0
    controller_type: str = "PI"          # "PI" or "PID"
    style: str = "balanced"              # "conservative" | "balanced" | "aggressive" | "custom"
    custom_weights: Optional[CostWeights] = None
    discretization: str = "dt_sec"       # "dt_sec" | "per_tick"

    # Open-loop identification parameters
    run_open_loop_id: bool = True
    open_loop_pwm: float = 2500.0
    id_duration_s: float = 1.6

    # Closed-loop evaluation parameters
    run_closed_loop_opt: bool = True
    target_speed: float = 100.0
    eval_duration_s: float = 1.6
    settle_timeout_s: float = 2.0
    max_iterations: int = 16
    settle_band_pct: float = 3.0

    # Safety limits
    pwm_limit: float = 10000.0
    max_safe_speed: float = 400.0
    telemetry_timeout_s: float = 0.6

    # Optional initial guess (used when skipping Stage 1)
    init_kp: float = 10.0
    init_ki: float = 50.0
    init_kd: float = 0.0

    # Time scaling (1.0 for real hardware; can be < 1.0 in fast non-realtime tests)
    use_mcu_timestamps: bool = True


@dataclass
class TuningTrial:
    """Record of one closed-loop evaluation trial."""

    iteration: int
    kp: float
    ki: float
    kd: float
    metrics: StepMetrics
    times: List[float] = field(default_factory=list)
    actuals: List[float] = field(default_factory=list)
    pwms: List[float] = field(default_factory=list)
    i_terms: List[float] = field(default_factory=list)


class AutoTunerEngine:
    """Runs FOPDT identification and bounded Twiddle closed-loop optimization."""

    def __init__(
        self,
        transport: SerialTransport,
        on_status: Optional[Callable[[str], None]] = None,
        on_model: Optional[Callable[[FOPDTModel, Tuple[float, float, float]], None]] = None,
        on_trial: Optional[Callable[[TuningTrial], None]] = None,
        on_finished: Optional[Callable[[bool, str, Optional[TuningTrial]], None]] = None,
    ) -> None:
        self.transport = transport
        self.on_status = on_status
        self.on_model = on_model
        self.on_trial = on_trial
        self.on_finished = on_finished

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False

        self._buf_lock = threading.Lock()
        self._capturing = False
        self._capture_wheel = 0
        self._capture_frames: List[TelemetryFrame] = []
        self._latest_frame: Optional[TelemetryFrame] = None
        self._last_rx_wall: float = 0.0

        self.last_model: Optional[FOPDTModel] = None
        self.trials: List[TuningTrial] = []
        self.best_trial: Optional[TuningTrial] = None

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self, config: AutoTuneConfig) -> None:
        if self._running:
            return
        if not self.transport.is_connected:
            self._emit_finished(False, "未连接串口或仿真器，无法启动自动调参。", None)
            return

        self._stop_event.clear()
        self._running = True
        self.last_model = None
        self.trials = []
        self.best_trial = None

        self._thread = threading.Thread(
            target=self._run_session,
            args=(config,),
            daemon=True,
            name="AutoTunerThread",
        )
        self._thread.start()

    def stop(self, emergency: bool = False) -> None:
        self._stop_event.set()
        if emergency and self.transport.is_connected:
            self.transport.send_line(cmd_stop())

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def _on_telemetry(self, frame: TelemetryFrame) -> None:
        with self._buf_lock:
            self._last_rx_wall = time.perf_counter()
            if frame.wheel == self._capture_wheel:
                self._latest_frame = frame
                if self._capturing:
                    self._capture_frames.append(frame)

    def _run_session(self, cfg: AutoTuneConfig) -> None:
        self._capture_wheel = cfg.wheel_id
        self._latest_frame = None
        self._last_rx_wall = 0.0
        self.transport.add_telemetry_listener(self._on_telemetry)

        try:
            self._emit_status(f"初始化轮子 #{cfg.wheel_id}，等待串口遥测...")
            self.transport.send_line(cmd_wheel(cfg.wheel_id))
            self.transport.send_line(cmd_mode("STOP"))
            self.transport.send_line(cmd_target(cfg.wheel_id, 0.0))

            if not self._wait_for_telemetry(cfg.telemetry_timeout_s * 3.0):
                self._emit_finished(False, "未收到目标轮子的 DATA 遥测帧，请检查串口连接与协议。", None)
                return

            kp, ki, kd = cfg.init_kp, cfg.init_ki, cfg.init_kd
            if cfg.controller_type.upper() == "PI":
                kd = 0.0

            # ---------------- Stage 1: Open-loop FOPDT Identification ----------------
            if cfg.run_open_loop_id:
                self._emit_status("阶段 1/2：正在等待轮子静止以进行开环阶跃辨识...")
                self._wait_until_stopped(cfg)
                if self._stop_event.is_set():
                    self._safe_finish(cfg, False, "用户已中止调参。")
                    return

                self._emit_status(
                    f"阶段 1/2：施加开环阶跃 PWM={cfg.open_loop_pwm:.0f}，采集 {cfg.id_duration_s:.1f}s..."
                )
                model = self._run_open_loop_id(cfg)
                self.last_model = model

                kp, ki, kd = compute_simc_pid(
                    model,
                    controller_type=cfg.controller_type,
                    style="balanced" if cfg.style == "custom" else cfg.style,
                    discretization=cfg.discretization,
                    dt_s=model.dt_sample,
                )
                self._emit_status(
                    f"辨识完成：K={model.gain_k:.5f}, τ={model.tau:.3f}s, θ={model.dead_time:.3f}s (R²={model.r2:.3f}) "
                    f"→ SIMC 初值 Kp={kp:.3f}, Ki={ki:.3f}, Kd={kd:.4f}"
                )
                if self.on_model:
                    self.on_model(model, (kp, ki, kd))

                if not cfg.run_closed_loop_opt:
                    self.transport.send_line(cmd_pid(cfg.wheel_id, kp, ki, kd))
                    self._safe_finish(cfg, True, "开环辨识完成，已计算并下发 SIMC 初始 PID 参数。")
                    return

            if self._stop_event.is_set():
                self._safe_finish(cfg, False, "用户已中止调参。")
                return

            # ---------------- Stage 2: Closed-loop Iterative Optimization ----------------
            if cfg.run_closed_loop_opt:
                self._emit_status("阶段 2/2：开始闭环阶跃响应自动迭代优化...")
                self._run_closed_loop_twiddle(cfg, kp, ki, kd)

            if self._stop_event.is_set():
                msg = "调参已停止，已恢复历史最优 PID 参数并停车。" if self.best_trial else "调参已中止并停车。"
                self._safe_finish(cfg, False, msg)
                return

            if self.best_trial is not None:
                bt = self.best_trial
                self._safe_finish(
                    cfg,
                    True,
                    f"自动调参完成！最优参数 Kp={bt.kp:.4f}, Ki={bt.ki:.4f}, Kd={bt.kd:.5f} "
                    f"(超调 {bt.metrics.overshoot_pct:.1f}%, 调节时间 {bt.metrics.settling_time:.2f}s, "
                    f"稳态误差 {bt.metrics.steady_state_error_pct:.1f}%)",
                )
            else:
                self._safe_finish(cfg, False, "未能获得有效的闭环评估结果。")

        except Exception as exc:
            self._safe_finish(cfg, False, f"自动调参异常中止: {exc}")
        finally:
            self._capturing = False
            self.transport.remove_telemetry_listener(self._on_telemetry)
            self._running = False

    def _safe_finish(self, cfg: AutoTuneConfig, ok: bool, message: str) -> None:
        if self.transport.is_connected:
            if self.best_trial is not None:
                bt = self.best_trial
                self.transport.send_line(cmd_pid(cfg.wheel_id, bt.kp, bt.ki, bt.kd))
            self.transport.send_line(cmd_target(cfg.wheel_id, 0.0))
            self.transport.send_line(cmd_mode("STOP"))
        self._emit_finished(ok, message, self.best_trial)

    def _wait_for_telemetry(self, timeout_s: float) -> bool:
        deadline = time.perf_counter() + timeout_s
        while not self._stop_event.is_set() and time.perf_counter() < deadline:
            with self._buf_lock:
                if self._latest_frame is not None:
                    return True
            time.sleep(0.02)
        return False

    def _wait_until_stopped(self, cfg: AutoTuneConfig) -> None:
        self.transport.send_line(cmd_target(cfg.wheel_id, 0.0))
        self.transport.send_line(cmd_pwm(cfg.wheel_id, 0.0))
        self.transport.send_line(cmd_mode("STOP"))

        threshold = max(abs(cfg.target_speed) * 0.03, 2.0)
        start_wall = time.perf_counter()
        first_ts_ms: Optional[int] = None
        calm_count = 0

        while not self._stop_event.is_set():
            with self._buf_lock:
                frame = self._latest_frame
            if frame is not None:
                if first_ts_ms is None:
                    first_ts_ms = frame.ts_ms
                if abs(frame.actual) <= threshold:
                    calm_count += 1
                    if calm_count >= 5:
                        return
                else:
                    calm_count = 0
                if cfg.use_mcu_timestamps and (frame.ts_ms - first_ts_ms) / 1000.0 >= cfg.settle_timeout_s:
                    return
            if time.perf_counter() - start_wall >= cfg.settle_timeout_s + 0.5:
                return
            time.sleep(0.015)

    def _collect_window(
        self,
        cfg: AutoTuneConfig,
        duration_s: float,
    ) -> Tuple[List[TelemetryFrame], bool, str]:
        """Collect telemetry frames for duration_s while enforcing safety watchdogs."""
        with self._buf_lock:
            self._capture_frames = []
            self._capturing = True

        start_wall = time.perf_counter()
        aborted_reason = ""
        diverged = False

        try:
            while not self._stop_event.is_set():
                now = time.perf_counter()
                with self._buf_lock:
                    frames_len = len(self._capture_frames)
                    last_frame = self._capture_frames[-1] if frames_len > 0 else None
                    first_frame = self._capture_frames[0] if frames_len > 0 else None
                    last_rx = self._last_rx_wall

                if last_rx > 0 and (now - last_rx) > cfg.telemetry_timeout_s:
                    diverged = True
                    aborted_reason = "遥测超时中断"
                    break

                if last_frame is not None and abs(last_frame.actual) > cfg.max_safe_speed:
                    self.transport.send_line(cmd_stop())
                    diverged = True
                    aborted_reason = f"触发超速保护 ({last_frame.actual:.1f} > {cfg.max_safe_speed:.1f})"
                    break

                if first_frame is not None and last_frame is not None and cfg.use_mcu_timestamps:
                    elapsed = (last_frame.ts_ms - first_frame.ts_ms) / 1000.0
                else:
                    elapsed = now - start_wall

                if elapsed >= duration_s:
                    break

                # Wall-clock safeguard in case MCU timestamps stall
                if now - start_wall >= duration_s * 3.0 + 1.5:
                    break

                time.sleep(0.01)
        finally:
            with self._buf_lock:
                self._capturing = False
                captured = list(self._capture_frames)

        return captured, diverged, aborted_reason

    def _run_open_loop_id(self, cfg: AutoTuneConfig) -> FOPDTModel:
        with self._buf_lock:
            init_vel = self._latest_frame.actual if self._latest_frame is not None else 0.0

        self.transport.send_line(cmd_mode("OPEN"))
        self.transport.send_line(cmd_pwm(cfg.wheel_id, cfg.open_loop_pwm))

        frames, diverged, reason = self._collect_window(cfg, cfg.id_duration_s)

        self.transport.send_line(cmd_pwm(cfg.wheel_id, 0.0))
        self.transport.send_line(cmd_mode("STOP"))

        if diverged:
            raise RuntimeError(f"开环辨识中止: {reason}")
        if len(frames) < 8:
            raise RuntimeError("开环辨识采集到的有效帧不足。")

        times = [(f.ts_ms - frames[0].ts_ms) / 1000.0 for f in frames]
        actuals = [f.actual for f in frames]
        return identify_fopdt(times, actuals, step_pwm=cfg.open_loop_pwm, initial_vel=init_vel)

    def _evaluate_pid(
        self,
        cfg: AutoTuneConfig,
        iteration: int,
        kp: float,
        ki: float,
        kd: float,
    ) -> TuningTrial:
        self._wait_until_stopped(cfg)

        self.transport.send_line(cmd_mode("CLOSED"))
        self.transport.send_line(cmd_reset_i(cfg.wheel_id))
        self.transport.send_line(cmd_pid(cfg.wheel_id, kp, ki, kd))
        self.transport.send_line(cmd_target(cfg.wheel_id, cfg.target_speed))

        frames, diverged, reason = self._collect_window(cfg, cfg.eval_duration_s)

        self.transport.send_line(cmd_target(cfg.wheel_id, 0.0))
        self.transport.send_line(cmd_mode("STOP"))

        if len(frames) > 0:
            t0 = frames[0].ts_ms
            times = [(f.ts_ms - t0) / 1000.0 for f in frames]
            actuals = [f.actual for f in frames]
            pwms = [f.pwm for f in frames]
            i_terms = [f.i_term for f in frames]
        else:
            times, actuals, pwms, i_terms = [], [], [], []

        weights = (
            cfg.custom_weights
            if (cfg.style == "custom" and cfg.custom_weights is not None)
            else STYLE_PRESETS.get(cfg.style, STYLE_PRESETS["balanced"])
        )

        metrics = analyze_step_response(
            times=times,
            actuals=actuals,
            pwms=pwms,
            i_terms=i_terms,
            target_speed=cfg.target_speed,
            base_speed=0.0,
            pwm_limit=cfg.pwm_limit,
            settle_band_pct=cfg.settle_band_pct,
            weights=weights,
            diverged=diverged,
            reason=reason,
        )

        trial = TuningTrial(
            iteration=iteration,
            kp=kp,
            ki=ki,
            kd=kd,
            metrics=metrics,
            times=times,
            actuals=actuals,
            pwms=pwms,
            i_terms=i_terms,
        )
        self.trials.append(trial)
        if self.best_trial is None or trial.metrics.cost < self.best_trial.metrics.cost:
            self.best_trial = trial

        if self.on_trial:
            self.on_trial(trial)
        return trial

    def _run_closed_loop_twiddle(
        self,
        cfg: AutoTuneConfig,
        init_kp: float,
        init_ki: float,
        init_kd: float,
    ) -> None:
        is_pid = cfg.controller_type.upper() == "PID"
        params = [max(init_kp, 1e-4), max(init_ki, 1e-4)]
        if is_pid:
            params.append(max(init_kd, 0.0))

        # Initial relative step sizes
        dp = [max(params[0] * 0.30, 0.2), max(params[1] * 0.30, 0.5)]
        if is_pid:
            dp.append(max(params[2] * 0.35, params[0] * 0.015, 0.02))

        # Parameter safety bounds around initial guess
        lb = [0.0, 0.0] + ([0.0] if is_pid else [])
        ub = [
            max(params[0] * 5.0, 500.0),
            max(params[1] * 5.0, 2000.0),
        ] + ([max(params[2] * 6.0, params[0] * 0.5, 50.0)] if is_pid else [])

        eval_count = 0

        def do_eval(p_vec: List[float]) -> float:
            nonlocal eval_count
            eval_count += 1
            kp_v = p_vec[0]
            ki_v = p_vec[1]
            kd_v = p_vec[2] if is_pid else 0.0
            self._emit_status(
                f"阶段 2/2：第 {eval_count}/{cfg.max_iterations} 轮测试 "
                f"(Kp={kp_v:.3f}, Ki={ki_v:.3f}, Kd={kd_v:.4f})..."
            )
            trial = self._evaluate_pid(cfg, eval_count, kp_v, ki_v, kd_v)
            return trial.metrics.cost

        best_cost = do_eval(params)
        if self._stop_event.is_set() or eval_count >= cfg.max_iterations:
            return

        # Bounded Coordinate Pattern Search (Twiddle)
        while not self._stop_event.is_set() and eval_count < cfg.max_iterations:
            # Stop early if all relative steps are very small
            rel_sum = sum(dp[i] / max(abs(params[i]), 1e-3) for i in range(len(params)))
            if rel_sum < 0.06:
                self._emit_status("参数步长已收敛，提前结束迭代。")
                break

            for i in range(len(params)):
                if self._stop_event.is_set() or eval_count >= cfg.max_iterations:
                    break

                # Try +dp[i]
                orig = params[i]
                cand_plus = float(np.clip(orig + dp[i], lb[i], ub[i]))
                if abs(cand_plus - orig) > 1e-6:
                    params[i] = cand_plus
                    cost = do_eval(params)
                    if cost < best_cost:
                        best_cost = cost
                        dp[i] *= 1.15
                        continue
                    params[i] = orig

                if self._stop_event.is_set() or eval_count >= cfg.max_iterations:
                    break

                # Try -dp[i]
                cand_minus = float(np.clip(orig - dp[i], lb[i], ub[i]))
                if abs(cand_minus - orig) > 1e-6:
                    params[i] = cand_minus
                    cost = do_eval(params)
                    if cost < best_cost:
                        best_cost = cost
                        dp[i] *= 1.15
                        continue
                    params[i] = orig

                # Neither direction improved: shrink step size
                dp[i] *= 0.6

    def _emit_status(self, message: str) -> None:
        if self.on_status:
            self.on_status(message)

    def _emit_finished(self, ok: bool, message: str, best: Optional[TuningTrial]) -> None:
        if self.on_finished:
            self.on_finished(ok, message, best)
