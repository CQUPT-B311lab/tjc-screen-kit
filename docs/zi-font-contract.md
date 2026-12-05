# .zi 字库契约（TJC / USART HMI，ZI version 6）

## 三条硬约定

一个 `.zi` 只要违反任意一条，**官方编辑器不会报错**：它判定字库非法、悄悄丢掉，回退到它自带的默认字库。表现是"字库明明放好了，中文却是缺字方块"，很容易误判成别的问题。

| # | 约定 | 违反后的现象 |
| --- | --- | --- |
| 1 | 头部 `0x24` (uint32) = **本字库自己的字数**（即 `0x0C` 的值） | 字库被整体丢弃，全部缺字 |
| 2 | 内部名 = `font0`..`font3` | 同上（"字库没链接进去"） |
| 3 | 字符映射表按**存储的 uint16 码位升序**排列 | 字库被接受，但**查不到字**：汉字全显示成记录 0 的字形（常见是 `°`），而 ASCII 往往看起来正常 |

第 3 条最阴险：因为表里 ASCII 段常常恰好是升序的，二分查找查 ASCII 能收敛；查汉字时往右探到的全是 ASCII（最大 `0x7E`），找不到就回退记录 0。

三条约定的依据：ZI v6 格式规范对 `0x24` 的定义是 "Actual Number of Characters of the subset"；而把**编辑器自己写出的** `font0..3.zi` 逐字段对照，`0x24 == 0x0C`、内部名 `fontN`、表按码位升序，三条全部成立。

> 注意：常见的本地 `.zi` 解码库（例如 `usarthmi.zi_font.ZiFont`）**既不读 `0x24` 也不要求表有序**，所以本地自检永远发现不了这三条。必须显式按上面的约定校验（`fix_zi_font.py --check`），或与编辑器自造字库逐字段对比。

## 文件布局（实测）

```
0x00..0x2B  固定头 44 字节
0x04        codepage（2 = GB2312）
0x05        mode（2 = 多字节/子集）
0x0C        uint32 本文件字符数 count
0x10        version（6）
0x11        uint8 头部扩展长度（实测 11）
0x20        uint8 内部名长度（实测 5）
0x24        uint32 子集字数（必须 == 0x0C）
0x2C        内部名（长度见 0x20），如 "font0"
44 + 0x11   字符表起点（实测 55）
            每条记录 10 字节：record[0] | record[1] << 8 = 存储的 uint16 码位，
            其余 8 字节为字形宽/高/相对表起点的偏移
```

字形偏移是**相对字符表起点**的，所以重排表记录不会破坏字形数据 —— 这正是修复第 3 条的安全前提。

码位采用**交换约定**：GBK 字节 `b0 b1` 存成 `b0 | b1 << 8`。

## 生成（ZiCli）

```powershell
ZiCli.exe generate --out 0.zi --font-file C:\Windows\Fonts\simhei.ttf `
  --name font0 --height 32 --font-size 32 `
  --codepage gb2312 --include-ascii true --text "<界面用到的全部汉字>"
```

- `--name` 必须写 `font0`..`fontN`（按槽位），不要写 `0.zi` 之类。
- 一个字号一个字库；界面用几个字号就生成几个。
- `--full-codepage` 默认 false，只收 `--text` + ASCII —— 这是想要的（子集字库体积小）。
- 生成后**必须**跑 `fix_zi_font.py`：ZiCli 写的 `0x24` 是整字符集字数（GB2312 = 8273），且表序是码页码位顺序而非存储码位顺序。

## 校验与修复

```powershell
python scripts/fix_zi_font.py --check fonts\0.zi          # 只报告，退出码 1 = 不合规
python scripts/fix_zi_font.py fonts\0.zi --name font0     # 修复 -> 0.fixed.zi
python scripts/fix_zi_font.py fonts\0.zi --name font0 --in-place
```

修复会同时做三件事：`0x24 = 0x0C`、改内部名、按存储码位重排记录表。修完再 `--check` 一次应返回 0。

## 缺字检查

字库只覆盖生成时给的字。新增中文**必须重跑字库**，否则该字在屏上是空白（不会报错）。

用 `usarthmi.zi_font.ZiFont` 按 GB2312 码位查字模即可：

```python
from usarthmi.zi_font import ZiFont
f = ZiFont("fonts/0.zi")
missing = [c for c in "界面全部汉字" if f._map_char_to_codepoint(c) not in f.glyphs]
```

把界面用字（**含运行期才会出现的文案**，例如状态栏的"运行/保持/过载"）一起纳入字符集，比事后补字库省事。

## 常见误判

- **"字库放对了但中文还是方块"** → 先查三条约定，不要先怀疑字体文件或编辑器版本。
- **"编辑器里字库面板能看到 font0..3，所以字库没问题"** → 能看到只说明约定 1、2 过了，**约定 3（表有序）看不出来**，必须单独查。
- **`.HMI` 里内嵌的 `.zi` 与磁盘上的 `.zi` 不一致** → 编辑器在打开工程时会重写内嵌副本；生成器要保证两边一致（生成时用同一份字节）。
