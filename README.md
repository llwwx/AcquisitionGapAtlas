<div align="center">

<img src="assets/banner.svg" alt="AcquisitionGapAtlas · January and February 2024, with the four recorded visits marked" width="100%">

**Find tiles that lack enough distinct acquisition days before building a satellite composite.**

English · [简体中文](README.zh-CN.md)

[Why](#why-acquisitiongapatlas) · [Quick Start](#quick-start) · [How It Works](#how-it-works) · [Recipes](#integration-recipes) · [Input](#input-contract) · [Output](#output-contract) · [CLI](#cli-reference) · [Limits](#scope-and-limits) · [Development](#development-and-verification)

</div>

Two scenes can come from the same pass. A winter mosaic that needs separate visits should count **dates per tile**, even when the file count looks right.

## One minute · Count revisits on separate days

A winter composite needs two acquisition dates per tile. Set `min_scenes: 2` and `min_distinct_days: 2`. The four rows of [good.csv](examples/good.csv) cover both A and B.

Run from the checkout with Python 3.11+. No install needed.

```bash
python acquisitiongapatlas.py examples/repeat_visits.json --json
```

[Input](examples/repeat_visits.json) · [Full report](examples/repeat_visits.report.json) · Exit `0` · `details.cells`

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

`min_distinct_days` accepts integers from 1 to 100000. It counts distinct calendar dates **after** deduplicating `(tile, scene)` in each inventory. A cell missing either threshold appears once in `gaps`. Two scenes on one date still represent one visit. Windows are half-open, with at most one million tile/window cells. Header names must be unique and rows must match header width.

---

<img src="assets/demo.svg" alt="repeat_visits.json · AcquisitionGapAtlas terminal output and exit 0" width="100%">

## Why AcquisitionGapAtlas?

Satellite and drone time-series pipelines usually assume that every tile was observed in every
compositing window. Scene inventories are flat CSV exports, and the usual "count rows per tile"
check fails in quiet ways:

1. **Missing tiles disappear instead of showing up as zero.** A `GROUP BY tile` only returns tiles
   that have rows. A tile that was never acquired produces no group, so nothing looks wrong.
2. **Duplicate scene IDs inflate coverage.** The same scene exported twice (re-download, merged
   catalogs) is counted twice and can hide an empty window.
3. **Window boundaries drift.** An acquisition on `2024-02-01` belongs to January or February
   depending on whether someone wrote `<=` or `<`.
4. **Off-grid rows are ignored.** Scenes for tiles outside the area of interest, or dates outside
   every window, are dropped without anyone being told.

AcquisitionGapAtlas checks an explicit **tile × window grid** you declare. Every slot gets a count,
empty slots are reported as gaps, repeated `(tile, scene)` pairs are flagged and never count toward
coverage, windows are half-open `[start, end)`, and off-grid rows are listed.

<img src="assets/concept.svg" alt="January and February 2024, with the four recorded visits marked" width="100%">

Tile A has observations on 1 January and 1 February. Tile B has 27 January and **29 February**. Both tiles have two dates inside the winter window.

### A single change that triggers review

Modify the passing example in memory. The original file stays intact.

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

Expected summary

```json
{
  "slots": 4,
  "gaps": 4,
  "duplicates": 0,
  "outside": 0
}
```

## Quick Start

Python 3.11+. No runtime dependencies, GPU, API keys or network calls.

```bash
git clone https://github.com/llwwx/AcquisitionGapAtlas.git
cd AcquisitionGapAtlas
python -m pip install .

acquisitiongapatlas examples/clean.json            # PASS, exit 0
acquisitiongapatlas examples/flagged.json          # REVIEW, exit 1
acquisitiongapatlas examples/flagged.json --json   # full diagnostic report
```

You can also run it without installing:

```bash
python acquisitiongapatlas.py examples/clean.json
python -m acquisitiongapatlas examples/flagged.json --json
```

## How It Works

Given tiles `T`, windows `W = {[s_w, e_w)}` and a threshold `min_scenes = k`:

1. **Validate the grid.** Tiles must be unique non-empty strings. Windows need unique IDs,
   `start < end`, and no overlap after sorting by start date. Adjacent windows (`end == next start`)
   are allowed.
2. **Build the slots.** Each of the `|W| × |T|` slots starts at `0`.
3. **Scan the CSV once**, in file order:
   - A `(tile, scene)` pair seen before goes to `duplicates` and is skipped, so it never adds coverage.
   - Otherwise the row goes to the window `w` where `s_w <= date < e_w`.
   - Rows whose tile is not in `T`, or whose date is in no window, go to `outside`.
4. **Decide.** A slot goes to `gaps` once if `scenes < k` or, when configured, `distinct_days < min_distinct_days`.
   `ok = (no gaps) and (no duplicates) and (no outside rows)`.

With `examples/bad.csv`, tile `A` has one real scene per window (the repeated `a` is a duplicate),
and tile `B` has none, so the result is **2 gaps, 1 duplicate, exit 1**.

## Integration Recipes

### Python library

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

`analyze(data, base_dir)` resolves `data["csv"]` relative to `base_dir` and raises `ValueError`
(or `KeyError` / `OSError`) on invalid input. The strict JSON checks (duplicate keys, `NaN`) are
applied by the CLI loader.

### CI gate (GitHub Actions)

```yaml
- name: Coverage gate for the scene inventory
  run: |
    python -m pip install "git+https://github.com/llwwx/AcquisitionGapAtlas.git"
    acquisitiongapatlas coverage/spec.json --json > coverage-report.json
```

The step fails on exit code `1` (coverage problem) or `2` (bad input), and the JSON report shows
which slots need re-acquisition.

## Input Contract

The input is a UTF-8 JSON object. See [examples/clean.json](examples/clean.json) and
[examples/flagged.json](examples/flagged.json).

| Field | Type | Constraint |
| --- | --- | --- |
| `csv` | string | Path relative to the JSON file's directory. It must stay inside that directory and be ≤ 10,000,000 bytes. |
| `tiles` | array of string | Non-empty, unique, no empty strings. |
| `windows` | array of object | Non-empty. Each item is `{"id", "start", "end"}` with ISO `YYYY-MM-DD` dates and `start < end`. IDs are unique, windows do not overlap, and each window is half-open `[start, end)`. |
| `min_scenes` | integer | `1 ≤ min_scenes ≤ 100000`. Booleans are rejected. |
| `min_distinct_days` | integer | Optional, 1 to 100000. Adds `distinct_days` to each cell. Count each calendar date once per tile and window after deduplication. |

CSV file (UTF-8, BOM allowed):

| Column | Constraint |
| --- | --- |
| `tile` | Tile ID. Values not in `tiles` are reported as `outside`. |
| `date` | ISO `YYYY-MM-DD` acquisition date. |
| `scene` | Non-empty scene ID. A repeated `(tile, scene)` pair is a duplicate. |

Extra columns are ignored after checking for unique headers and consistent row widths. Both tile and scene IDs must contain a non-whitespace character. Missing `tile`/`date`/`scene` headers, malformed dates, empty scene IDs,
duplicate JSON keys, `NaN`/`Infinity`, and non-object roots are input errors (exit `2`).

## Output Contract

`--json` prints a deterministic, indented report (`schema_version: 1`). For the flagged fixture
it matches the committed [examples/flagged.report.json](examples/flagged.report.json), shown
compacted here:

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

| Key | Meaning |
| --- | --- |
| `details.cells` | Every slot, ordered by window start date and then by the `tiles` order. |
| `details.gaps` | Slots below the scene threshold or the optional distinct-date threshold. |
| `details.duplicates` | `[tile, scene]` for every repeated occurrence after the first. |
| `details.outside` | `[tile, date, scene]` for rows with an unknown tile or a date outside every window. |

## CLI Reference

```text
usage: acquisitiongapatlas [-h] [--version] [--json] input
```

| Argument | Description |
| --- | --- |
| `input` | Path to the UTF-8 JSON spec. |
| `--json` | Print the full machine-readable report instead of the summary. |
| `--version` | Print the version (`0.1.0`) and exit. |
| `-h`, `--help` | Show help and exit. |

| Exit code | Meaning |
| --- | --- |
| `0` | PASS: every slot meets all configured thresholds, with no duplicates and no outside rows. |
| `1` | REVIEW: valid input with at least one gap, duplicate or outside row. |
| `2` | Input error: unreadable file, malformed JSON or CSV, or a contract violation. Details go to stderr. |

## Scope and Limits

- **You declare the expected coverage.** The tool does not infer tiles from footprints or windows
  from orbit schedules.
- **Coverage only, not quality.** Cloud cover, sun angle, processing level and georeferencing are
  not evaluated. Pre-filter the CSV if those matter.
- **Dates, not timestamps.** Window membership uses calendar dates. Time zones are your responsibility.
- **Deduplication is exact.** Only identical `(tile, scene)` strings are duplicates. Re-processed
  scenes with different IDs count as separate acquisitions.
- **Local and bounded.** One CSV of up to 10 MB is read once. Nothing is fetched from catalogs or
  the network.

## Development and Verification

<img src="assets/badges.svg" alt="python >

The same commands run in [CI](.github/workflows/ci.yml) on Ubuntu, Windows and macOS with Python
3.11 and 3.12:

```bash
python -m pip install build "ruff==0.17.8"
ruff check .
ruff format --check .
python -m build
python -m pip install dist/*.whl
python -m unittest discover -s tests -v
python tools/check_release.py
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

[0BSD](LICENSE). Use it for anything; no attribution required.
