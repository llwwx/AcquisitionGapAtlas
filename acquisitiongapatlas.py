"""Local-first project analysis and CLI."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

__version__ = "0.1.0"


def num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("expected finite number")
    return float(value)


def integer(value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ValueError(f"expected integer between {lo} and {hi}")
    return value


def rows(data, key):
    value = data[key]
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"{key} must be a list of objects")
    return value


def report(ok, summary, details):
    return {"schema_version": 1, "ok": bool(ok), "summary": summary, "details": details}


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


PROJECT = "AcquisitionGapAtlas"
TAGLINE = "Audit tile coverage across explicit acquisition windows."


def analyze(data, base_dir):
    import csv
    from datetime import date

    tiles = data["tiles"]
    if (
        not isinstance(tiles, list)
        or not tiles
        or any(not isinstance(x, str) or not x for x in tiles)
        or len(set(tiles)) != len(tiles)
    ):
        raise ValueError("tiles")
    windows = sorted(
        (date.fromisoformat(r["start"]), date.fromisoformat(r["end"]), r["id"])
        for r in rows(data, "windows")
    )
    if (
        not windows
        or len({c for _, _, c in windows}) != len(windows)
        or any(a >= b for a, b, _ in windows)
        or any(b > c for (_, b, _), (c, _, _) in zip(windows, windows[1:], strict=False))
    ):
        raise ValueError("windows")
    cap = integer(data["min_scenes"], 1, 100000)
    p = (base_dir / data["csv"]).resolve()
    if not p.is_relative_to(base_dir.resolve()) or p.stat().st_size > 10_000_000:
        raise ValueError("CSV path/size")
    counts = {(i, t): 0 for _, _, i in windows for t in tiles}
    seen = set()
    outside = []
    dupes = []
    with p.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None or not {"tile", "date", "scene"} <= set(reader.fieldnames):
            raise ValueError("CSV headers")
        for row in reader:
            tile = row["tile"]
            day = date.fromisoformat(row["date"])
            scene = row["scene"]
            if not scene:
                raise ValueError("empty scene")
            key = (tile, scene)
            if key in seen:
                dupes.append(list(key))
                continue
            seen.add(key)
            match = next((i for a, b, i in windows if a <= day < b), None)
            if (match, tile) not in counts:
                outside.append([tile, day.isoformat(), scene])
                continue
            counts[match, tile] += 1
    cells = [{"window": i, "tile": t, "scenes": n} for (i, t), n in counts.items()]
    gaps = [r for r in cells if r["scenes"] < cap]
    return report(
        not (gaps or outside or dupes),
        {"slots": len(cells), "gaps": len(gaps), "duplicates": len(dupes), "outside": len(outside)},
        {"cells": cells, "gaps": gaps, "duplicates": dupes, "outside": outside},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=TAGLINE)
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("input", type=Path, help="UTF-8 JSON input")
    parser.add_argument("--json", action="store_true", help="machine-readable JSON")
    ns = parser.parse_args(argv)
    try:
        data = json.loads(
            ns.input.read_text(encoding="utf-8"),
            object_pairs_hook=_object,
            parse_constant=_constant,
        )
        if not isinstance(data, dict):
            raise ValueError("input must be JSON object")
        result = analyze(data, ns.input.parent)
        rendered = json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2)
    except (ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    if ns.json:
        print(rendered)
    else:
        print(f"{PROJECT}  |  {'PASS' if result['ok'] else 'REVIEW'}")
        for key, val in result["summary"].items():
            print(f"  {key:<26} {val}")
        print("  use --json for diagnostic details")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
