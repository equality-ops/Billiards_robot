"""Check produced HEX checksums, DFU CRC, flash address and payload against BIN."""
from pathlib import Path
import struct,zlib,hashlib,subprocess,tempfile,sys
r=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
bin_data=(r/'firmware.bin').read_bytes()
image={};base=0;eof=False
for line in (r/'firmware.hex').read_text().splitlines():
    assert line.startswith(':')
    rec=bytes.fromhex(line[1:]);assert sum(rec)%256==0
    n=rec[0];assert len(rec)==n+5
    addr=int.from_bytes(rec[1:3],'big');kind=rec[3];data=rec[4:-1]
    if kind==0:
        for i,v in enumerate(data):
            assert base+addr+i not in image
            image[base+addr+i]=v
    elif kind==4:base=int.from_bytes(data,'big')<<16
    elif kind==2:base=int.from_bytes(data,'big')<<4
    elif kind==1:eof=True
assert eof and min(image)==0x08000000
assert max(image)-min(image)+1==len(bin_data)
assert bytes(image.get(0x08000000+i,0xff) for i in range(len(bin_data)))==bin_data
print('PASS: Intel HEX checksums and payload match BIN at 0x08000000')
dfu=(r/'firmware.dfu').read_bytes()
sig,version,size,targets=struct.unpack_from('<5sBIB',dfu)
assert sig==b'DfuSe' and version==1 and targets==1 and size==len(dfu)-16
sig,alt,named,name,tsize,elements=struct.unpack_from('<6sBI255sII',dfu,11)
assert sig==b'Target' and alt==0 and elements==1
addr,n=struct.unpack_from('<II',dfu,285)
assert addr==0x08000000 and tsize==n+8
payload=dfu[293:293+n]
assert payload[:len(bin_data)]==bin_data
assert len(payload)-len(bin_data)<8 and all(x==0 for x in payload[len(bin_data):])
assert (zlib.crc32(dfu[:-4])^0xffffffff)==struct.unpack_from('<I',dfu,len(dfu)-4)[0]
print('PASS: DFU CRC, target address and payload match BIN (plus alignment padding)')
with tempfile.TemporaryDirectory() as d:
    out=Path(d)/'elf.bin'
    subprocess.run(['arm-none-eabi-objcopy','-O','binary',str(r/'firmware.elf'),str(out)],check=True)
    assert out.read_bytes()==bin_data
print('PASS: ELF objcopy binary matches BIN exactly')
for line in (r/'FIRMWARE_SHA256SUMS.txt').read_text().splitlines():
    digest,name=line.split('  ',1)
    assert hashlib.sha256((r/name).read_bytes()).hexdigest()==digest
print('PASS: all five firmware SHA256 values')