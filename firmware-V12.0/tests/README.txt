V12 tests
=========

check_source.py performs static text, pin-AF, source-hash, examples and packaging checks.
test_protocol_reference.py retains V11 wireless protocol reference tests.
test_tof_reference.py checks TCA channel masks and documented timing argument boundaries.

These tests do not compile C, flash the board, access I2C, switch a physical TCA9548A, or read a VL53L4CD.
