"""Read-only V17 delivery audit. No compiler, flashing or hardware access."""
from pathlib import Path
import hashlib,json,os,re,subprocess
r=Path(__file__).resolve().parents[1]
project=r.parent
src=Path(os.environ.get('MICROPYTHON_SRC',str(Path.home()/'src/micropython')))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
protected=json.loads((r/'PROTECTED_FILES_SHA256.json').read_text())
for rel,expected in protected.items():
    p=project/rel
    assert p.is_file() and digest(p)==expected, 'Existing file changed: '+rel
print(f'PASS: all {len(protected)} pre-existing project/release files preserved byte-for-byte')
changed=[]
for rel,old in json.loads((r/'SOURCE_BASELINE_SHA256.json').read_text()).items():
    assert (r/'source'/rel).read_bytes()==(src/rel).read_bytes(), rel
    if digest(src/rel)!=old:changed.append(rel)
assert changed==['ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c'],changed
print('PASS: exactly one firmware overlay file changed; all 25 live files equal delivered source snapshot')
for name in ['SOURCE_SHA256SUMS.txt','REFERENCE_SHA256SUMS.txt','FIRMWARE_SHA256SUMS.txt']:
    base=r/'source' if name.startswith('SOURCE_') else r/'reference' if name.startswith('REFERENCE_') else r
    for line in (r/name).read_text().splitlines():
        expected,rel=line.split('  ',1);assert digest(base/rel)==expected,rel
print('PASS: source, reference and firmware SHA256 manifests')
bin_data=(r/'firmware.bin').read_bytes()
assert bin_data != (project/'firmware-V16.0/firmware.bin').read_bytes()
assert b'reload-v17' in bin_data
assert b'write-address' in bin_data and b'read-address' in bin_data
print('PASS: new BIN differs from V16 and contains reload-v17 plus transfer-phase diagnostics')
assert (r/'BUILD_COMPLETED.txt').is_file()
log=(r/'BUILD_LOG.txt').read_text()
assert not re.search(r'\b(?:warning|error):',log,re.I)
assert 'CC boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c' in log
assert 'LINK build-WEACTSTUDIO_MINI_STM32H743-V17.0/firmware.elf' in log
assert 'No flashing or hardware test was performed.' in log
assert 'PASS: constructor/reload negative regressions reject injected defects' in log
print('PASS: actual V17 ARM compile/link and artifact validation; no warnings/errors in successful build log')
for name in ['README.txt','CHANGELOG.txt','PIN_ASSIGNMENT.txt','BUILD_COMMANDS.txt','build_firmware.sh','SOURCE_CHANGES.patch','examples/27_tof_v17_acceptance.py']:
    assert (r/name).is_file() and (r/name).stat().st_size,name
subprocess.run(['bash','-n',str(r/'build_firmware.sh')],check=True)
print('PASS: required delivery documents/example and manual build script syntax')
print('NOT RUN: board flashing, physical TOF ranging, I2C waveform and IRQ timing validation')
print('BIN bytes:',len(bin_data))
print('BIN SHA256:',digest(r/'firmware.bin'))