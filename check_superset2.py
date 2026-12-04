import struct
from pathlib import Path

blob = Path('gb18030_l1_font.bin').read_bytes()
version, cand, glyphs, index_off, data_off, base_count = struct.unpack_from('<IIIIII', blob, 8)
stride = struct.unpack_from('<I', blob, 60)[0] if version >= 2 else 6
new_keys = {blob[index_off+n*stride:index_off+n*stride+4].rstrip(b'\x00') for n in range(glyphs)}

stock = Path('stock_font.bin').read_bytes()
slots = set()
for b in range(0x21, 0x7F): slots.add(bytes([b]))
for b in range(0xA1, 0xF8):
    for c in range(0xA1, 0xFF): slots.add(bytes([b, c]))

def has_glyph(k):
    b = k[0]; c = k[1] if len(k) > 1 else 0
    if b < 0x80:
        g = stock[6*(b-33):6*(b-32)]
        return any(g)
    o = (0x56C00-0x56300) + 32*(94*(b-0xA1) + c-0xA1)
    if o+32 > len(stock): return False
    return any(stock[o:o+32])

inked = {k for k in slots if has_glyph(k)}
covered = inked & new_keys
missing = sorted(inked - new_keys)
print(f'stock slots with ink: {len(inked)}')
print(f'covered by new: {len(covered)}')
print(f'MISSING (stock has visible glyph, new lacks): {len(missing)}')
for k in missing:
    try:
        cp = ord(k.decode('gb18030'))
        print(f'  {k.hex()} -> U+{cp:04X} {chr(cp) if 0x20<=cp<0x7F else ""}')
    except Exception:
        print(f'  {k.hex()} -> undecodable')

# 反向：新字库超出原厂
extra = new_keys - slots
print(f'\nnew font extra (not in stock): {len(extra)}')
