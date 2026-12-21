from pathlib import Path
import hashlib, difflib
r=Path('/mnt/d/Users/billiards_robot')
old=r/'firmware-V13.0/source'; new=r/'firmware-V14.0/source'; live=Path('/home/ku/src/micropython')
files=sorted(p for p in new.rglob('*') if p.is_file())
changed=[p.relative_to(new) for p in files if p.read_bytes()!=(old/p.relative_to(new)).read_bytes()]
for p in changed:
    assert (live/p).read_bytes()==(old/p).read_bytes(), f'User edit detected in {p}; stop'
patch=[]
for p in changed:
    patch.extend(difflib.unified_diff((old/p).read_text().splitlines(True),(new/p).read_text().splitlines(True),fromfile='a/'+p.as_posix(),tofile='b/'+p.as_posix()))
    (live/p).write_bytes((new/p).read_bytes())
    print('Applied scoped change:',p)
(r/'firmware-V14.0/SOURCE_CHANGES.patch').write_text(''.join(patch))
(r/'firmware-V14.0/SOURCE_SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.relative_to(new).as_posix()+'\n' for p in files))
assert len(files)==25
