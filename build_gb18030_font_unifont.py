import re, struct, sys, time, random
from pathlib import Path
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

CHARTXT = sys.argv[1]
OUT = sys.argv[2]
UNIFONT = sys.argv[3]
FONT_BASE = 0x0A6000
BASE_COUNT = 4096
INK_W, INK_H = 16, 16
OFF_X, OFF_Y = 0, 0
STOCK = Path(__file__).with_name('stock_font.bin')
_stock = STOCK.read_bytes() if STOCK.exists() else None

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

def stock_ascii_rows(cp):
    """ASCII 复用原厂 6x8 字模"""
    if _stock is None or not (0x20 <= cp <= 0x7E):
        return None
    if cp == 0x20:
        return [0]*16
    g = _stock[6*(cp-0x21):6*(cp-0x20)]
    rows = [0]*16
    for x in range(6):
        for y in range(8):
            if g[x] & (1 << y):
                rows[y+3] |= 1 << x
    return rows

def stock_rows_for_key(cb):
    """按编码字节读取原厂字形（ASCII 6x8 / 双字节 32B 列优先）。"""
    if _stock is None:
        return None
    if len(cb) == 1:
        b = cb[0]
        if not (0x21 <= b <= 0x7E):
            return None
        g = _stock[6*(b-0x21):6*(b-0x20)]
        rows = [0]*16
        for x in range(6):
            for y in range(8):
                if g[x] & (1 << y):
                    rows[y+3] |= 1 << x
        return rows
    b, c = cb
    if not (0xA1 <= b <= 0xF7 and 0xA1 <= c <= 0xFE):
        return None
    o = (0x56C00-0x56300) + 32*(94*(b-0xA1) + c-0xA1)
    if o+32 > len(_stock):
        return [0]*16
    g = _stock[o:o+32]
    rows = [0]*16
    for x in range(16):
        w = g[x] | (g[16+x] << 8)
        for y in range(16):
            if w & (1 << y):
                rows[y] |= 1 << x
    return rows

def cpof(line):
    m = re.search(r'U\+([0-9A-Fa-f]+)', line)
    return int(m.group(1), 16) if m else None

# 候选集：严格 GB18030-2022 实现级别 1
# 第 9.2 条：单字节 + 全部双字节码位（含符号）+ 四字节 CJK 基本区 + CJK 扩充 A
lines = [x for x in Path(CHARTXT).read_text('utf-8').splitlines() if x.strip()]
cand = {}
for line in lines:
    p = line.split()
    if not p: continue
    raw = p[0]
    cb = bytes.fromhex(raw[2:] if raw.startswith('0x') else raw)
    cp = cpof(line)
    if cp is None: continue
    if len(cb) == 2:
        cand[cp] = cb
for line in lines:
    p = line.split()
    if not p: continue
    raw = p[0]
    cb = bytes.fromhex(raw[2:] if raw.startswith('0x') else raw)
    cp = cpof(line)
    if cp is None: continue
    if len(cb) == 4 and (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF):
        cand.setdefault(cp, cb)
# ASCII：仅 0x21-0x7E 共 94 个可显示字符，不含空格（0x20）
for cp in range(0x21, 0x7F):
    cand.setdefault(cp, bytes([cp]))

# Unifont 覆盖
f = TTFont(UNIFONT, lazy=True)
cm = set()
for t in f['cmap'].tables:
    cm |= t.cmap.keys()
f.close()
print(f'Unifont cmap={len(cm)}', flush=True)

covered = [(cp, cb) for cp, cb in sorted(cand.items()) if cp in cm or (0x20 <= cp <= 0x7E)]
uncovered = [(cp, cb) for cp, cb in sorted(cand.items()) if cp not in cm and not (0x20 <= cp <= 0x7E)]
print(f'candidates={len(cand)} covered={len(covered)} uncovered={len(uncovered)}', flush=True)

font = ImageFont.truetype(UNIFONT, 16)
bitmap_cache = {}
src_count = {}
t0 = time.time()
for n, (cp, cb) in enumerate(covered):
    ar = stock_ascii_rows(cp)
    if ar is not None:
        bitmap_cache[cp] = ar
        src_count['stock-ascii'] = src_count.get('stock-ascii', 0) + 1
        continue
    # Unifont 16px 纯点阵：直接取像素，无需阈值
    img = Image.new('L', (16, 16), 0)
    ImageDraw.Draw(img).text((0, 0), chr(cp), font=font, fill=255)
    rows = [0]*16
    px = img.load()
    for y in range(16):
        for x in range(16):
            if px[x, y]:
                rows[y] |= 1 << x
    bitmap_cache[cp] = fold_rows(rows)
    src_count['unifont'] = src_count.get('unifont', 0) + 1
    if (n+1) % 5000 == 0:
        print(f'rasterized {n+1}/{len(covered)} in {time.time()-t0:.1f}s', flush=True)

print('source counts:', src_count, flush=True)

# 合并原厂全部槽位，确保新字库是原厂字库的超集。
# 原厂已有字形且与 L1 重合的码位沿用 Unifont 字形；原厂独有码位
# （如 AAxx-AFxx 的 PUA 区、保留槽位）复用原厂字形。
stock_keys = set()
for b in range(0x21, 0x7F):
    stock_keys.add(bytes([b]))
for b in range(0xA1, 0xF8):
    for c in range(0xA1, 0xFF):
        stock_keys.add(bytes([b, c]))
l1_keys = {cb for _, cb in covered}
extra_keys = stock_keys - l1_keys

glyphs = [(cb, bitmap_cache[cp]) for cp, cb in covered]
for cb in sorted(extra_keys):
    rows = stock_rows_for_key(cb)
    if rows is None:
        rows = [0]*16
    glyphs.append((cb, fold_rows(rows)))
    src_count['stock-compat'] = src_count.get('stock-compat', 0) + 1
print(f'stock slots added: {len(extra_keys)} (total keys {len(glyphs)})', flush=True)
print('source counts:', src_count, flush=True)

# 按 key 排序：索引表每项只存 4B key，字形号 = 索引位置（省去 u16 字形号，节省 2B/项）
glyphs.sort(key=lambda g: g[0])
# 基准字选择：等距采样初始化 + k-means（medoid）迭代，
# 以「非零字节数」为距离度量（直接对应记录长度），显著提升压缩率。
base_candidates = [i for i, (cb, r) in enumerate(glyphs) if any(r)]
arr = np.array([glyphs[i][1] for i in range(len(glyphs))], dtype=np.uint16)

def eval_costs(d):
    return np.count_nonzero(d & 0xFF, axis=2) + np.count_nonzero(d >> 8, axis=2)

if len(base_candidates) <= BASE_COUNT:
    base_idxs = base_candidates
else:
    centers = [base_candidates[round(i*(len(base_candidates)-1)/(BASE_COUNT-1))] for i in range(BASE_COUNT)]
    for it in range(10):
        cbases = arr[centers]
        assign = np.empty(len(glyphs), dtype=np.int32)
        for start in range(0, len(glyphs), 1000):
            batch = arr[start:start+1000]
            assign[start:start+1000] = eval_costs(batch[:, None, :] ^ cbases[None, :, :]).argmin(axis=1)
        new_centers = []
        for k in range(len(centers)):
            members = np.where(assign == k)[0]
            if len(members) == 0:
                new_centers.append(centers[k]); continue
            ms = arr[members]
            c = eval_costs(ms[:, None, :] ^ ms[None, :, :]).sum(axis=1)
            new_centers.append(int(members[c.argmin()]))
        if new_centers == centers:
            print(f'kmeans converged at iter {it+1}', flush=True)
            break
        centers = new_centers
        print(f'kmeans iter {it+1}/{10}', flush=True)
    base_idxs = centers

bases = [glyphs[i][1] for i in base_idxs]
base_codes = [glyphs[i][0] for i in base_idxs]

def rec_bytes(rows):
    n = 0
    for v in rows:
        if v & 0xFF: n += 1
        if v >> 8: n += 1
    return n

records = []
base_set = set(base_idxs)
bases_arr = np.array(bases, dtype=np.uint16)
# 批量计算每个字形与所有基准字的非零字节数，取最优
best_idx = [-1]*len(glyphs)
for start in range(0, len(glyphs), 1000):
    batch = arr[start:start+1000]
    costs = eval_costs(batch[:, None, :] ^ bases_arr[None, :, :])
    mini = costs.argmin(axis=1)
    minv = costs.min(axis=1)
    for j in range(len(mini)):
        if minv[j] < 32:
            best_idx[start+j] = int(mini[j])

for gi, (cb, r) in enumerate(glyphs):
    bi = best_idx[gi]
    if bi < 0 or gi in base_set:
        base_field = 0xFFFF
        delta = r
    else:
        base_field = bi
        delta = [r[j] ^ bases[bi][j] for j in range(16)]
    byte_mask = 0
    vals = []
    for j in range(16):
        for k, b in enumerate((delta[j] & 0xFF, delta[j] >> 8)):
            if b:
                byte_mask |= 1 << (2*j + k)
                vals.append(b)
    records.append(struct.pack('<HI', base_field, byte_mask) + bytes(vals))

data = b''.join(records)
assert max(len(r) for r in records) <= 255
# 版本3：长度表 1B/字 + 检查点表（每 CKPT_INTERVAL 字一个 u32 绝对偏移）
# 取代版本2的 4B/字偏移表，随机访问 = 读检查点 + 累加少量长度
CKPT_INTERVAL = 128
lengths = bytes(len(r) for r in records)
offsets = []
acc = 0
for rec in records:
    offsets.append(acc)
    acc += len(rec)
n_ckpt = (len(records) + CKPT_INTERVAL - 1) // CKPT_INTERVAL
checkpoints = b''.join(struct.pack('<I', offsets[i*CKPT_INTERVAL]) for i in range(n_ckpt))
# 索引表：每项仅 4B key，按 key 排序；字形号 = 该项在索引中的位置
index = b''.join(cb + b'\x00' * (4 - len(cb)) for cb, r in glyphs)
base_table = b''.join(struct.pack('<H', i) for i in base_idxs)

HEADER_SIZE = 80  # v3 扩展头（前 64B 与 v2 兼容）
base_off = HEADER_SIZE
offset_off = base_off + len(base_table)          # 指向长度表
ckpt_off = offset_off + len(lengths)             # 指向检查点表
index_off = ckpt_off + len(checkpoints)
data_off = index_off + len(index)
header = bytearray(HEADER_SIZE)
struct.pack_into('<8s', header, 0, b'GB18030F')
struct.pack_into('<IIIIII', header, 8, 3, len(cand), len(glyphs), index_off, data_off, BASE_COUNT)
struct.pack_into('<I', header, 32, FONT_BASE)
struct.pack_into('<H', header, 36, INK_W)
struct.pack_into('<H', header, 38, INK_H)
struct.pack_into('<H', header, 40, OFF_X)
struct.pack_into('<H', header, 42, OFF_Y)
struct.pack_into('<I', header, 44, len(data))
struct.pack_into('<I', header, 48, len(base_codes))
struct.pack_into('<I', header, 52, base_off)
struct.pack_into('<I', header, 56, offset_off)   # 长度表
struct.pack_into('<I', header, 60, 4)            # index_stride
struct.pack_into('<I', header, 64, ckpt_off)
struct.pack_into('<I', header, 68, CKPT_INTERVAL)
blob = bytes(header) + base_table + lengths + checkpoints + index + data
Path(OUT).write_bytes(blob)
print(f'blob={len(blob)} bytes ({len(blob)/1024:.1f} KiB), index={len(index)}, data={len(data)}, len_table={len(lengths)}, ckpt={len(checkpoints)}', flush=True)
print(f'fit in 0x0A6000-0x1FEFFF: {len(blob) <= 0x1FF000-0x0A6000}', flush=True)
print(f'elapsed {time.time()-t0:.1f}s', flush=True)
