#!/usr/bin/env bash
# Rebuild firmware-V14.0 from the validated source state.  This script does not
# delete another build directory, does not flash hardware, and uses a V14-specific build dir.
set -euo pipefail

SRC="$HOME/src/micropython"
OUT="/mnt/d/Users/billiards_robot/firmware-V14.0"
BOARD="WEACTSTUDIO_MINI_STM32H743"
BUILD="build-WEACTSTUDIO_MINI_STM32H743-V14.0"
EXPECTED_HEAD="52b5fbcb4b7961356c83ba0c533ee42acdfa0169"

cd "$SRC"
actual_head=$(git rev-parse HEAD)
if [[ "$actual_head" != "$EXPECTED_HEAD" ]]; then
    echo "MicroPython HEAD mismatch: expected $EXPECTED_HEAD, got $actual_head" >&2
    exit 1
fi

sha256sum -c "$OUT/SOURCE_SHA256SUMS.txt"
while read -r expected dep; do
    [[ -n "${expected:-}" ]] || continue
    dep=${dep%$'\r'}
    actual=$(git -C "$dep" rev-parse HEAD)
    if [[ "$actual" != "$expected" ]]; then
        echo "Dependency revision mismatch: $dep" >&2
        echo "expected $expected, got $actual" >&2
        exit 1
    fi
done < "$OUT/DEPENDENCIES.txt"

cd "$SRC/ports/stm32"
make BOARD="$BOARD" BUILD="$BUILD" -j2
for ext in bin hex dfu elf map; do
    test -s "$BUILD/firmware.$ext"
done
for ext in bin hex dfu elf map; do
    cp -- "$BUILD/firmware.$ext" "$OUT/firmware.$ext"
done

cd "$OUT"
sha256sum firmware.bin firmware.hex firmware.dfu firmware.elf firmware.map > FIRMWARE_SHA256SUMS.txt
printf 'V14 build completed at %s\n' "$(date -Iseconds)" > BUILD_COMPLETED.txt
printf 'Firmware saved to %s\nNo flashing or hardware test was performed.\n' "$OUT"