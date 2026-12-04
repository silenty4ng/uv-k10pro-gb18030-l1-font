#include <stdint.h>
#include <string.h>

#define GB_FONT_BASE 0x0A6000u
#define GB_INDEX_STRIDE 6u

extern void nor_read(uint32_t addr, uint8_t *dst, uint32_t len);

typedef struct {
    uint32_t version, candidates, glyphs, index_off, data_off, base_count;
    uint32_t font_base, data_len, base_count2, base_off, offset_off;
    uint32_t index_stride;
    uint32_t ckpt_off, ckpt_interval;
} gb_font_info_t;

static uint8_t hdr[80];
static gb_font_info_t info;

static uint32_t rd32(const uint8_t *p) {
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
           ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

int gb_font_init(void) {
    nor_read(GB_FONT_BASE, hdr, 80);
    if (memcmp(hdr, "GB18030F", 8) != 0) return -1;
    info.version     = rd32(hdr + 8);
    info.candidates  = rd32(hdr + 12);
    info.glyphs      = rd32(hdr + 16);
    info.index_off   = rd32(hdr + 20);
    info.data_off    = rd32(hdr + 24);
    info.base_count  = rd32(hdr + 28);
    info.font_base   = rd32(hdr + 32);
    info.data_len    = rd32(hdr + 44);
    info.base_count2 = rd32(hdr + 48);
    info.base_off    = rd32(hdr + 52);
    info.offset_off  = rd32(hdr + 56);
    info.index_stride = info.version >= 2 ? rd32(hdr + 60) : GB_INDEX_STRIDE;
    if (info.version >= 3) {
        info.ckpt_off     = rd32(hdr + 64);
        info.ckpt_interval = rd32(hdr + 68);
    } else {
        info.ckpt_off = 0; info.ckpt_interval = 0;
    }
    return 0;
}

/* Convert 1/2/4-byte GB18030 sequence to a 4-byte key (zero padded). */
int gb18030_key(const uint8_t *s, uint8_t key[4]) {
    key[0] = key[1] = key[2] = key[3] = 0;
    if (s[0] < 0x80) { key[0] = s[0]; return 1; }
    if (s[1] >= 0x30 && s[1] <= 0x39) {
        key[0] = s[0]; key[1] = s[1]; key[2] = s[2]; key[3] = s[3];
        return 4;
    }
    key[0] = s[0]; key[1] = s[1];
    return 2;
}

int gb_glyph_index(const uint8_t key[4], uint16_t *out) {
    uint32_t lo = 0, hi = info.glyphs;
    while (lo < hi) {
        uint32_t mid = (lo + hi) >> 1;
        uint8_t rec[6];
        nor_read(GB_FONT_BASE + info.index_off + mid * info.index_stride, rec, 4);
        int cmp = memcmp(rec, key, 4);
        if (cmp == 0) {
            if (info.version >= 2) *out = (uint16_t)mid;   /* 字形号 = 索引位置 */
            else { uint8_t g[2]; nor_read(GB_FONT_BASE + info.index_off + mid * 6 + 4, g, 2);
                   *out = (uint16_t)(g[0] | (g[1] << 8)); }
            return 0;
        }
        if (cmp < 0) lo = mid + 1; else hi = mid;
    }
    return -1;
}

/* 取字形记录在 data 区的偏移。v3：检查点 + 累加长度表；v1/v2：直接读 u32 偏移。 */
static uint32_t glyph_offset(uint16_t idx) {
    if (info.version >= 3) {
        uint32_t ck = idx / info.ckpt_interval;
        uint8_t b[4];
        nor_read(GB_FONT_BASE + info.ckpt_off + ck * 4, b, 4);
        uint32_t off = rd32(b);
        uint32_t start = ck * info.ckpt_interval;
        uint32_t end = idx;
        /* 批量读取长度表区间，减少 nor_read 次数 */
        uint8_t lens[128];
        while (start < end) {
            uint32_t n = end - start;
            if (n > sizeof(lens)) n = sizeof(lens);
            nor_read(GB_FONT_BASE + info.offset_off + start, lens, n);
            for (uint32_t i = 0; i < n; i++) off += lens[i];
            start += n;
        }
        return off;
    }
    uint8_t offb[4];
    nor_read(GB_FONT_BASE + info.offset_off + (uint32_t)idx * 4, offb, 4);
    return rd32(offb);
}

static void glyph_rows(uint16_t idx, uint16_t rows[16]) {
    uint32_t off = glyph_offset(idx);
    uint8_t head[6];
    nor_read(GB_FONT_BASE + info.data_off + off, head, 6);
    uint16_t base = (uint16_t)(head[0] | (head[1] << 8));
    uint32_t mask = rd32(head + 2);

    uint16_t base_rows[16] = {0};
    if (base != 0xFFFF) {
        uint8_t bidx[2];
        nor_read(GB_FONT_BASE + info.base_off + (uint32_t)base * 2, bidx, 2);
        uint16_t bi = (uint16_t)(bidx[0] | (bidx[1] << 8));
        glyph_rows(bi, base_rows);
    }

    uint8_t bytes[32];
    uint32_t n = 0;
    for (uint32_t i = 0; i < 32; i++) {
        if (mask & (1u << i)) {
            nor_read(GB_FONT_BASE + info.data_off + off + 6 + n, bytes + i, 1);
            n++;
        } else {
            bytes[i] = 0;
        }
    }
    for (int j = 0; j < 16; j++) {
        uint16_t delta = (uint16_t)(bytes[2*j] | (bytes[2*j+1] << 8));
        rows[j] = base_rows[j] ^ delta;
    }
}

/* Output matches the stock 32-byte column-major glyph format. */
void gb_glyph_load(uint16_t idx, uint8_t out[32]) {
    uint16_t rows[16];
    glyph_rows(idx, rows);
    for (int j = 0; j < 16; j++) {
        out[j]      = (uint8_t)(rows[j] & 0xFF);
        out[16 + j] = (uint8_t)(rows[j] >> 8);
    }
}
