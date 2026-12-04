import struct, sys, random, re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

blob = Path(sys.argv[1]).read_bytes()
UNIFONT = sys.argv[2]
CHARTXT = sys.argv[3] if len(sys.argv) > 3 else 'GB18030-2022.txt'
assert blob[:8] == b'GB18030F'
version, cand, glyphs, index_off, data_off, base_count = struct.unpack_from('<IIIIII', blob, 8)
base_off = struct.unpack_from('<I', blob, 52)[0]
offset_off = struct.unpack_from('<I', blob, 56)[0]
base_table = struct.unpack_from('<' + 'H'*base_count, blob, base_off)
stock = Path(__file__).with_name('stock_font.bin').read_bytes()

if version >= 3:
    # 长度表 + 检查点：重建完整偏移数组
    ckpt_off = struct.unpack_from('<I', blob, 64)[0]
    interval = struct.unpack_from('<I', blob, 68)[0]
    lengths = blob[offset_off:offset_off+glyphs]
    offsets = []
    acc = 0
    for L in lengths:
        offsets.append(acc); acc += L
else:
    offsets = struct.unpack_from('<' + 'I'*glyphs, blob, offset_off)

def decode_record(idx):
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
        brows = decode_record(base_table[base])
        rows = [rows[j] ^ brows[j] for j in range(16)]
    return rows

total_ink = 0
for i in range(glyphs):
    total_ink += sum(r.bit_count() for r in decode_record(i))
print('header:', dict(version=version, candidates=cand, glyphs=glyphs, base_count=base_count, blob=len(blob)))
print('decoded all glyphs, total ink bits:', total_ink)

def stock_ascii_rows(cp):
    if not (0x20 <= cp <= 0x7E): return None
    if cp == 0x20: return [0]*16
    g = stock[6*(cp-0x21):6*(cp-0x20)]
    rows = [0]*16
    for x in range(6):
        for y in range(8):
            if g[x] & (1 << y): rows[y+3] |= 1 << x
    return rows

def stock_rows_for_key(cb):
    if len(cb) == 1:
        b = cb[0]
        if not (0x21 <= b <= 0x7E): return None
        g = stock[6*(b-0x21):6*(b-0x20)]
        rows = [0]*16
        for x in range(6):
            for y in range(8):
                if g[x] & (1 << y): rows[y+3] |= 1 << x
        return rows
    b, c = cb
    if not (0xA1 <= b <= 0xF7 and 0xA1 <= c <= 0xFE): return None
    o = (0x56C00-0x56300) + 32*(94*(b-0xA1) + c-0xA1)
    if o+32 > len(stock): return [0]*16
    g = stock[o:o+32]
    rows = [0]*16
    for x in range(16):
        w = g[x] | (g[16+x] << 8)
        for y in range(16):
            if w & (1 << y): rows[y] |= 1 << x
    return rows

def fold_rows(rows):
    """把最外圈点折入次外圈，四周各留 1px 空白，不丢失笔画。"""
    out = list(rows)
    out[1] |= rows[0]
    out[14] |= rows[15]
    for y in range(1, 15):
        if out[y] & 1:
            out[y] |= 2
        if out[y] & 0x8000:
            out[y] |= 0x4000
        out[y] &= 0x7FFE
    out[0] = out[15] = 0
    return out

# L1 键集合
def cpof(line):
    m = re.search(r'U\+([0-9A-Fa-f]+)', line)
    return int(m.group(1), 16) if m else None

l1_keys = set()
for line in Path(CHARTXT).read_text('utf-8').splitlines():
    p = line.split()
    if not p: continue
    raw = p[0]
    cb = bytes.fromhex(raw[2:] if raw.startswith('0x') else raw)
    cp = cpof(line)
    if cp is None: continue
    if len(cb) == 2:
        l1_keys.add(cb)
    elif len(cb) == 4 and (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF):
        l1_keys.add(cb)
for cp in range(0x21, 0x7F):
    l1_keys.add(bytes([cp]))

font = ImageFont.truetype(UNIFONT, 16)
def unifont_rows(cp):
    img = Image.new('L', (16, 16), 0)
    ImageDraw.Draw(img).text((0, 0), chr(cp), font=font, fill=255)
    rows = [0]*16; p = img.load()
    for y in range(16):
        for x in range(16):
            if p[x, y]: rows[y] |= 1 << x
    return fold_rows(rows)

def expected_rows(cb):
    ar = stock_ascii_rows(cb[0]) if len(cb) == 1 else None
    if ar is not None:
        return ar
    if cb in l1_keys:
        return unifont_rows(ord(cb.decode('gb18030')))
    rows = stock_rows_for_key(cb)
    return fold_rows(rows) if rows is not None else [0]*16

idx_to_key = {}
stride = struct.unpack_from('<I', blob, 60)[0] if version >= 2 else 6
for n in range(glyphs):
    key = blob[index_off+n*stride : index_off+n*stride+4].rstrip(b'\x00')
    idx = n if version >= 2 else struct.unpack_from('<H', blob, index_off+n*6+4)[0]
    idx_to_key[idx] = key

random.seed(20261203)
sample = random.sample(range(glyphs), 300)
ok = 0
for idx in sample:
    key = idx_to_key[idx]
    if decode_record(idx) == expected_rows(key): ok += 1
    else:
        print('MISMATCH', idx, key.hex()); break
print(f'sample rasterization match: {ok}/{len(sample)}')
