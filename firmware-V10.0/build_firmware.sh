#!/usr/bin/env bash
# Source delivery only: the assistant has NOT run this V10 build script.
set -euo pipefail
SRC="$HOME/src/micropython"
OUT="/mnt/d/Users/billiards_robot/firmware-V10.0"
BOARD="WEACTSTUDIO_MINI_STM32H743"
BUILD="build-WEACTSTUDIO_MINI_STM32H743-V10.0"
EXPECTED_HEAD="52b5fbcb4b7961356c83ba0c533ee42acdfa0169"

cd "$SRC"
if [[ "$(git rev-parse HEAD)" != "$EXPECTED_HEAD" ]]; then
    echo "Base revision differs from V10 snapshot; do not label this build V10." >&2
    exit 1
fi
sha256sum -c "$OUT/SOURCE_SHA256SUMS.txt"
while read -r expected dep; do
    actual=$(git -C "$dep" rev-parse HEAD)
    if [[ "$actual" != "$expected" ]]; then
        echo "Dependency revision mismatch: $dep" >&2
        exit 1
    fi
done < "$OUT/DEPENDENCIES.txt"

cd ports/stm32
make BOARD="$BOARD" BUILD="$BUILD" clean
make BOARD="$BOARD" BUILD="$BUILD" -j2
for ext in bin hex dfu elf map; do
    test -s "$BUILD/firmware.$ext"
done
for ext in bin hex dfu elf map; do
    cp -- "$BUILD/firmware.$ext" "$OUT/firmware.$ext"
done
cd "$OUT"
sha256sum firmware.bin firmware.hex firmware.dfu firmware.elf firmware.map > FIRMWARE_SHA256SUMS.txt
printf 'V10 build completed at %s\n' "$(date -Iseconds)" > BUILD_COMPLETED.txt
printf 'Firmware saved to %s\nNo hardware test or flashing was performed.\n' "$OUT"
