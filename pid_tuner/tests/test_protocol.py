"""Unit tests for ASCII UART protocol encoding and decoding."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
    parse_line,
)


class TestProtocol(unittest.TestCase):
    def test_parse_standard_data_frame(self) -> None:
        frame = parse_line("DATA,1250,0,100.5,96.25,2400.0,1850.5\r\n", pc_time=1.23)
        self.assertIsInstance(frame, TelemetryFrame)
        assert isinstance(frame, TelemetryFrame)
        self.assertEqual(frame.ts_ms, 1250)
        self.assertEqual(frame.wheel, 0)
        self.assertAlmostEqual(frame.target, 100.5)
        self.assertAlmostEqual(frame.actual, 96.25)
        self.assertAlmostEqual(frame.pwm, 2400.0)
        self.assertAlmostEqual(frame.i_term, 1850.5)
        self.assertIsNone(frame.p_term)
        self.assertIsNone(frame.d_term)
        self.assertAlmostEqual(frame.pc_time, 1.23)

    def test_parse_extended_data_frame_with_pd(self) -> None:
        frame = parse_line("DATA,2000,2,-80.0,-78.5,-1900.0,-1700.0,-150.0,-50.0\n")
        self.assertIsInstance(frame, TelemetryFrame)
        assert isinstance(frame, TelemetryFrame)
        self.assertEqual(frame.wheel, 2)
        self.assertAlmostEqual(frame.p_term or 0.0, -150.0)
        self.assertAlmostEqual(frame.d_term or 0.0, -50.0)

    def test_parse_ack_err_and_ignore_noise(self) -> None:
        ack = parse_line("ACK,PID,0\n")
        self.assertIsInstance(ack, AckFrame)
        self.assertEqual(ack.cmd, "PID,0")

        err = parse_line("ERR,OVERCURRENT\n")
        self.assertIsInstance(err, ErrFrame)
        self.assertEqual(err.reason, "OVERCURRENT")

        self.assertIsNone(parse_line("Hello from STM32H743 UART2\r\n"))
        self.assertIsNone(parse_line("DATA,bad,line"))
        self.assertIsNone(parse_line("   "))

    def test_command_encoders(self) -> None:
        self.assertEqual(cmd_wheel(1), "WHEEL,1\n")
        self.assertEqual(cmd_mode("closed"), "MODE,CLOSED\n")
        self.assertEqual(cmd_pid(0, 12.5, 40.0, 0.125), "PID,0,12.500000,40.000000,0.125000\n")
        self.assertEqual(cmd_target(0, 100.0), "TARGET,0,100.0000\n")
        self.assertEqual(cmd_pwm(0, 2500), "PWM,0,2500.00\n")
        self.assertEqual(cmd_reset_i(0), "RESET_I,0\n")
        self.assertEqual(cmd_stop(), "STOP\n")
        with self.assertRaises(ValueError):
            cmd_mode("INVALID")


if __name__ == "__main__":
    unittest.main()
