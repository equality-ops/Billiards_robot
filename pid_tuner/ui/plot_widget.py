"""High-FPS custom QPainter multi-channel real-time oscilloscope widget."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


@dataclass
class ChannelSeries:
    name: str
    color: QColor
    dashed: bool = False
    visible: bool = True
    times: Deque[float] = field(default_factory=lambda: deque(maxlen=4000))
    values: Deque[float] = field(default_factory=lambda: deque(maxlen=4000))


class RealTimeOscilloscope(QWidget):
    """Lightweight, smooth real-time multi-channel waveform canvas."""

    def __init__(self, title: str, y_label: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.title = title
        self.y_label = y_label
        self.window_seconds = 10.0
        self.paused = False
        self.channels: Dict[str, ChannelSeries] = {}
        self._channel_order: List[str] = []
        self._hover_pos: Optional[QPointF] = None

        self.setMinimumHeight(180)
        self.setMouseTracking(True)

    def add_channel(
        self,
        key: str,
        name: str,
        color_hex: str,
        dashed: bool = False,
        visible: bool = True,
    ) -> None:
        self.channels[key] = ChannelSeries(
            name=name,
            color=QColor(color_hex),
            dashed=dashed,
            visible=visible,
        )
        if key not in self._channel_order:
            self._channel_order.append(key)

    def set_channel_visible(self, key: str, visible: bool) -> None:
        if key in self.channels:
            self.channels[key].visible = visible
            self.update()

    def set_window_seconds(self, seconds: float) -> None:
        self.window_seconds = max(1.0, float(seconds))
        self.update()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused

    def append_point(self, key: str, t_sec: float, value: float) -> None:
        if self.paused or key not in self.channels:
            return
        ch = self.channels[key]
        ch.times.append(t_sec)
        ch.values.append(value)

    def clear(self) -> None:
        for ch in self.channels.values():
            ch.times.clear()
            ch.values.clear()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._hover_pos = event.position()
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover_pos = None
        self.update()
        super().leaveEvent(event)

    def _compute_bounds(self) -> Tuple[float, float, float, float]:
        t_max = None
        for key in self._channel_order:
            ch = self.channels[key]
            if ch.visible and ch.times:
                cand = ch.times[-1]
                if t_max is None or cand > t_max:
                    t_max = cand
        if t_max is None:
            return 0.0, self.window_seconds, -10.0, 10.0

        t_min = max(0.0, t_max - self.window_seconds)
        if t_max - t_min < self.window_seconds:
            t_max = t_min + self.window_seconds

        y_min = float("inf")
        y_max = float("-inf")
        for key in self._channel_order:
            ch = self.channels[key]
            if not ch.visible or not ch.times:
                continue
            for t, v in zip(ch.times, ch.values):
                if t >= t_min:
                    if v < y_min:
                        y_min = v
                    if v > y_max:
                        y_max = v

        if y_min == float("inf") or y_max == float("-inf"):
            return t_min, t_max, -10.0, 10.0

        span = y_max - y_min
        if span < 1e-3:
            pad = max(abs(y_max) * 0.2, 5.0)
        else:
            pad = span * 0.14
        return t_min, t_max, y_min - pad, y_max + pad

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = self.rect()
        painter.fillRect(rect, QColor("#131720"))

        margin_l, margin_r, margin_t, margin_b = 62, 16, 30, 26
        plot_rect = QRectF(
            margin_l,
            margin_t,
            max(10, rect.width() - margin_l - margin_r),
            max(10, rect.height() - margin_t - margin_b),
        )

        # Plot frame
        painter.setPen(QPen(QColor("#2a3242"), 1))
        painter.drawRect(plot_rect)

        t_min, t_max, y_min, y_max = self._compute_bounds()
        t_span = max(t_max - t_min, 1e-6)
        y_span = max(y_max - y_min, 1e-6)

        # Grid & labels
        grid_pen = QPen(QColor("#202736"), 1, Qt.PenStyle.DotLine)
        text_font = QFont("Consolas", 8)
        painter.setFont(text_font)

        num_y = 4
        for i in range(num_y + 1):
            frac = i / num_y
            y_px = plot_rect.bottom() - frac * plot_rect.height()
            y_val = y_min + frac * y_span
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(plot_rect.left(), y_px), QPointF(plot_rect.right(), y_px))
            painter.setPen(QColor("#8c96a8"))
            painter.drawText(
                QRectF(4, y_px - 8, margin_l - 10, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"{y_val:.1f}",
            )

        num_x = 5
        for i in range(num_x + 1):
            frac = i / num_x
            x_px = plot_rect.left() + frac * plot_rect.width()
            t_val = t_min + frac * t_span
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(x_px, plot_rect.top()), QPointF(x_px, plot_rect.bottom()))
            painter.setPen(QColor("#8c96a8"))
            painter.drawText(
                QRectF(x_px - 28, plot_rect.bottom() + 4, 56, 18),
                Qt.AlignmentFlag.AlignCenter,
                f"{t_val:.1f}s",
            )

        # Zero line if within range
        if y_min < 0.0 < y_max:
            y0_px = plot_rect.bottom() - ((0.0 - y_min) / y_span) * plot_rect.height()
            painter.setPen(QPen(QColor("#3c475c"), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(plot_rect.left(), y0_px), QPointF(plot_rect.right(), y0_px))

        # Title & legend
        title_font = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        painter.setFont(title_font)
        painter.setPen(QColor("#dce3f0"))
        painter.drawText(QRectF(margin_l, 4, 240, 22), Qt.AlignmentFlag.AlignVCenter, self.title)

        legend_font = QFont("Microsoft YaHei UI", 8)
        painter.setFont(legend_font)
        lx = rect.width() - margin_r
        for key in reversed(self._channel_order):
            ch = self.channels[key]
            if not ch.visible:
                continue
            label = ch.name
            w_text = painter.fontMetrics().horizontalAdvance(label) + 22
            lx -= w_text
            if lx < margin_l + 140:
                break
            pen = QPen(ch.color, 2, Qt.PenStyle.DashLine if ch.dashed else Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(lx, 15), QPointF(lx + 14, 15))
            painter.setPen(QColor("#c4cde0"))
            painter.drawText(QRectF(lx + 18, 4, w_text - 18, 22), Qt.AlignmentFlag.AlignVCenter, label)

        # Clip to plot region for waveforms
        painter.save()
        painter.setClipRect(plot_rect)

        for key in self._channel_order:
            ch = self.channels[key]
            if not ch.visible or len(ch.times) < 2:
                continue
            path = QPainterPath()
            started = False
            for t, v in zip(ch.times, ch.values):
                if t < t_min - 0.1:
                    continue
                x_px = plot_rect.left() + ((t - t_min) / t_span) * plot_rect.width()
                y_px = plot_rect.bottom() - ((v - y_min) / y_span) * plot_rect.height()
                if not started:
                    path.moveTo(x_px, y_px)
                    started = True
                else:
                    path.lineTo(x_px, y_px)
            if started:
                style = Qt.PenStyle.DashLine if ch.dashed else Qt.PenStyle.SolidLine
                painter.setPen(QPen(ch.color, 2.0, style))
                painter.drawPath(path)

        # Crosshair readout
        if self._hover_pos is not None and plot_rect.contains(self._hover_pos):
            hx = self._hover_pos.x()
            hy = self._hover_pos.y()
            painter.setPen(QPen(QColor("#5f6f8a"), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(hx, plot_rect.top()), QPointF(hx, plot_rect.bottom()))
            painter.drawLine(QPointF(plot_rect.left(), hy), QPointF(plot_rect.right(), hy))

            ht = t_min + ((hx - plot_rect.left()) / plot_rect.width()) * t_span
            hv = y_min + ((plot_rect.bottom() - hy) / plot_rect.height()) * y_span
            readout = f"t={ht:.2f}s  y={hv:.2f}"
            painter.setFont(text_font)
            tw = painter.fontMetrics().horizontalAdvance(readout) + 12
            bx = min(hx + 8, plot_rect.right() - tw - 4)
            by = max(hy - 24, plot_rect.top() + 4)
            painter.fillRect(QRectF(bx, by, tw, 20), QColor(20, 24, 34, 220))
            painter.setPen(QColor("#e6edf7"))
            painter.drawText(QRectF(bx + 6, by, tw - 6, 20), Qt.AlignmentFlag.AlignVCenter, readout)

        painter.restore()
