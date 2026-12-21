"""Python reference-model tests, NOT tests running the C driver or UART hardware."""
import math
import struct
import unittest


def scope(values):
    if not 1 <= len(values) <= 8:
        raise ValueError("channels")
    frame = bytearray([0xAA, 0x10 | len(values), 0, 4 + 4 * len(values)])
    for value in values:
        frame.extend(struct.pack("<f", value))
    frame[2] = sum(frame) & 255
    return bytes(frame)


def parameter(channel, value):
    frame = bytearray([0x55, 0x20, channel, 0]) + struct.pack("<f", value)
    frame[3] = sum(frame) & 255
    return bytes(frame)


class Parser:
    def __init__(self):
        self.frame = bytearray()
        self.values = [0.0] * 8
        self.flags = [0] * 8

    def feed(self, data):
        for byte in data:
            self.frame.append(byte)
            while self.frame:
                f = self.frame
                if f[0] != 0x55 or (len(f) >= 2 and f[1] != 0x20) or (len(f) >= 3 and not 1 <= f[2] <= 8):
                    del f[0]
                    continue
                if len(f) < 8:
                    break
                if (sum(f[:3]) + sum(f[4:])) & 255 == f[3]:
                    index = f[2] - 1
                    self.values[index] = struct.unpack("<f", f[4:8])[0]
                    self.flags[index] = 1
                    f.clear()
                    break
                del f[0]
            assert len(self.frame) < 8

    def analysis_flags(self):
        flags = self.flags[:]
        self.flags = [0] * 8
        return flags


class ProtocolReferenceTests(unittest.TestCase):
    def test_golden_scope_frame(self):
        self.assertEqual(scope([1.0]), bytes.fromhex("aa 11 82 08 00 00 80 3f"))
        self.assertEqual(scope([1.0, -2.0]), bytes.fromhex("aa 12 47 0c 00 00 80 3f 00 00 00 c0"))

    def test_golden_parameter(self):
        self.assertEqual(parameter(1, 1.0), bytes.fromhex("55 20 01 35 00 00 80 3f"))

    def test_split_frame(self):
        for cut in range(9):
            p = Parser()
            frame = parameter(8, -2.5)
            p.feed(frame[:cut])
            p.feed(frame[cut:])
            self.assertEqual(p.values[7], -2.5)
            self.assertEqual(p.analysis_flags(), [0] * 7 + [1])
            self.assertEqual(p.analysis_flags(), [0] * 8)

    def test_noise_corruption_resync(self):
        p = Parser()
        bad = bytearray(parameter(4, 8.0))
        bad[3] ^= 1
        p.feed(b"\xff\x00\x55\x20\x00" + bad + b"\x55\x20\x55" + parameter(3, 7.0))
        self.assertEqual(p.values[2], 7.0)
        self.assertEqual(p.flags, [0, 0, 1, 0, 0, 0, 0, 0])

    def test_eight_channels_latest_wins(self):
        p = Parser()
        for channel in range(1, 9):
            p.feed(parameter(channel, channel / 2))
        p.feed(parameter(1, -99.0))
        self.assertEqual(p.values, [-99.0] + [c / 2 for c in range(2, 9)])
        self.assertEqual(p.flags, [1] * 8)

    def test_invalid_channel(self):
        p = Parser()
        p.feed(parameter(0, 3.0) + parameter(9, 3.0))
        self.assertEqual(p.flags, [0] * 8)
        self.assertEqual(len(scope(range(8))), 36)
        with self.assertRaises(ValueError):
            scope([])
        with self.assertRaises(ValueError):
            scope(range(9))

    def test_float_payload_can_contain_header(self):
        p = Parser()
        raw = bytes.fromhex("55 20 01 3f")
        value = struct.unpack("<f", raw)[0]
        self.assertTrue(math.isfinite(value))
        p.feed(parameter(2, value))
        self.assertEqual(p.values[1], value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
