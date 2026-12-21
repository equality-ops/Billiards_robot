from pathlib import Path
import hashlib,difflib
r=Path('/mnt/d/Users/billiards_robot/firmware-V15.0')
rel='ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c'
p=r/'source'/rel
s=p.read_text(); a='ARG_start, ARG_freq, ARG_direct };'; assert a in s
s=s.replace(a,'ARG_start, ARG_direct, ARG_freq };'); p.write_text(s)
# Validate the positional relationship between enums and mp_arg_t arrays.
p=r/'tests/check_source.py'; s=p.read_text(); s+='''
for enum_block, array_block in re.findall(r'enum \\{([^}]+)\\};\\s*static const mp_arg_t allowed\\[\\] = \\{(.*?)\\n    \\};', tof, re.S):
    enum_names = re.findall(r'ARG_(\\w+)', enum_block)
    array_names = re.findall(r'\\{MP_QSTR_(\\w+),', array_block)
    assert enum_names == array_names, (enum_names, array_names)
print("PASS: TOF/TCA argument enum ordering matches runtime argument table")
'''; p.write_text(s)
files=sorted(p for p in (r/'source').rglob('*') if p.is_file())
(r/'SOURCE_SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(r/'source').as_posix()+'\n' for p in files))
old=(r.parent/'firmware-V14.0/source'/rel).read_text(); new=(r/'source'/rel).read_text()
(r/'SOURCE_CHANGES.patch').write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+rel,tofile='b/'+rel)))
