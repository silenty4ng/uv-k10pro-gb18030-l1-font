# GB18030-2022 L1 点阵字库实现

面向嵌入式设备的 16×16 点阵字库，严格实现 GB18030-2022 实现级别 1（L1），并保持与原厂 GB2312 字库的完全兼容（超集）。

## 特性

- **严格 L1**：单字节（94 个可显示 ASCII，`0x21–0x7E`）+ 全部双字节码位 + 四字节 CJK 基本区与扩充 A
- **原厂超集**：并入原厂全部 8,272 个槽位，含 AAxx–AFxx 的 PUA 与保留槽位
- **字符总数**：29,259（完整覆盖，零缺失）
- **点阵**：GNU Unifont 17.0.02 原生 16×16 二值点阵，四周留 1px 空白，与原厂视觉一致
- **压缩**：整包 765,156 B（747.2 KiB），相对 32B/字的裸点阵压缩 18.3%
- **格式版本**：v3，头部前 64B 兼容 v1/v2

## 文件

| 文件 | 说明 |
|---|---|
| `gb18030_l1_font.bin` | 可烧写字库镜像 |
| `unifont.otf` | GNU Unifont 17.0.02 字体源文件 |
| `stock_font.bin` | 原厂字模（ASCII 与兼容字形来源，仅构建/演示用） |
| `GB18030-2022.txt` | 标准字符集清单（构建输入） |
| `charset_map.json` | 字符码点 → GB18030 编码映射（29,259 条） |
| `build_gb18030_font_unifont.py` | 字库生成脚本（可复现） |
| `verify_gb18030_font_unifont.py` | 完整性 / 逐像素一致性验证 |
| `check_margin.py` | 四周留白检查 |
| `check_superset.py` / `check_superset2.py` | 原厂超集检查（全槽位 / 可见字形） |
| `gb18030_font.c` | 固件侧解码器（兼容 v1/v2/v3） |
| `gb18030_viewer.html` | 浏览器可视化对照页面 |
| `gb18030_delivery.txt` / `strict_l1_manifest.txt` / `build_log.txt` | 详细交付说明与构建记录 |

## 复现构建

依赖 Python 3 与 `fonttools`、`Pillow`、`numpy`：

```bash
pip install fonttools pillow numpy
python build_gb18030_font_unifont.py GB18030-2022.txt gb18030_l1_font.bin unifont.otf
```

验证：

```bash
python verify_gb18030_font_unifont.py gb18030_l1_font.bin unifont.otf GB18030-2022.txt
python check_margin.py
python check_superset.py
python check_superset2.py
```

## 烧写

- 起始地址：`0x0D7000`
- 结束地址：`0x191CE4`（不含）
- 可用区上限：`0x1FF000`，剩余 447,260 B
- 禁止覆盖 `0x1FF000–0x1FF067`（启动读取区）

## 二进制格式（v3）

头部 80 字节（前 64 字节与 v1/v2 兼容）：

```
+0x00  magic "GB18030F"
+0x08  version=3, candidates=28572, glyphs=29259,
       index_off, data_off, base_count=4096
+0x20  font_base=0x0D7000, ink_w=16, ink_h=16, off_x=0, off_y=0
+0x2C  data_len
+0x34  base_off
+0x38  offset_off   → 长度表（1B/字）
+0x3C  index_stride=4
+0x40  ckpt_off     → 检查点表（u32 绝对偏移）
+0x44  ckpt_interval=128
```

区域布局：

- `base_table`：4096 × u16 字形号
- `length_table`：29,259 × u8，每条记录长度
- `checkpoint_table`：每 128 字一个 u32 绝对偏移
- `index`：每字 4B key，按 key 排序，字形号 = 索引位置
- `data`：变长压缩记录

字形记录：`u16 base_index`（`0xFFFF` 为绝对字形）+ `u32 byte_mask` + 非零字节。

解压：`byte_mask` 还原 16 个行字 → 若 `base_index != 0xFFFF` 加载基准字形逐行 XOR → 转置为 32B 列优先字模。

随机访问：读 `checkpoint_table[idx/128]`，累加 `length_table` 区间到目标字；解码器 `gb18030_font.c` 已实现并兼容 v1/v2/v3。

## 许可

字体源文件 `unifont.otf` 来自 GNU Unifont 项目，遵循其自身许可证（GPLv2+ 带字体例外）。`GB18030-2022.txt` 派生自国家标准字符集清单。`stock_font.bin` 为 UV-K10Pro 的原厂字模，仅用于构建兼容字形与演示对照，使用前请确认授权。其余代码与数据可按项目需要选择开源许可证。
