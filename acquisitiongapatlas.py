"""Audit tile coverage across explicit acquisition windows."""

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


def _inventory(path):
    import csv

    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        try:
            fields = reader.fieldnames or []
            if not {"tile", "date", "scene"} <= set(fields) or len(fields) != len(set(fields)):
                raise ValueError("CSV headers must be unique and include tile, date, scene")
            for row in reader:
                if None in row or None in row.values():
                    raise ValueError(f"CSV row width at line {reader.line_num}")
                if not row["tile"].strip():
                    raise ValueError(f"empty tile at line {reader.line_num}")
                if not row["scene"].strip():
                    raise ValueError(f"empty scene at line {reader.line_num}")
                yield row
        except csv.Error as exc:
            raise ValueError(f"CSV error near line {reader.line_num}: {exc}") from exc


def analyze(data, base_dir):
    from bisect import bisect_right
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
        or any(not isinstance(c, str) or not c.strip() for _, _, c in windows)
        or len({c for _, _, c in windows}) != len(windows)
        or any(a >= b for a, b, _ in windows)
        or any(b > c for (_, b, _), (c, _, _) in zip(windows, windows[1:], strict=False))
    ):
        raise ValueError("windows")
    cap = integer(data["min_scenes"], 1, 100000)
    min_days = integer(data.get("min_distinct_days", 1), 1, 100000)
    by_day = "min_distinct_days" in data
    starts = [a for a, _, _ in windows]
    if len(windows) * len(tiles) > 1_000_000:
        raise ValueError("coverage grid exceeds 1000000 cells")
    p = (base_dir / data["csv"]).resolve()
    if not p.is_relative_to(base_dir.resolve()) or p.stat().st_size > 10_000_000:
        raise ValueError("CSV path/size")
    counts = {(i, t): 0 for _, _, i in windows for t in tiles}
    seen = set()
    outside = []
    dupes = []
    dates = {}
    for row in _inventory(p):
        tile, scene = row["tile"], row["scene"]
        day = date.fromisoformat(row["date"])
        key = (tile, scene)
        if key in seen:
            dupes.append(list(key))
            continue
        seen.add(key)
        index = bisect_right(starts, day) - 1
        slot = (windows[index][2], tile)
        if index < 0 or day >= windows[index][1] or slot not in counts:
            outside.append([tile, day.isoformat(), scene])
            continue
        counts[slot] += 1
        if by_day:
            dates.setdefault(slot, set()).add(day)
    cells = []
    gaps = []
    for slot, n in counts.items():
        window, tile = slot
        cell = {"window": window, "tile": tile, "scenes": n}
        if by_day:
            cell["distinct_days"] = len(dates.get(slot, ()))
        cells.append(cell)
        if n < cap or (by_day and cell["distinct_days"] < min_days):
            gaps.append(cell)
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
    except (ValueError, KeyError, TypeError, OverflowError, OSError, RecursionError) as exc:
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
