# AcquisitionGapAtlas

**Audit tile coverage across explicit acquisition windows.**

![Actual fixture results](assets/demo.svg)

[中文说明](README.zh-CN.md) · [Input examples](examples/) · [Tests](tests/) · [License](LICENSE)

## Why

Read actual CSV observations with tile, acquisition date and scene ID; count per tile/window, detect missing windows, duplicated IDs and outside-grid observations.

## Quick start

Python 3.11+, no runtime dependencies, GPU, API keys, or network calls.

```bash
python -m pip install .
acquisitiongapatlas examples/clean.json
acquisitiongapatlas examples/flagged.json --json
```

Or run without installing: `python acquisitiongapatlas.py examples/clean.json`.

## Input contract

CSV relative path; tiles unique strings; windows [{id,start,end}] ISO dates inclusive start/exclusive end, disjoint. min_scenes >=1. See [clean](examples/clean.json) and [flagged](examples/flagged.json).
The analysis API returns a JSON-serializable report with `schema_version`, `ok`, `summary`, and `details`.

```python
import json
from pathlib import Path
from acquisitiongapatlas import analyze

path = Path("examples/clean.json")
result = analyze(json.loads(path.read_text(encoding="utf-8")), path.parent)
print(result["summary"])
```

## Real outputs (synthetic inputs)

### Clean fixture

```text
slots: 4
gaps: 0
duplicates: 0
outside: 0
exit: 0
```
### Flagged fixture

```text
slots: 4
gaps: 2
duplicates: 1
outside: 0
exit: 1
```


Exit codes: **0** means policy passed, **1** means valid input flagged a policy failure, **2** means invalid input.
Use `--json` for automation; reports are also committed in `examples/`.

## Limits

Expected coverage is provided by user; does not infer clouds, orbit schedule or georeferencing. Repeated records with same scene ID cannot fill a gap.

## Development

```bash
python -m unittest discover -s tests -v
python -m pip install build
python -m build
```

The workflow tests Linux, Windows, and macOS after installing a built wheel. See [CONTRIBUTING](CONTRIBUTING.md).
No remote services or physical devices are required. Licensed 0BSD.
