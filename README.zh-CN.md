<div align="center">

<img src="assets/banner.zh-CN.svg" alt="AcquisitionGapAtlas · 2024 年 1 月和 2 月的四次采集日历" width="100%">

**合成卫星影像前，找出独立采集日期不足的瓦片。**

[English](README.md) · 简体中文

[为什么](#为什么需要-acquisitiongapatlas) · [快速开始](#快速开始) · [工作原理](#工作原理) · [集成示例](#集成示例) · [输入](#输入契约) · [输出](#输出契约) · [命令行](#命令行参考) · [限制](#适用范围与限制) · [开发](#开发与验证)

</div>

两景影像可能来自同一次过境。制作要求多次观测的冬季镶嵌图时，即使文件数达标，也要核对**每个瓦片有几个采集日期**。

## 一分钟上手 · 按独立日期检查复访

冬季合成要求每块瓦片至少有两个独立采集日。设置 `min_scenes: 2` 和 `min_distinct_days: 2`，[good.csv](examples/good.csv) 的四行记录可覆盖 A、B 两块瓦片。

在仓库根目录使用 Python 3.11+，无需安装。

```bash
python acquisitiongapatlas.py examples/repeat_visits.json --json
```

[完整输入](examples/repeat_visits.json) · [完整报告](examples/repeat_visits.report.json) · 退出码 `0` · `details.cells`

```json
[
  {
    "window": "winter",
    "tile": "A",
    "scenes": 2,
    "distinct_days": 2
  },
  {
    "window": "winter",
    "tile": "B",
    "scenes": 2,
    "distinct_days": 2
  }
]
```

`min_distinct_days` 可取 1 至 100000 的整数。先按清单内的 `(tile, scene)` 去重，再在各时间窗内按日期计数。同日两景仍只算一次复访。任一门槛未达到，该格在 `gaps` 中只出现一次。时间窗左闭右开，网格最多一百万格。CSV 列名必须唯一，每行列数须与表头一致。

---

<img src="assets/demo.zh-CN.svg" alt="repeat_visits.json 的终端结果及退出码 0" width="100%">

## 为什么需要 AcquisitionGapAtlas

卫星和无人机时间序列流程通常默认：每个瓦片在每个合成时间窗内都有观测。景清单一般是扁平的 CSV
导出，常见的“按瓦片数行数”检查会在不知不觉中出错：

1. **没有数据的瓦片直接消失，而不是显示为 0。** `GROUP BY tile` 只返回有记录的瓦片，从未采集的瓦片根本不会出现在结果里，看上去一切正常。
2. **重复的景 ID 虚增覆盖。** 同一景被导出两次（重复下载、目录合并）会计两次，可能掩盖某个时间窗为空。
3. **时间窗边界含糊。** `2024-02-01` 的采集算一月还是二月，取决于有人写的是 `<=` 还是 `<`。
4. **网格外的记录被悄悄忽略。** 不在研究区内的瓦片，或日期不在任何时间窗内的景，被丢弃时没有任何提示。

AcquisitionGapAtlas 按你声明的**瓦片 × 时间窗网格**检查：每个格子都有计数，空格子报告为缺口；重复的
`(tile, scene)` 被标记，并且不计入覆盖；时间窗为左闭右开 `[start, end)`；网格外的记录逐条列出。

<img src="assets/concept.zh-CN.svg" alt="2024 年 1 月和 2 月的四次采集日历" width="100%">

瓦片 A 的采集日为 1 月 1 日和 2 月 1 日，瓦片 B 为 1 月 27 日和 **2 月 29 日**。两块瓦片在冬季窗口内都覆盖两个不同日期。

### 只改一处，验证判定边界

在内存中修改通过检查的样例，观察判定如何改变。原文件保持不变。

```python
import json
from pathlib import Path
from acquisitiongapatlas import analyze

path = Path("examples/clean.json")
payload = json.loads(path.read_text(encoding="utf-8"))
assert analyze(payload, path.parent)["ok"]
payload["min_scenes"] = 2
report = analyze(payload, path.parent)
assert not report["ok"]
print(report["summary"])
```

预期摘要

```json
{
  "slots": 4,
  "gaps": 4,
  "duplicates": 0,
  "outside": 0
}
```

## 快速开始

需要 Python 3.11+。无运行时依赖，无需 GPU、API 密钥或网络。

```bash
git clone https://github.com/llwwx/AcquisitionGapAtlas.git
cd AcquisitionGapAtlas
python -m pip install .

acquisitiongapatlas examples/clean.json            # PASS，退出码 0
acquisitiongapatlas examples/flagged.json          # REVIEW，退出码 1
acquisitiongapatlas examples/flagged.json --json   # 完整诊断报告
```

也可以不安装直接运行：

```bash
python acquisitiongapatlas.py examples/clean.json
python -m acquisitiongapatlas examples/flagged.json --json
```

## 工作原理

给定瓦片集合 `T`、时间窗 `W = {[s_w, e_w)}` 和阈值 `min_scenes = k`：

1. **校验网格。** 瓦片必须是唯一的非空字符串。时间窗 ID 唯一、`start < end`，按开始日期排序后互不重叠。允许首尾相接（`end == 下一个 start`）。
2. **建立格子。** 共 `|W| × |T|` 个格子，初始计数为 `0`。
3. **按文件顺序扫描一遍 CSV：**
   - 已出现过的 `(tile, scene)` 记入 `duplicates` 并跳过，不会增加覆盖。
   - 否则把该行计入满足 `s_w <= date < e_w` 的时间窗 `w`。
   - 瓦片不在 `T` 中，或日期不落在任何时间窗内的行，记入 `outside`。
4. **判定。** 当 `scenes < k` 或启用日期门槛后 `distinct_days < min_distinct_days` 时，该格在 `gaps` 中只出现一次。
   `ok = 无缺口 且 无重复 且 无网格外记录`。

以 `examples/bad.csv` 为例：瓦片 `A` 每个时间窗各有一景真实影像（重复的 `a` 算重复），瓦片 `B`
一景都没有，因此结果是 **2 个缺口、1 个重复，退出码 1**。

## 集成示例

### Python 库

```python
import json
from pathlib import Path

from acquisitiongapatlas import analyze

spec = Path("examples/flagged.json")
result = analyze(json.loads(spec.read_text(encoding="utf-8")), spec.parent)

print(result["ok"], result["summary"])
for cell in result["details"]["gaps"]:
    print(f"missing tile={cell['tile']} window={cell['window']} scenes={cell['scenes']}")
```

```text
False {'slots': 4, 'gaps': 2, 'duplicates': 1, 'outside': 0}
missing tile=B window=Jan scenes=0
missing tile=B window=Feb scenes=0
```

`analyze(data, base_dir)` 相对于 `base_dir` 解析 `data["csv"]`，输入非法时抛出 `ValueError`（或
`KeyError` / `OSError`）。严格的 JSON 检查（重复键、`NaN`）由命令行的加载器负责。

### CI 门禁（GitHub Actions）

```yaml
- name: Coverage gate for the scene inventory
  run: |
    python -m pip install "git+https://github.com/llwwx/AcquisitionGapAtlas.git"
    acquisitiongapatlas coverage/spec.json --json > coverage-report.json
```

退出码 `1`（覆盖有问题）或 `2`（输入有误）都会让该步骤失败，JSON 报告列出需要补采的格子。

## 输入契约

输入是 UTF-8 编码的 JSON 对象，参见 [examples/clean.json](examples/clean.json) 和
[examples/flagged.json](examples/flagged.json)。

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `csv` | 字符串 | 相对于 JSON 文件所在目录的路径，不得跳出该目录，文件不超过 10,000,000 字节。 |
| `tiles` | 字符串数组 | 非空、唯一、不含空字符串。 |
| `windows` | 对象数组 | 非空。每项为 `{"id", "start", "end"}`，日期为 ISO `YYYY-MM-DD` 且 `start < end`。ID 唯一，时间窗互不重叠，每个时间窗为左闭右开 `[start, end)`。 |
| `min_scenes` | 整数 | `1 ≤ min_scenes ≤ 100000`，不接受布尔值。 |
| `min_distinct_days` | 整数 | 可选，范围为 1 至 100000。启用后各格增加 `distinct_days`。去重后，同一瓦片和时间窗内的每个日历日只计一次。 |

CSV 文件（UTF-8，允许 BOM）：

| 列 | 约束 |
| --- | --- |
| `tile` | 瓦片 ID。不在 `tiles` 中的值记入 `outside`。 |
| `date` | ISO `YYYY-MM-DD` 采集日期。 |
| `scene` | 非空景 ID。重复出现的 `(tile, scene)` 算重复。 |

表头须唯一，每行列数须与表头一致，之后才会忽略多余列。瓦片和景 ID 均须包含非空白字符。缺少 `tile`/`date`/`scene` 表头、日期格式错误、景 ID 为空、JSON 重复键、
`NaN`/`Infinity`、根节点不是对象，都属于输入错误（退出码 `2`）。

## 输出契约

`--json` 输出确定性的缩进报告（`schema_version: 1`）。对 flagged 样例，其内容与仓库中的
[examples/flagged.report.json](examples/flagged.report.json) 一致，下面是压缩后的形式：

```json
{
  "schema_version": 1,
  "ok": false,
  "summary": { "slots": 4, "gaps": 2, "duplicates": 1, "outside": 0 },
  "details": {
    "cells": [
      { "window": "Jan", "tile": "A", "scenes": 1 },
      { "window": "Jan", "tile": "B", "scenes": 0 },
      { "window": "Feb", "tile": "A", "scenes": 1 },
      { "window": "Feb", "tile": "B", "scenes": 0 }
    ],
    "gaps": [
      { "window": "Jan", "tile": "B", "scenes": 0 },
      { "window": "Feb", "tile": "B", "scenes": 0 }
    ],
    "duplicates": [["A", "a"]],
    "outside": []
  }
}
```

| 键 | 含义 |
| --- | --- |
| `details.cells` | 全部格子，先按时间窗开始日期排序，再按 `tiles` 中的顺序排列。 |
| `details.gaps` | 景数或可选的独立日期数未达标的格子。 |
| `details.duplicates` | 首次之后每次重复出现的 `[tile, scene]`。 |
| `details.outside` | 瓦片未知或日期不在任何时间窗内的行，格式为 `[tile, date, scene]`。 |

## 命令行参考

```text
usage: acquisitiongapatlas [-h] [--version] [--json] input
```

| 参数 | 说明 |
| --- | --- |
| `input` | UTF-8 JSON 配置文件路径。 |
| `--json` | 输出完整的机器可读报告，而不是摘要。 |
| `--version` | 打印版本号（`0.1.0`）后退出。 |
| `-h`, `--help` | 显示帮助后退出。 |

| 退出码 | 含义 |
| --- | --- |
| `0` | 通过：每个格子都达到已配置的全部门槛，且无重复、无网格外记录。 |
| `1` | 需复核：输入合法，但存在缺口、重复或网格外记录。 |
| `2` | 输入错误：文件不可读、JSON/CSV 格式错误或违反契约。详情输出到 stderr。 |

## 适用范围与限制

- **预期覆盖由你声明。** 工具不会根据足迹推断瓦片，也不会根据轨道计划推断时间窗。
- **只看覆盖，不看质量。** 不评估云量、太阳角、处理级别或几何配准。如果这些重要，请先过滤 CSV。
- **按日期，不按时间戳。** 时间窗归属按日历日期判断，时区需自行处理。
- **精确去重。** 只有 `(tile, scene)` 字符串完全相同才算重复。重新处理后 ID 不同的景按不同采集计数。
- **本地、有界。** 只读取一个不超过 10 MB 的 CSV，读一遍，不从任何目录服务或网络拉取数据。

## 开发与验证

<img src="assets/badges.zh-CN.svg" alt="python >

[CI](.github/workflows/ci.yml) 在 Ubuntu、Windows、macOS 上用 Python 3.11 和 3.12 运行同样的命令：

```bash
python -m pip install build "ruff==0.17.8"
ruff check .
ruff format --check .
python -m build
python -m pip install dist/*.whl
python -m unittest discover -s tests -v
python tools/check_release.py
```

参见 [CONTRIBUTING.md](CONTRIBUTING.md) 和 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

[0BSD](LICENSE)：可用于任何用途，无需署名。
