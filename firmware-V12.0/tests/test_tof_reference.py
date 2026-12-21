"""Reference-only tests for TCA channel masks and documented DL1X arguments."""
import unittest


def tca_mask(channel):
    if not 0 <= channel <= 7:
        raise ValueError("channel")
    return 1 << channel


def validate_timing(timing_budget, inter_measurement):
    if not 10 <= timing_budget <= 200:
        raise ValueError("timing")
    if not 0 <= inter_measurement <= 65535:
        raise ValueError("inter")
    if inter_measurement and inter_measurement < timing_budget:
        raise ValueError("inter < timing")
    return True


class TofReferenceTests(unittest.TestCase):
    def test_tca_channel_masks(self):
        self.assertEqual([tca_mask(i) for i in range(8)], [1, 2, 4, 8, 16, 32, 64, 128])

    def test_invalid_channel(self):
        with self.assertRaises(ValueError):
            tca_mask(-1)
        with self.assertRaises(ValueError):
            tca_mask(8)

    def test_timing_ranges(self):
        self.assertTrue(validate_timing(10, 0))
        self.assertTrue(validate_timing(20, 20))
        self.assertTrue(validate_timing(200, 65535))
        for args in [(9, 0), (201, 0), (20, -1), (20, 19), (20, 65536)]:
            with self.assertRaises(ValueError):
                validate_timing(*args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
