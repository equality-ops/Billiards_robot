#!/usr/bin/env bash
set -euo pipefail
SRC="$HOME/src/micropython"
PORT="$SRC/ports/stm32"
BOARD="WEACTSTUDIO_MINI_STM32H743"
BUILD="$PORT/build-$BOARD"
RELEASE="/mnt/d/Users/billiards_robot/firmware-V7.0"
cd "$PORT"
make BOARD="$BOARD" clean
make BOARD="$BOARD" -j2
cp -f "$BUILD/firmware.bin" "$RELEASE/"
cp -f "$BUILD/firmware.hex" "$RELEASE/"
cp -f "$BUILD/firmware.dfu" "$RELEASE/"
cp -f "$BUILD/firmware.elf" "$RELEASE/"
cp -f "$BUILD/firmware.map" "$RELEASE/"
cd "$RELEASE"
sha256sum firmware.bin firmware.hex firmware.dfu firmware.elf firmware.map > FIRMWARE_SHA256SUMS.txt
echo "固件已保存到：$RELEASE"
ls -lh firmware.bin firmware.hex firmware.dfu firmware.elf firmware.map