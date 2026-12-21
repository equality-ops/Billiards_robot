"""Main PySide6 window for the Wheel Speed PID Auto-Tuner."""

from __future__ import annotations

from collections import deque
from pathlib import Path
import time
from typing import Deque, Optional, Tuple

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.exporter import (
    export_telemetry_csv,
    export_tuning_report_json,
    export_tuning_report_png,
)
from core.identifier import FOPDTModel
from core.metrics import CostWeights, STYLE_LABELS, STYLE_PRESETS
from core.protocol import (
    AckFrame,
    ErrFrame,
    TelemetryFrame,
    cmd_mode,
    cmd_pid,
    cmd_pwm,
    cmd_reset_i,
    cmd_stop,
    cmd_target,
    cmd_wheel,
)
from core.serial_worker import SerialTransport, list_serial_ports
from core.tuner import AutoTuneConfig, AutoTunerEngine, TuningTrial
from ui.plot_widget import RealTimeOscilloscope


DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #181c24;
    color: #e2e8f0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 12px;
}
QGroupBox {
    border: 1px solid #2d3546;
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 12px;
    font-weight: bold;
    color: #93c5fd;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}
QPushButton {
    background-color: #263042;
    border: 1px solid #39465e;
    border-radius: 5px;
    padding: 6px 12px;
    color: #f1f5f9;
}
QPushButton:hover {
    background-color: #324058;
}
QPushButton:pressed {
    background-color: #1e2736;
}
QPushButton:disabled {
    background-color: #1f242f;
    color: #64748b;
    border-color: #293040;
}
QPushButton#primaryBtn {
    background-color: #2563eb;
    border-color: #3b82f6;
    font-weight: bold;
}
QPushButton#primaryBtn:hover {
    background-color: #1d4ed8;
}
QPushButton#estopBtn {
    background-color: #dc2626;
    border: 1px solid #f87171;
    color: #ffffff;
    font-weight: bold;
    font-size: 13px;
    padding: 6px 18px;
}
QPushButton#estopBtn:hover {
    background-color: #b91c1c;
}
QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #11151d;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 3px 6px;
    color: #f8fafc;
}
QTabWidget::pane {
    border: 1px solid #2d3546;
    border-radius: 5px;
    background-color: #181c24;
}
QTabBar::tab {
    background-color: #1f2532;
    color: #94a3b8;
    padding: 6px 14px;
    border-top-left-radius: 4px;
    border-top-right-radius: 4px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #2a3447;
    color: #ffffff;
    font-weight: bold;
}
QTableWidget {
    background-color: #12161f;
    alternate-background-color: #181d28;
    gridline-color: #273042;
    border: 1px solid #2d3546;
}
QHeaderView::section {
    background-color: #222a3a;
    color: #cbd5e1;
    padding: 4px;
    border: 1px solid #2d3546;
}
QPlainTextEdit {
    background-color: #10141c;
    border: 1px solid #2d3546;
    font-family: "Consolas", monospace;
    font-size: 11px;
    color: #cbd5e1;
}
QFrame#metricCard {
    background-color: #1f2634;
    border: 1px solid #2f3a4f;
    border-radius: 6px;
    padding: 4px 8px;
}
"""


class UiSignalBridge(QObject):
    """Thread-safe bridge from worker threads to the Qt GUI thread."""

    telemetry_received = Signal(object)
    raw_rx_received = Signal(str)
    raw_tx_received = Signal(str)
    ack_received = Signal(object)
    err_received = Signal(object)
    connection_changed = Signal(bool, str)

    tuner_status = Signal(str)
    tuner_model = Signal(object, object)
    tuner_trial = Signal(object)
    tuner_finished = Signal(bool, str, object)


class MainWindow(QMainWindow):
    """Desktop GUI for real-time wheel speed PID auto-tuning."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("轮速 PID 自动调参上位机 (UART Auto-Tuner)")
        self.resize(1380, 860)
        self.setStyleSheet(DARK_STYLESHEET)

        self.bridge = UiSignalBridge()
        self.transport = SerialTransport()
        self.tuner = AutoTunerEngine(
            transport=self.transport,
            on_status=lambda msg: self.bridge.tuner_status.emit(msg),
            on_model=lambda m, pid: self.bridge.tuner_model.emit(m, pid),
            on_trial=lambda tr: self.bridge.tuner_trial.emit(tr),
            on_finished=lambda ok, msg, best: self.bridge.tuner_finished.emit(ok, msg, best),
        )

        self._telemetry_history: Deque[TelemetryFrame] = deque(maxlen=20000)
        self._t0_ms: Optional[int] = None
        self._rx_count_window = 0
        self._last_fps_time = time.perf_counter()
        self._last_config: Optional[AutoTuneConfig] = None
        self._updating_weight_sliders = False

        self._setup_transport_callbacks()
        self._build_ui()
        self._connect_signals()
        self._refresh_ports()

        # 30 Hz plot refresh timer
        self._plot_timer = QTimer(self)
        self._plot_timer.setInterval(33)
        self._plot_timer.timeout.connect(self._on_plot_tick)
        self._plot_timer.start()

        # Global Esc shortcut for Emergency Stop
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self._on_estop)

    def _setup_transport_callbacks(self) -> None:
        self.transport.add_telemetry_listener(lambda f: self.bridge.telemetry_received.emit(f))
        self.transport.add_raw_rx_listener(lambda s: self.bridge.raw_rx_received.emit(s))
        self.transport.add_raw_tx_listener(lambda s: self.bridge.raw_tx_received.emit(s))
        self.transport.add_ack_listener(lambda a: self.bridge.ack_received.emit(a))
        self.transport.add_err_listener(lambda e: self.bridge.err_received.emit(e))
        self.transport.add_status_listener(lambda c, m: self.bridge.connection_changed.emit(c, m))

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # ---------------- Top Connection & Safety Bar ----------------
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        top_bar.addWidget(QLabel("串口:"))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(110)
        top_bar.addWidget(self.port_combo)

        self.refresh_btn = QPushButton("刷新")
        top_bar.addWidget(self.refresh_btn)

        top_bar.addWidget(QLabel("波特率:"))
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(["115200", "230400", "460800", "921600"])
        top_bar.addWidget(self.baud_combo)

        self.sim_checkbox = QCheckBox("离线仿真小车")
        self.sim_checkbox.setToolTip("不接真实硬件时，使用内置直流电机仿真器测试软件与自动调参流程")
        top_bar.addWidget(self.sim_checkbox)

        self.connect_btn = QPushButton("连接")
        self.connect_btn.setObjectName("primaryBtn")
        top_bar.addWidget(self.connect_btn)

        top_bar.addSpacing(12)
        top_bar.addWidget(QLabel("调试轮号:"))
        self.wheel_spin = QSpinBox()
        self.wheel_spin.setRange(0, 7)
        self.wheel_spin.setValue(0)
        top_bar.addWidget(self.wheel_spin)

        top_bar.addStretch(1)

        self.conn_status_lbl = QLabel("● 未连接")
        self.conn_status_lbl.setStyleSheet("color: #f87171; font-weight: bold;")
        top_bar.addWidget(self.conn_status_lbl)

        self.estop_btn = QPushButton("急停 STOP (Esc)")
        self.estop_btn.setObjectName("estopBtn")
        top_bar.addWidget(self.estop_btn)

        main_layout.addLayout(top_bar)

        # ---------------- Main Horizontal Splitter ----------------
        h_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(h_splitter, stretch=1)

        # Left Control Panel
        left_tabs = QTabWidget()
        left_tabs.setMinimumWidth(340)
        left_tabs.setMaximumWidth(420)
        left_tabs.addTab(self._build_autotune_tab(), "自动整定")
        left_tabs.addTab(self._build_manual_tab(), "手动调试")
        h_splitter.addWidget(left_tabs)

        # Right Visualization & History Panel
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        # Metric cards row
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(6)
        self.card_actual = self._make_metric_card("当前轮速", "--")
        self.card_target = self._make_metric_card("目标轮速", "--")
        self.card_tr = self._make_metric_card("上升时间 tr", "--")
        self.card_mp = self._make_metric_card("超调量 Mp", "--")
        self.card_ts = self._make_metric_card("调节时间 ts", "--")
        self.card_ess = self._make_metric_card("稳态误差 ess", "--")
        self.card_hz = self._make_metric_card("遥测速率", "0 Hz")
        for c in (
            self.card_actual,
            self.card_target,
            self.card_tr,
            self.card_mp,
            self.card_ts,
            self.card_ess,
            self.card_hz,
        ):
            cards_layout.addWidget(c)
        right_layout.addLayout(cards_layout)

        # Plot controls strip
        plot_ctrl = QHBoxLayout()
        plot_ctrl.addWidget(QLabel("时间窗口:"))
        self.win_combo = QComboBox()
        self.win_combo.addItems(["5 s", "10 s", "20 s"])
        self.win_combo.setCurrentIndex(1)
        plot_ctrl.addWidget(self.win_combo)

        self.pause_plot_btn = QPushButton("暂停波形")
        self.pause_plot_btn.setCheckable(True)
        plot_ctrl.addWidget(self.pause_plot_btn)

        self.clear_plot_btn = QPushButton("清空波形")
        plot_ctrl.addWidget(self.clear_plot_btn)

        self.show_pd_chk = QCheckBox("显示 P/D 项")
        plot_ctrl.addWidget(self.show_pd_chk)

        plot_ctrl.addStretch(1)

        self.export_csv_btn = QPushButton("导出遥测 CSV")
        self.export_report_btn = QPushButton("导出调参报告 (PNG+JSON)")
        plot_ctrl.addWidget(self.export_csv_btn)
        plot_ctrl.addWidget(self.export_report_btn)
        right_layout.addLayout(plot_ctrl)

        # Vertical splitter: Plots + Bottom History/Log tabs
        v_splitter = QSplitter(Qt.Orientation.Vertical)
        right_layout.addWidget(v_splitter, stretch=1)

        # Oscilloscope 1: Speed
        self.speed_plot = RealTimeOscilloscope("轮速跟踪 (Target vs Actual)")
        self.speed_plot.add_channel("target", "目标速度", "#f87171", dashed=True)
        self.speed_plot.add_channel("actual", "实际速度", "#38bdf8", dashed=False)
        v_splitter.addWidget(self.speed_plot)

        # Oscilloscope 2: PWM & I-term
        self.effort_plot = RealTimeOscilloscope("控制量与积分项 (PWM / I-term)")
        self.effort_plot.add_channel("pwm", "PWM 输出", "#34d399", dashed=False)
        self.effort_plot.add_channel("i_term", "积分项 I", "#fbbf24", dashed=False)
        self.effort_plot.add_channel("p_term", "比例项 P", "#a78bfa", dashed=True, visible=False)
        self.effort_plot.add_channel("d_term", "微分项 D", "#fb7185", dashed=True, visible=False)
        v_splitter.addWidget(self.effort_plot)

        # Bottom tabs: Iteration History + Serial Log
        bottom_tabs = QTabWidget()
        bottom_tabs.setMinimumHeight(160)

        self.history_table = QTableWidget(0, 9)
        self.history_table.setHorizontalHeaderLabels(
            ["轮次", "Kp", "Ki", "Kd", "tr (s)", "超调 (%)", "ts (s)", "稳态误差 (%)", "代价 Cost"]
        )
        self.history_table.setAlternatingRowColors(True)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.history_table.setToolTip("双击任意历史行可将该组 PID 参数回填并立即下发给小车")
        bottom_tabs.addTab(self.history_table, "调参迭代历史 (双击应用)")

        log_container = QWidget()
        log_layout = QVBoxLayout(log_container)
        log_layout.setContentsMargins(4, 4, 4, 4)
        log_bar = QHBoxLayout()
        self.show_data_log_chk = QCheckBox("显示高频 DATA 原始帧")
        self.clear_log_btn = QPushButton("清空日志")
        log_bar.addWidget(self.show_data_log_chk)
        log_bar.addStretch(1)
        log_bar.addWidget(self.clear_log_btn)
        log_layout.addLayout(log_bar)
        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumBlockCount(800)
        log_layout.addWidget(self.log_text)
        bottom_tabs.addTab(log_container, "状态与串口日志")

        v_splitter.addWidget(bottom_tabs)
        v_splitter.setSizes([280, 220, 210])

        h_splitter.addWidget(right_widget)
        h_splitter.setSizes([360, 1000])

        self.statusBar().showMessage("就绪。请连接串口或勾选「离线仿真小车」开始测试。")

    def _build_autotune_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setSpacing(8)

        # Strategy group
        grp_strategy = QGroupBox("1. 控制器与优化风格")
        form_s = QFormLayout(grp_strategy)

        self.ctrl_type_combo = QComboBox()
        self.ctrl_type_combo.addItems(["PI", "PID"])
        form_s.addRow("控制器类型:", self.ctrl_type_combo)

        self.discretization_combo = QComboBox()
        self.discretization_combo.addItem("按秒 dt 积分/微分 (推荐)", "dt_sec")
        self.discretization_combo.addItem("按采样步长 (per-tick)", "per_tick")
        form_s.addRow("小车端 PID 约定:", self.discretization_combo)

        self.style_combo = QComboBox()
        for key in ("conservative", "balanced", "aggressive"):
            self.style_combo.addItem(STYLE_LABELS[key], key)
        self.style_combo.addItem("自定义权重", "custom")
        self.style_combo.setCurrentIndex(1)
        form_s.addRow("响应风格预设:", self.style_combo)

        layout.addWidget(grp_strategy)

        # Custom weights sliders
        grp_weights = QGroupBox("2. 优化权重微调")
        grid_w = QGridLayout(grp_weights)
        self.w_overshoot_sl, self.w_overshoot_lbl = self._make_weight_slider(30)
        self.w_settling_sl, self.w_settling_lbl = self._make_weight_slider(22)
        self.w_ess_sl, self.w_ess_lbl = self._make_weight_slider(40)
        self.w_chatter_sl, self.w_chatter_lbl = self._make_weight_slider(10)

        rows = [
            ("超调惩罚:", self.w_overshoot_sl, self.w_overshoot_lbl),
            ("调节时间:", self.w_settling_sl, self.w_settling_lbl),
            ("稳态误差:", self.w_ess_sl, self.w_ess_lbl),
            ("PWM 平滑:", self.w_chatter_sl, self.w_chatter_lbl),
        ]
        for r, (name, sl, lbl) in enumerate(rows):
            grid_w.addWidget(QLabel(name), r, 0)
            grid_w.addWidget(sl, r, 1)
            grid_w.addWidget(lbl, r, 2)
        layout.addWidget(grp_weights)

        # Test & Safety parameters
        grp_params = QGroupBox("3. 阶跃测试与安全参数")
        form_p = QFormLayout(grp_params)

        self.id_pwm_spin = QDoubleSpinBox()
        self.id_pwm_spin.setRange(-20000, 20000)
        self.id_pwm_spin.setValue(2500.0)
        self.id_pwm_spin.setSingleStep(250.0)
        form_p.addRow("开环辨识 PWM:", self.id_pwm_spin)

        self.id_dur_spin = QDoubleSpinBox()
        self.id_dur_spin.setRange(0.5, 10.0)
        self.id_dur_spin.setValue(1.5)
        self.id_dur_spin.setSingleStep(0.2)
        form_p.addRow("辨识时长 (s):", self.id_dur_spin)

        self.target_spd_spin = QDoubleSpinBox()
        self.target_spd_spin.setRange(-10000, 10000)
        self.target_spd_spin.setValue(100.0)
        self.target_spd_spin.setSingleStep(10.0)
        form_p.addRow("闭环目标速度:", self.target_spd_spin)

        self.eval_dur_spin = QDoubleSpinBox()
        self.eval_dur_spin.setRange(0.5, 10.0)
        self.eval_dur_spin.setValue(1.6)
        self.eval_dur_spin.setSingleStep(0.2)
        form_p.addRow("单轮评估时长 (s):", self.eval_dur_spin)

        self.max_iter_spin = QSpinBox()
        self.max_iter_spin.setRange(3, 80)
        self.max_iter_spin.setValue(14)
        form_p.addRow("最大迭代次数:", self.max_iter_spin)

        self.pwm_limit_spin = QDoubleSpinBox()
        self.pwm_limit_spin.setRange(100, 65535)
        self.pwm_limit_spin.setValue(10000.0)
        self.pwm_limit_spin.setSingleStep(500.0)
        form_p.addRow("PWM 限幅:", self.pwm_limit_spin)

        self.max_safe_spd_spin = QDoubleSpinBox()
        self.max_safe_spd_spin.setRange(10, 100000)
        self.max_safe_spd_spin.setValue(350.0)
        self.max_safe_spd_spin.setSingleStep(50.0)
        form_p.addRow("安全速度上限:", self.max_safe_spd_spin)

        layout.addWidget(grp_params)

        # Action buttons
        grp_act = QGroupBox("4. 执行自动整定")
        act_layout = QVBoxLayout(grp_act)

        self.start_full_btn = QPushButton("一键自动调参 (开环辨识 + 闭环优化)")
        self.start_full_btn.setObjectName("primaryBtn")
        act_layout.addWidget(self.start_full_btn)

        sub_row = QHBoxLayout()
        self.start_id_only_btn = QPushButton("仅开环辨识")
        self.start_opt_only_btn = QPushButton("仅闭环微调")
        sub_row.addWidget(self.start_id_only_btn)
        sub_row.addWidget(self.start_opt_only_btn)
        act_layout.addLayout(sub_row)

        self.stop_tune_btn = QPushButton("停止并恢复最优参数")
        self.stop_tune_btn.setEnabled(False)
        act_layout.addWidget(self.stop_tune_btn)

        self.model_info_lbl = QLabel("辨识模型：尚未执行")
        self.model_info_lbl.setWordWrap(True)
        self.model_info_lbl.setStyleSheet("color: #94a3b8; padding-top: 4px;")
        act_layout.addWidget(self.model_info_lbl)

        layout.addWidget(grp_act)
        layout.addStretch(1)

        scroll.setWidget(container)
        return scroll

    def _build_manual_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        grp_pid = QGroupBox("位置式 PID 参数 (实时下发)")
        form_pid = QFormLayout(grp_pid)

        self.kp_spin = QDoubleSpinBox()
        self.kp_spin.setRange(0.0, 100000.0)
        self.kp_spin.setDecimals(4)
        self.kp_spin.setValue(20.0)
        form_pid.addRow("Kp:", self.kp_spin)

        self.ki_spin = QDoubleSpinBox()
        self.ki_spin.setRange(0.0, 100000.0)
        self.ki_spin.setDecimals(4)
        self.ki_spin.setValue(80.0)
        form_pid.addRow("Ki:", self.ki_spin)

        self.kd_spin = QDoubleSpinBox()
        self.kd_spin.setRange(0.0, 100000.0)
        self.kd_spin.setDecimals(5)
        self.kd_spin.setValue(0.0)
        form_pid.addRow("Kd:", self.kd_spin)

        pid_btns = QHBoxLayout()
        self.send_pid_btn = QPushButton("下发 PID")
        self.send_pid_btn.setObjectName("primaryBtn")
        self.reset_i_btn = QPushButton("清空积分 (RESET_I)")
        pid_btns.addWidget(self.send_pid_btn)
        pid_btns.addWidget(self.reset_i_btn)
        form_pid.addRow(pid_btns)
        layout.addWidget(grp_pid)

        grp_cmd = QGroupBox("手动控制指令")
        form_cmd = QFormLayout(grp_cmd)

        mode_row = QHBoxLayout()
        self.mode_closed_btn = QPushButton("闭环 CLOSED")
        self.mode_open_btn = QPushButton("开环 OPEN")
        self.mode_stop_btn = QPushButton("停止 STOP")
        mode_row.addWidget(self.mode_closed_btn)
        mode_row.addWidget(self.mode_open_btn)
        mode_row.addWidget(self.mode_stop_btn)
        form_cmd.addRow("控制模式:", mode_row)

        self.manual_target_spin = QDoubleSpinBox()
        self.manual_target_spin.setRange(-10000, 10000)
        self.manual_target_spin.setValue(100.0)
        self.send_target_btn = QPushButton("发送目标速度")
        t_row = QHBoxLayout()
        t_row.addWidget(self.manual_target_spin)
        t_row.addWidget(self.send_target_btn)
        form_cmd.addRow("目标速度:", t_row)

        quick_row = QHBoxLayout()
        for spd in (0, 50, 100, -100):
            btn = QPushButton(f"{spd}")
            btn.clicked.connect(lambda _=False, v=spd: self._send_quick_target(v))
            quick_row.addWidget(btn)
        form_cmd.addRow("快捷阶跃:", quick_row)

        self.manual_pwm_spin = QDoubleSpinBox()
        self.manual_pwm_spin.setRange(-20000, 20000)
        self.manual_pwm_spin.setValue(2000.0)
        self.send_pwm_btn = QPushButton("发送开环 PWM")
        p_row = QHBoxLayout()
        p_row.addWidget(self.manual_pwm_spin)
        p_row.addWidget(self.send_pwm_btn)
        form_cmd.addRow("开环 PWM:", p_row)

        layout.addWidget(grp_cmd)
        layout.addStretch(1)
        return widget

    def _make_metric_card(self, title: str, value: str) -> QFrame:
        card = QFrame()
        card.setObjectName("metricCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(2)
        t_lbl = QLabel(title)
        t_lbl.setStyleSheet("color: #94a3b8; font-size: 10px;")
        val_lbl = QLabel(value)
        val_lbl.setStyleSheet("color: #f8fafc; font-size: 14px; font-weight: bold;")
        v.addWidget(t_lbl)
        v.addWidget(val_lbl)
        card.value_label = val_lbl  # type: ignore[attr-defined]
        return card

    def _make_weight_slider(self, init_val: int) -> Tuple[QSlider, QLabel]:
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(0, 80)
        sl.setValue(init_val)
        lbl = QLabel(f"{init_val / 10.0:.1f}")
        lbl.setMinimumWidth(28)
        return sl, lbl

    def _connect_signals(self) -> None:
        self.refresh_btn.clicked.connect(self._refresh_ports)
        self.connect_btn.clicked.connect(self._on_toggle_connect)
        self.wheel_spin.valueChanged.connect(self._on_wheel_changed)
        self.estop_btn.clicked.connect(self._on_estop)

        self.style_combo.currentIndexChanged.connect(self._on_style_changed)
        for sl, lbl in (
            (self.w_overshoot_sl, self.w_overshoot_lbl),
            (self.w_settling_sl, self.w_settling_lbl),
            (self.w_ess_sl, self.w_ess_lbl),
            (self.w_chatter_sl, self.w_chatter_lbl),
        ):
            sl.valueChanged.connect(lambda val, l=lbl: self._on_weight_slider_moved(val, l))

        self.start_full_btn.clicked.connect(lambda: self._start_autotune(True, True))
        self.start_id_only_btn.clicked.connect(lambda: self._start_autotune(True, False))
        self.start_opt_only_btn.clicked.connect(lambda: self._start_autotune(False, True))
        self.stop_tune_btn.clicked.connect(lambda: self.tuner.stop(emergency=False))

        self.send_pid_btn.clicked.connect(self._on_send_pid)
        self.reset_i_btn.clicked.connect(self._on_reset_i)
        self.mode_closed_btn.clicked.connect(lambda: self._send_mode("CLOSED"))
        self.mode_open_btn.clicked.connect(lambda: self._send_mode("OPEN"))
        self.mode_stop_btn.clicked.connect(lambda: self._send_mode("STOP"))
        self.send_target_btn.clicked.connect(self._on_send_target)
        self.send_pwm_btn.clicked.connect(self._on_send_pwm)

        self.win_combo.currentIndexChanged.connect(self._on_window_changed)
        self.pause_plot_btn.toggled.connect(self._on_pause_plot)
        self.clear_plot_btn.clicked.connect(self._on_clear_plot)
        self.show_pd_chk.toggled.connect(self._on_toggle_pd)
        self.export_csv_btn.clicked.connect(self._on_export_csv)
        self.export_report_btn.clicked.connect(self._on_export_report)
        self.clear_log_btn.clicked.connect(self.log_text.clear)
        self.history_table.cellDoubleClicked.connect(self._on_history_double_click)

        # Bridge signals
        self.bridge.telemetry_received.connect(self._on_telemetry)
        self.bridge.raw_rx_received.connect(self._on_raw_rx)
        self.bridge.raw_tx_received.connect(self._on_raw_tx)
        self.bridge.err_received.connect(self._on_err_frame)
        self.bridge.connection_changed.connect(self._on_connection_changed)
        self.bridge.tuner_status.connect(self._on_tuner_status)
        self.bridge.tuner_model.connect(self._on_tuner_model)
        self.bridge.tuner_trial.connect(self._on_tuner_trial)
        self.bridge.tuner_finished.connect(self._on_tuner_finished)

    def _refresh_ports(self) -> None:
        current = self.port_combo.currentText()
        self.port_combo.clear()
        ports = list_serial_ports()
        self.port_combo.addItems(ports)
        if current in ports:
            self.port_combo.setCurrentText(current)

    def _on_toggle_connect(self) -> None:
        if self.transport.is_connected:
            if self.tuner.is_running:
                self.tuner.stop(emergency=True)
            self.transport.disconnect()
            return

        if self.sim_checkbox.isChecked():
            disc = self.discretization_combo.currentData()
            self.transport.connect_simulator(dt_ms=10, discretization=disc, real_time=True)
            self._t0_ms = None
            self.transport.send_line(cmd_wheel(self.wheel_spin.value()))
            return

        port = self.port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "未选择串口", "未检测到可用串口，请刷新或勾选「离线仿真小车」。")
            return
        baud = int(self.baud_combo.currentText())
        try:
            self.transport.connect_serial(port, baud)
            self._t0_ms = None
            self.transport.send_line(cmd_wheel(self.wheel_spin.value()))
        except Exception as exc:
            QMessageBox.critical(self, "串口连接失败", str(exc))

    def _on_connection_changed(self, connected: bool, message: str) -> None:
        self._append_log(f"[SYS] {message}")
        self.statusBar().showMessage(message)
        if connected:
            self.connect_btn.setText("断开")
            self.conn_status_lbl.setText("● 已连接" + (" (仿真)" if self.transport.is_sim else ""))
            self.conn_status_lbl.setStyleSheet("color: #4ade80; font-weight: bold;")
        else:
            self.connect_btn.setText("连接")
            self.conn_status_lbl.setText("● 未连接")
            self.conn_status_lbl.setStyleSheet("color: #f87171; font-weight: bold;")

    def _on_wheel_changed(self, wheel_id: int) -> None:
        if self.transport.is_connected:
            self.transport.send_line(cmd_wheel(wheel_id))

    def _on_estop(self) -> None:
        if self.tuner.is_running:
            self.tuner.stop(emergency=True)
        elif self.transport.is_connected:
            self.transport.send_line(cmd_stop())
        self._append_log("[E-STOP] 已发送全局急停指令 STOP！")
        self.statusBar().showMessage("已触发急停 STOP！")

    def _on_style_changed(self) -> None:
        style_key = self.style_combo.currentData()
        if style_key in STYLE_PRESETS:
            w = STYLE_PRESETS[style_key]
            self._updating_weight_sliders = True
            self.w_overshoot_sl.setValue(int(round(w.w_overshoot * 10)))
            self.w_settling_sl.setValue(int(round(w.w_settling * 10)))
            self.w_ess_sl.setValue(int(round(w.w_ess * 10)))
            self.w_chatter_sl.setValue(int(round(w.w_chatter * 10)))
            self._updating_weight_sliders = False

    def _on_weight_slider_moved(self, val: int, label: QLabel) -> None:
        label.setText(f"{val / 10.0:.1f}")
        if not self._updating_weight_sliders:
            idx = self.style_combo.findData("custom")
            if idx >= 0 and self.style_combo.currentIndex() != idx:
                self.style_combo.setCurrentIndex(idx)

    def _build_config(self, run_id: bool, run_opt: bool) -> AutoTuneConfig:
        style_key = self.style_combo.currentData()
        custom_w = CostWeights(
            w_overshoot=self.w_overshoot_sl.value() / 10.0,
            w_settling=self.w_settling_sl.value() / 10.0,
            w_ess=self.w_ess_sl.value() / 10.0,
            w_chatter=self.w_chatter_sl.value() / 10.0,
        )
        return AutoTuneConfig(
            wheel_id=self.wheel_spin.value(),
            controller_type=self.ctrl_type_combo.currentText(),
            style=style_key,
            custom_weights=custom_w,
            discretization=self.discretization_combo.currentData(),
            run_open_loop_id=run_id,
            open_loop_pwm=self.id_pwm_spin.value(),
            id_duration_s=self.id_dur_spin.value(),
            run_closed_loop_opt=run_opt,
            target_speed=self.target_spd_spin.value(),
            eval_duration_s=self.eval_dur_spin.value(),
            max_iterations=self.max_iter_spin.value(),
            pwm_limit=self.pwm_limit_spin.value(),
            max_safe_speed=self.max_safe_spd_spin.value(),
            init_kp=self.kp_spin.value(),
            init_ki=self.ki_spin.value(),
            init_kd=self.kd_spin.value(),
        )

    def _start_autotune(self, run_id: bool, run_opt: bool) -> None:
        if not self.transport.is_connected:
            QMessageBox.warning(self, "未连接", "请先连接串口或勾选「离线仿真小车」后点击连接。")
            return
        cfg = self._build_config(run_id, run_opt)
        self._last_config = cfg
        self.history_table.setRowCount(0)
        self._set_tuning_ui_busy(True)
        self.tuner.start(cfg)

    def _set_tuning_ui_busy(self, busy: bool) -> None:
        self.start_full_btn.setEnabled(not busy)
        self.start_id_only_btn.setEnabled(not busy)
        self.start_opt_only_btn.setEnabled(not busy)
        self.stop_tune_btn.setEnabled(busy)

    def _on_tuner_status(self, msg: str) -> None:
        self.statusBar().showMessage(msg)
        self._append_log(f"[TUNE] {msg}")

    def _on_tuner_model(self, model: FOPDTModel, init_pid: Tuple[float, float, float]) -> None:
        kp, ki, kd = init_pid
        self.model_info_lbl.setText(
            f"FOPDT 辨识结果：K={model.gain_k:.5f}, τ={model.tau:.3f}s, "
            f"θ={model.dead_time:.3f}s (R²={model.r2:.3f})\n"
            f"SIMC 初值：Kp={kp:.4f}, Ki={ki:.4f}, Kd={kd:.5f}"
        )
        self.kp_spin.setValue(kp)
        self.ki_spin.setValue(ki)
        self.kd_spin.setValue(kd)

    def _on_tuner_trial(self, trial: TuningTrial) -> None:
        m = trial.metrics
        row = self.history_table.rowCount()
        self.history_table.insertRow(row)
        vals = [
            str(trial.iteration),
            f"{trial.kp:.4f}",
            f"{trial.ki:.4f}",
            f"{trial.kd:.5f}",
            f"{m.rise_time:.3f}",
            f"{m.overshoot_pct:.1f}",
            f"{m.settling_time:.3f}",
            f"{m.steady_state_error_pct:.2f}",
            f"{m.cost:.3f}" if not m.diverged else f"发散({m.cost:.0f})",
        ]
        for col, text in enumerate(vals):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.history_table.setItem(row, col, item)

        # Highlight best row
        if self.tuner.best_trial is not None:
            best_iter = self.tuner.best_trial.iteration
            for r in range(self.history_table.rowCount()):
                is_best = self.history_table.item(r, 0).text() == str(best_iter)
                bg = QColor("#1e3a2f") if is_best else QColor(0, 0, 0, 0)
                for c in range(self.history_table.columnCount()):
                    self.history_table.item(r, c).setBackground(bg)

        self.history_table.scrollToBottom()

        # Update metric cards
        self.card_tr.value_label.setText(f"{m.rise_time:.2f} s")  # type: ignore[attr-defined]
        self.card_mp.value_label.setText(f"{m.overshoot_pct:.1f} %")  # type: ignore[attr-defined]
        self.card_ts.value_label.setText(f"{m.settling_time:.2f} s")  # type: ignore[attr-defined]
        self.card_ess.value_label.setText(f"{m.steady_state_error_pct:.2f} %")  # type: ignore[attr-defined]

    def _on_tuner_finished(self, ok: bool, msg: str, best: Optional[TuningTrial]) -> None:
        self._set_tuning_ui_busy(False)
        self.statusBar().showMessage(msg)
        self._append_log(f"[DONE] {msg}")
        if best is not None:
            self.kp_spin.setValue(best.kp)
            self.ki_spin.setValue(best.ki)
            self.kd_spin.setValue(best.kd)

    def _on_history_double_click(self, row: int, _col: int) -> None:
        try:
            kp = float(self.history_table.item(row, 1).text())
            ki = float(self.history_table.item(row, 2).text())
            kd = float(self.history_table.item(row, 3).text())
        except Exception:
            return
        self.kp_spin.setValue(kp)
        self.ki_spin.setValue(ki)
        self.kd_spin.setValue(kd)
        if self.transport.is_connected and not self.tuner.is_running:
            self._on_send_pid()
            self.statusBar().showMessage(f"已应用历史参数：Kp={kp:.4f}, Ki={ki:.4f}, Kd={kd:.5f}")

    def _on_send_pid(self) -> None:
        if not self.transport.is_connected:
            return
        self.transport.send_line(
            cmd_pid(
                self.wheel_spin.value(),
                self.kp_spin.value(),
                self.ki_spin.value(),
                self.kd_spin.value(),
            )
        )

    def _on_reset_i(self) -> None:
        if self.transport.is_connected:
            self.transport.send_line(cmd_reset_i(self.wheel_spin.value()))

    def _send_mode(self, mode: str) -> None:
        if self.transport.is_connected:
            self.transport.send_line(cmd_mode(mode))

    def _on_send_target(self) -> None:
        if not self.transport.is_connected:
            return
        wid = self.wheel_spin.value()
        self.transport.send_line(cmd_mode("CLOSED"))
        self.transport.send_line(cmd_target(wid, self.manual_target_spin.value()))

    def _send_quick_target(self, speed: float) -> None:
        self.manual_target_spin.setValue(float(speed))
        self._on_send_target()

    def _on_send_pwm(self) -> None:
        if not self.transport.is_connected:
            return
        wid = self.wheel_spin.value()
        self.transport.send_line(cmd_mode("OPEN"))
        self.transport.send_line(cmd_pwm(wid, self.manual_pwm_spin.value()))

    def _on_telemetry(self, frame: TelemetryFrame) -> None:
        self._telemetry_history.append(frame)
        self._rx_count_window += 1

        if frame.wheel != self.wheel_spin.value():
            return

        if self._t0_ms is None:
            self._t0_ms = frame.ts_ms
        t_sec = (frame.ts_ms - self._t0_ms) / 1000.0
        if t_sec < 0:
            self._t0_ms = frame.ts_ms
            t_sec = 0.0

        self.speed_plot.append_point("target", t_sec, frame.target)
        self.speed_plot.append_point("actual", t_sec, frame.actual)
        self.effort_plot.append_point("pwm", t_sec, frame.pwm)
        self.effort_plot.append_point("i_term", t_sec, frame.i_term)
        if frame.p_term is not None:
            self.effort_plot.append_point("p_term", t_sec, frame.p_term)
        if frame.d_term is not None:
            self.effort_plot.append_point("d_term", t_sec, frame.d_term)

        self.card_actual.value_label.setText(f"{frame.actual:.1f}")  # type: ignore[attr-defined]
        self.card_target.value_label.setText(f"{frame.target:.1f}")  # type: ignore[attr-defined]

    def _on_plot_tick(self) -> None:
        self.speed_plot.update()
        self.effort_plot.update()
        now = time.perf_counter()
        elapsed = now - self._last_fps_time
        if elapsed >= 0.5:
            hz = self._rx_count_window / elapsed
            self.card_hz.value_label.setText(f"{hz:.0f} Hz")  # type: ignore[attr-defined]
            self._rx_count_window = 0
            self._last_fps_time = now

    def _on_raw_rx(self, text: str) -> None:
        if text.startswith("DATA,") and not self.show_data_log_chk.isChecked():
            return
        self._append_log(f"RX < {text}")

    def _on_raw_tx(self, text: str) -> None:
        self._append_log(f"TX > {text}")

    def _on_err_frame(self, err: ErrFrame) -> None:
        self._append_log(f"[MCU ERR] {err.reason}")

    def _append_log(self, line: str) -> None:
        self.log_text.appendPlainText(line)

    def _on_window_changed(self) -> None:
        text = self.win_combo.currentText().split()[0]
        sec = float(text)
        self.speed_plot.set_window_seconds(sec)
        self.effort_plot.set_window_seconds(sec)

    def _on_pause_plot(self, paused: bool) -> None:
        self.speed_plot.set_paused(paused)
        self.effort_plot.set_paused(paused)
        self.pause_plot_btn.setText("继续波形" if paused else "暂停波形")

    def _on_clear_plot(self) -> None:
        self.speed_plot.clear()
        self.effort_plot.clear()
        self._telemetry_history.clear()
        self._t0_ms = None

    def _on_toggle_pd(self, checked: bool) -> None:
        self.effort_plot.set_channel_visible("p_term", checked)
        self.effort_plot.set_channel_visible("d_term", checked)

    def _on_export_csv(self) -> None:
        if not self._telemetry_history:
            QMessageBox.information(self, "无数据", "当前没有可导出的遥测数据。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出遥测 CSV", "telemetry.csv", "CSV Files (*.csv)")
        if path:
            export_telemetry_csv(path, list(self._telemetry_history))
            self.statusBar().showMessage(f"已导出遥测数据: {path}")

    def _on_export_report(self) -> None:
        if not self.tuner.trials:
            QMessageBox.information(self, "无调参记录", "请先执行至少一次自动调参后再导出报告。")
            return
        folder = QFileDialog.getExistingDirectory(self, "选择调参报告保存目录")
        if folder:
            out_dir = Path(folder)
            ts = time.strftime("%Y%m%d_%H%M%S")
            json_path = export_tuning_report_json(
                out_dir / f"pid_report_{ts}.json",
                self._last_config,
                self.tuner.last_model,
                self.tuner.trials,
                self.tuner.best_trial,
            )
            png_path = export_tuning_report_png(
                out_dir / f"pid_report_{ts}.png",
                self.tuner.trials,
                self.tuner.best_trial,
            )
            self.statusBar().showMessage(f"已导出报告: {json_path.name}, {png_path.name}")
            QMessageBox.information(
                self,
                "导出成功",
                f"已生成调参报告：\n- {json_path}\n- {png_path}",
            )

    def closeEvent(self, event) -> None:
        if self.tuner.is_running:
            self.tuner.stop(emergency=True)
            self.tuner.join(timeout=1.0)
        self.transport.disconnect()
        super().closeEvent(event)
