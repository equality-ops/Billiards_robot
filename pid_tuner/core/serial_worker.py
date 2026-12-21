"""Non-blocking UART and virtual-simulator transport layer."""

from __future__ import annotations

from queue import Empty, Queue
import threading
import time
from typing import Callable, List, Optional

import serial
from serial.tools import list_ports

from .motor_sim import VirtualCarSimulator
from .protocol import AckFrame, ErrFrame, TelemetryFrame, parse_line


def list_serial_ports() -> List[str]:
    """Return available serial port device names on the host."""
    return [p.device for p in list_ports.comports()]


class SerialTransport:
    """Thread-safe transport supporting both real UART (pyserial) and VirtualCarSimulator."""

    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._tx_queue: Queue[str] = Queue()
        self._lock = threading.Lock()
        self._connected = False
        self._is_sim = False
        self._sim: Optional[VirtualCarSimulator] = None
        self._ser: Optional[serial.Serial] = None

        self._telemetry_listeners: List[Callable[[TelemetryFrame], None]] = []
        self._raw_rx_listeners: List[Callable[[str], None]] = []
        self._raw_tx_listeners: List[Callable[[str], None]] = []
        self._ack_listeners: List[Callable[[AckFrame], None]] = []
        self._err_listeners: List[Callable[[ErrFrame], None]] = []
        self._status_listeners: List[Callable[[bool, str], None]] = []

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def is_sim(self) -> bool:
        return self._is_sim

    def add_telemetry_listener(self, cb: Callable[[TelemetryFrame], None]) -> None:
        with self._lock:
            if cb not in self._telemetry_listeners:
                self._telemetry_listeners.append(cb)

    def remove_telemetry_listener(self, cb: Callable[[TelemetryFrame], None]) -> None:
        with self._lock:
            if cb in self._telemetry_listeners:
                self._telemetry_listeners.remove(cb)

    def add_raw_rx_listener(self, cb: Callable[[str], None]) -> None:
        with self._lock:
            if cb not in self._raw_rx_listeners:
                self._raw_rx_listeners.append(cb)

    def add_raw_tx_listener(self, cb: Callable[[str], None]) -> None:
        with self._lock:
            if cb not in self._raw_tx_listeners:
                self._raw_tx_listeners.append(cb)

    def add_ack_listener(self, cb: Callable[[AckFrame], None]) -> None:
        with self._lock:
            if cb not in self._ack_listeners:
                self._ack_listeners.append(cb)

    def add_err_listener(self, cb: Callable[[ErrFrame], None]) -> None:
        with self._lock:
            if cb not in self._err_listeners:
                self._err_listeners.append(cb)

    def add_status_listener(self, cb: Callable[[bool, str], None]) -> None:
        with self._lock:
            if cb not in self._status_listeners:
                self._status_listeners.append(cb)

    def connect_serial(self, port: str, baudrate: int = 115200) -> None:
        self.disconnect()
        self._ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            timeout=0.05,
            write_timeout=0.2,
        )
        self._is_sim = False
        self._connected = True
        self._stop_event.clear()
        self._drain_tx()
        self._thread = threading.Thread(target=self._serial_loop, daemon=True, name="UARTWorker")
        self._thread.start()
        self._emit_status(True, f"已连接串口 {port} @ {baudrate}")

    def connect_simulator(
        self,
        dt_ms: int = 10,
        discretization: str = "dt_sec",
        real_time: bool = True,
        seed: int = 42,
    ) -> None:
        self.disconnect()
        self._sim = VirtualCarSimulator(dt_ms=dt_ms, discretization=discretization, seed=seed)
        self._is_sim = True
        self._connected = True
        self._stop_event.clear()
        self._drain_tx()
        self._thread = threading.Thread(
            target=self._sim_loop,
            args=(real_time,),
            daemon=True,
            name="SimWorker",
        )
        self._thread.start()
        self._emit_status(True, f"已连接离线仿真小车 (dt={dt_ms}ms, {discretization})")

    def disconnect(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

        if self._ser is not None:
            try:
                if self._ser.is_open:
                    self._ser.close()
            except Exception:
                pass
            self._ser = None

        self._sim = None
        was_connected = self._connected
        self._connected = False
        self._is_sim = False
        if was_connected:
            self._emit_status(False, "连接已断开")

    def send_line(self, line: str) -> None:
        if not self._connected:
            return
        if not line.endswith("\n"):
            line += "\n"
        self._tx_queue.put(line)

    def _drain_tx(self) -> None:
        while True:
            try:
                self._tx_queue.get_nowait()
            except Empty:
                break

    def _serial_loop(self) -> None:
        assert self._ser is not None
        ser = self._ser
        rx_buf = bytearray()

        try:
            while not self._stop_event.is_set():
                # Flush pending TX commands
                while True:
                    try:
                        cmd = self._tx_queue.get_nowait()
                    except Empty:
                        break
                    ser.write(cmd.encode("ascii", errors="ignore"))
                    self._emit_raw_tx(cmd.strip())

                # Read available bytes
                waiting = ser.in_waiting
                chunk = ser.read(waiting if waiting > 0 else 1)
                if chunk:
                    rx_buf.extend(chunk)
                    while b"\n" in rx_buf:
                        idx = rx_buf.index(b"\n")
                        raw_bytes = bytes(rx_buf[: idx + 1])
                        del rx_buf[: idx + 1]
                        text = raw_bytes.decode("utf-8", errors="ignore").strip()
                        if text:
                            self._handle_rx_line(text)
        except Exception as exc:
            self._connected = False
            self._emit_status(False, f"串口异常断开: {exc}")
        finally:
            # Flush any final safety commands (e.g. STOP) before closing port
            while True:
                try:
                    cmd = self._tx_queue.get_nowait()
                except Empty:
                    break
                try:
                    if ser.is_open:
                        ser.write(cmd.encode("ascii", errors="ignore"))
                        self._emit_raw_tx(cmd.strip())
                except Exception:
                    break

    def _sim_loop(self, real_time: bool) -> None:
        assert self._sim is not None
        sim = self._sim
        dt_s = sim.dt_s
        next_tick = time.perf_counter()

        while not self._stop_event.is_set():
            while True:
                try:
                    cmd = self._tx_queue.get_nowait()
                except Empty:
                    break
                self._emit_raw_tx(cmd.strip())
                resp = sim.handle_command(cmd)
                if resp:
                    self._handle_rx_line(resp.strip())

            line = sim.step().strip()
            self._handle_rx_line(line)

            if real_time:
                next_tick += dt_s
                sleep_s = next_tick - time.perf_counter()
                if sleep_s > 0:
                    time.sleep(sleep_s)
                else:
                    next_tick = time.perf_counter()
            else:
                time.sleep(0.0002)

        # Flush any final safety commands (e.g. STOP) before exiting sim loop
        while True:
            try:
                cmd = self._tx_queue.get_nowait()
            except Empty:
                break
            self._emit_raw_tx(cmd.strip())
            sim.handle_command(cmd)

    def _handle_rx_line(self, text: str) -> None:
        self._emit_raw_rx(text)
        parsed = parse_line(text)
        if isinstance(parsed, TelemetryFrame):
            with self._lock:
                listeners = list(self._telemetry_listeners)
            for cb in listeners:
                cb(parsed)
        elif isinstance(parsed, AckFrame):
            with self._lock:
                listeners = list(self._ack_listeners)
            for cb in listeners:
                cb(parsed)
        elif isinstance(parsed, ErrFrame):
            with self._lock:
                listeners = list(self._err_listeners)
            for cb in listeners:
                cb(parsed)

    def _emit_raw_rx(self, text: str) -> None:
        with self._lock:
            listeners = list(self._raw_rx_listeners)
        for cb in listeners:
            cb(text)

    def _emit_raw_tx(self, text: str) -> None:
        with self._lock:
            listeners = list(self._raw_tx_listeners)
        for cb in listeners:
            cb(text)

    def _emit_status(self, connected: bool, message: str) -> None:
        with self._lock:
            listeners = list(self._status_listeners)
        for cb in listeners:
            cb(connected, message)
