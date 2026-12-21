#!/usr/bin/env bash
# V17: checked source, isolated build, validate fresh artifacts before publishing.
set -euo pipefail
export TZ=Asia/Shanghai
OUT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SRC="${MICROPYTHON_SRC:-$HOME/src/micropython}"
export MICROPYTHON_SRC="$SRC"
BOARD="WEACTSTUDIO_MINI_STM32H743"
BUILD="build-WEACTSTUDIO_MINI_STM32H743-V17.0"
EXPECTED_HEAD="52b5fbcb4b7961356c83ba0c533ee42acdfa0169"
if [[ -f "$OUT/BUILD_COMPLETED.txt" ]]; then
    mv -- "$OUT/BUILD_COMPLETED.txt" "$OUT/BUILD_COMPLETED.previous.$(date +%Y%m%d-%H%M%S).txt"
fi
exec > >(tee "$OUT/BUILD_LOG.txt") 2>&1
printf 'V17 build attempt started: %s\nSource: %s\nOutput: %s\n' "$(date -Iseconds)" "$SRC" "$OUT"
cd "$SRC"
[[ "$(git rev-parse HEAD)" == "$EXPECTED_HEAD" ]] || { echo 'MicroPython HEAD mismatch'; exit 1; }
sha256sum -c "$OUT/SOURCE_SHA256SUMS.txt"
(cd "$OUT/source" && sha256sum -c ../SOURCE_SHA256SUMS.txt)
sha256sum -c "$OUT/REFERENCE_SHA256SUMS.txt"
(cd "$OUT/reference" && sha256sum -c ../REFERENCE_SHA256SUMS.txt)
while read -r expected dep; do
    [[ -n "${expected:-}" ]] || continue
    dep=${dep%$'\r'}
    [[ "$(git -C "$dep" rev-parse HEAD)" == "$expected" ]] || { echo "Dependency revision mismatch: $dep"; exit 1; }
    [[ -z "$(git -C "$dep" status --porcelain)" ]] || { echo "Dependency has local changes: $dep (preserved; build refused)"; exit 1; }
done < "$OUT/DEPENDENCIES.txt"
{
    printf 'Firmware: V17.0\nBoard: %s\nMCU: STM32H743VIT6\nSource: %s\nHEAD: %s\nBuild directory: %s\nStarted: %s\n' "$BOARD" "$SRC" "$EXPECTED_HEAD" "$BUILD" "$(date -Iseconds)"
    arm-none-eabi-gcc --version | head -1
    gcc --version | head -1
    python3 --version
    printf '25-file overlay, not a full MicroPython repository. No flash/hardware test.\n'
} > "$OUT/BUILD_INFO.txt"
python3 -B "$OUT/tests/check_source.py" --source-only 2>&1 | tee "$OUT/STATIC_CHECK_LOG.txt"
python3 -B "$OUT/tests/test_protocol_reference.py" 2>&1 | tee "$OUT/TEST_PROTOCOL_REFERENCE_LOG.txt"
python3 -B "$OUT/tests/test_tof_reference.py" 2>&1 | tee "$OUT/TEST_TOF_REFERENCE_LOG.txt"
python3 -B "$OUT/tests/test_ticker_c_mock.py" 2>&1 | tee "$OUT/TEST_TICKER_C_MOCK_LOG.txt"
python3 -B "$OUT/tests/test_tof_c_mock.py" 2>&1 | tee "$OUT/TEST_TOF_C_MOCK_LOG.txt"
python3 -B "$OUT/tests/test_tof_transport_c_mock.py" 2>&1 | tee "$OUT/TEST_TOF_TRANSPORT_C_MOCK_LOG.txt"
if TOF_TEST_LEGACY_ARG_ORDER=1 python3 -B "$OUT/tests/test_tof_c_mock.py" > "$OUT/TEST_ARG_ORDER_MUTATION_LOG.txt" 2>&1; then
    echo 'ERROR: constructor regression did not detect historical defect'; exit 1
fi
grep -q 'constructor unexpectedly failed: freq must be 100000 or 400000' "$OUT/TEST_ARG_ORDER_MUTATION_LOG.txt"
if TOF_TEST_BROKEN_RELOAD=1 python3 -B "$OUT/tests/test_tof_transport_c_mock.py" > "$OUT/TEST_RELOAD_MUTATION_LOG.txt" 2>&1; then
    echo 'ERROR: transport regression did not detect missing RELOAD'; exit 1
fi
grep -q 'Assertion.*I2C_CR2_RELOAD' "$OUT/TEST_RELOAD_MUTATION_LOG.txt"
echo 'PASS: constructor/reload negative regressions reject injected defects'
cd "$SRC/ports/stm32"
make BOARD="$BOARD" BUILD="$BUILD" -j2
# Refuse publication if checked inputs changed during build.
(cd "$SRC" && sha256sum -c "$OUT/SOURCE_SHA256SUMS.txt" && sha256sum -c "$OUT/REFERENCE_SHA256SUMS.txt")
for ext in bin hex dfu elf map; do test -s "$BUILD/firmware.$ext"; done
STAGE="$(mktemp -d /tmp/micropython-v17-artifacts.XXXXXX)"
# Only the five explicitly named files in this newly allocated directory are removed.
trap 'for ext in bin hex dfu elf map; do rm -f -- "$STAGE/firmware.$ext"; done; rm -f -- "$STAGE/FIRMWARE_SHA256SUMS.txt"; rmdir -- "$STAGE"' EXIT
for ext in bin hex dfu elf map; do cp -- "$BUILD/firmware.$ext" "$STAGE/firmware.$ext"; done
(cd "$STAGE" && sha256sum firmware.bin firmware.hex firmware.dfu firmware.elf firmware.map > FIRMWARE_SHA256SUMS.txt)
python3 -B "$OUT/tests/check_artifacts.py" "$STAGE" 2>&1 | tee "$OUT/ARTIFACT_CHECK_LOG.txt"
for ext in bin hex dfu elf map; do cp -- "$STAGE/firmware.$ext" "$OUT/firmware.$ext"; done
cp -- "$STAGE/FIRMWARE_SHA256SUMS.txt" "$OUT/FIRMWARE_SHA256SUMS.txt"
cd "$OUT"
sha256sum -c FIRMWARE_SHA256SUMS.txt
python3 -B tests/check_source.py 2>&1 | tee STATIC_CHECK_LOG.txt
printf 'V17 build and artifact checks completed at %s\n' "$(date -Iseconds)" > BUILD_COMPLETED.txt
printf 'Firmware saved to %s\nNo flashing or hardware test was performed.\n' "$OUT"
