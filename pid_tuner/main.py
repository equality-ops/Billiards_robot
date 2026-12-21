"""Entry point for the PC-side Wheel Speed PID Auto-Tuner."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure pid_tuner directory is on sys.path regardless of CWD
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from PySide6.QtWidgets import QApplication
from ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Wheel Speed PID Auto-Tuner")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
