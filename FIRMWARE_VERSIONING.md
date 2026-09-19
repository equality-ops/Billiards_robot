# Firmware output version rule

Project firmware output root:

```text
D:\Users\billiards_robot
```

Completed firmware builds:

```text
D:\Users\billiards_robot\firmware-V1.0
D:\Users\billiards_robot\firmware-V2.0
D:\Users\billiards_robot\firmware-V3.0
D:\Users\billiards_robot\firmware-V4.0
D:\Users\billiards_robot\firmware-V5.0
```

The next requested firmware build must use:

```text
D:\Users\billiards_robot\firmware-V6.0
```

Continue with firmware-V7.0, firmware-V8.0, and so on. Never overwrite an earlier version directory.
Each version must contain firmware.bin, firmware.hex, firmware.dfu, firmware.elf, and firmware.map.
Also include build information, source snapshot, pin assignment, examples, the complete pin-mux reference, and SHA-256 hashes when practical.
