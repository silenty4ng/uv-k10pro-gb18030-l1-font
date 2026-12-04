import struct
from pathlib import Path

blob = Path('gb18030_l1_font.bin').read_bytes()
version = struct.unpack_from('<I', blob, 8)[0]
glyphs = struct.unpack_from('<I', blob, 16)[0]
data_off = struct.unpack_from('<I', blob, 24)[0]
base_off = struct.unpack_from('<I', blob, 52)[0]
offset_off = struct.unpack_from('<I', blob, 56)[0]
if version >= 3:
    lengths = blob[offset_off:offset_off+glyphs]
    offsets = []
    acc = 0
    for L in lengths:
        offsets.append(acc); acc += L
else:
    offsets = struct.unpack_from('<' + 'I'*glyphs, blob, offset_off)
base_count = struct.unpack_from('<I', blob, 28)[0]
base_table = struct.unpack_from('<' + 'H'*base_count, blob, base_off)

cache = {}
def decode(idx):
    off = offsets[idx]
    base, mask = struct.unpack_from('<HI', blob, data_off + off)
    vals = []
    p = data_off + off + 6
    for i in range(32):
        if mask & (1 << i):
            vals.append(blob[p]); p += 1
        else:
            vals.append(0)
    rows = [vals[2*j] | (vals[2*j+1] << 8) for j in range(16)]
    if base != 0xFFFF:
        if base not in cache:
            cache[base] = decode(base_table[base])
        br = cache[base]
        rows = [rows[j] ^ br[j] for j in range(16)]
    return rows

bad_top = bad_bottom = bad_left = bad_right = 0
for i in range(glyphs):
    rows = decode(i)
    if rows[0]: bad_top += 1
    if rows[15]: bad_bottom += 1
    if any(r & 1 for r in rows): bad_left += 1
    if any(r & 0x8000 for r in rows): bad_right += 1

print(f'glyphs={glyphs}')
print(f'top row has ink   : {bad_top}')
print(f'bottom row has ink: {bad_bottom}')
print(f'left col has ink  : {bad_left}')
print(f'right col has ink : {bad_right}')
