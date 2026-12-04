import struct
from pathlib import Path

blob = Path('gb18030_l1_font.bin').read_bytes()
version, cand, glyphs, index_off, data_off, base_count = struct.unpack_from('<IIIIII', blob, 8)
stride = struct.unpack_from('<I', blob, 60)[0] if version >= 2 else 6
new_keys = {blob[index_off+n*stride:index_off+n*stride+4].rstrip(b'\x00') for n in range(glyphs)}
print(f'new font: glyphs={glyphs} keys={len(new_keys)}')

stock = Path('stock_font.bin').read_bytes()
slots = set()
for b in range(0x21, 0x7F): slots.add(bytes([b]))
for b in range(0xA1, 0xF8):
    for c in range(0xA1, 0xFF): slots.add(bytes([b, c]))

covered = slots & new_keys
missing = sorted(slots - new_keys)
print(f'stock slots={len(slots)} covered={len(covered)} missing={len(missing)}')
if missing:
    print('missing:', ' '.join(k.hex() for k in missing))
    for k in missing:
        try:
            print(f'  {k.hex()} -> U+{ord(k.decode("gb18030")):04X}')
        except Exception:
            print(f'  {k.hex()} -> undecodable')
