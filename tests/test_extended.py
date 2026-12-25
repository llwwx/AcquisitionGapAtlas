"""Extended coverage: golden reports, validation paths, CLI surface and domain regressions."""

import csv
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import acquisitiongapatlas as aga
from acquisitiongapatlas import analyze, integer, main, num, report, rows

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"
SCRIPT = REPO / "acquisitiongapatlas.py"
GOOD = json.loads((EXAMPLES / "clean.json").read_text(encoding="utf-8"))
BAD = json.loads((EXAMPLES / "flagged.json").read_text(encoding="utf-8"))
JAN_FEB = [
    {"id": "Jan", "start": "2024-01-01", "end": "2024-02-01"},
    {"id": "Feb", "start": "2024-02-01", "end": "2024-03-01"},
]


def golden(name):
    return json.loads((EXAMPLES / f"{name}.report.json").read_text(encoding="utf-8"))


def run_cli(*args, cwd=None):
    return subprocess.run(
        [sys.executable, "-m", "acquisitiongapatlas", *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=cwd,
    )


def call_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class Workspace:
    """Temporary directory holding a CSV inventory and a JSON spec."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._tmp.cleanup()

    def csv(self, rows_, name="scenes.csv", header=("tile", "date", "scene"), bom=False):
        buf = io.StringIO(newline="")
        writer = csv.writer(buf, lineterminator="\n")
        if header is not None:
            writer.writerow(header)
        writer.writerows(rows_)
        path = self.dir / name
        path.write_text(buf.getvalue(), encoding="utf-8-sig" if bom else "utf-8")
        return name

    def spec(self, csv_name="scenes.csv", tiles=("A", "B"), windows=None, min_scenes=1, **extra):
        data = {
            "csv": csv_name,
            "tiles": list(tiles),
            "windows": JAN_FEB if windows is None else windows,
            "min_scenes": min_scenes,
        }
        data.update(extra)
        return data

    def write_json(self, text, name="spec.json"):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path


class GoldenReportTest(unittest.TestCase):
    def test_clean_matches_committed_report(self):
        self.assertEqual(analyze(GOOD, EXAMPLES), golden("clean"))

    def test_flagged_matches_committed_report(self):
        self.assertEqual(analyze(BAD, EXAMPLES), golden("flagged"))

    def test_cli_json_matches_committed_reports(self):
        for name, code in [("clean", 0), ("flagged", 1)]:
            with self.subTest(name=name):
                p = run_cli(EXAMPLES / f"{name}.json", "--json")
                self.assertEqual(p.returncode, code, p.stderr)
                self.assertEqual(json.loads(p.stdout), golden(name))
                self.assertEqual(p.stderr, "")

    def test_report_shape(self):
        r = analyze(GOOD, EXAMPLES)
        self.assertEqual(list(r), ["schema_version", "ok", "summary", "details"])
        self.assertEqual(list(r["summary"]), ["slots", "gaps", "duplicates", "outside"])
        self.assertEqual(list(r["details"]), ["cells", "gaps", "duplicates", "outside"])
        json.dumps(r, allow_nan=False)

    def test_determinism_across_cli_runs(self):
        a = run_cli(EXAMPLES / "flagged.json", "--json").stdout
        b = run_cli(EXAMPLES / "flagged.json", "--json").stdout
        self.assertEqual(a, b)
        self.assertTrue(a.isascii())

    def test_input_not_mutated(self):
        before = json.dumps(GOOD, sort_keys=True)
        analyze(GOOD, EXAMPLES)
        self.assertEqual(json.dumps(GOOD, sort_keys=True), before)


class HelperTest(unittest.TestCase):
    def test_num(self):
        self.assertEqual(num(3), 3.0)
        self.assertIsInstance(num(3), float)
        self.assertEqual(num(-1.5), -1.5)
        for bad in [True, False, "1", None, math.nan, math.inf, -math.inf]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                num(bad)

    def test_integer(self):
        self.assertEqual(integer(1, 1, 5), 1)
        self.assertEqual(integer(5, 1, 5), 5)
        for bad in [0, 6, True, 1.0, "2", None]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                integer(bad, 1, 5)

    def test_rows(self):
        self.assertEqual(rows({"w": [{"a": 1}]}, "w"), [{"a": 1}])
        self.assertEqual(rows({"w": []}, "w"), [])
        for bad in [{}, [1], [{"a": 1}, "x"], "abc"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rows({"w": bad}, "w")
        with self.assertRaises(KeyError):
            rows({}, "w")

    def test_report(self):
        self.assertEqual(
            report(0, {"n": 1}, {}),
            {"schema_version": 1, "ok": False, "summary": {"n": 1}, "details": {}},
        )

    def test_json_hooks(self):
        with self.assertRaisesRegex(ValueError, "duplicate JSON key: k"):
            aga._object([("k", 1), ("k", 2)])
        self.assertEqual(aga._object([("a", 1), ("b", 2)]), {"a": 1, "b": 2})
        with self.assertRaisesRegex(ValueError, "invalid JSON constant: NaN"):
            aga._constant("NaN")


class ValidationTest(unittest.TestCase):
    def assertInvalid(self, data, base, exc=ValueError):
        with self.assertRaises(exc):
            analyze(data, base)

    def test_tiles(self):
        with Workspace() as w:
            w.csv([])
            for tiles in [[], ["A", "A"], ["A", ""], ["A", 1], "AB", None]:
                with self.subTest(tiles=tiles):
                    data = w.spec()
                    data["tiles"] = tiles
                    self.assertInvalid(data, w.dir)

    def test_windows_structure(self):
        with Workspace() as w:
            w.csv([])
            for windows in [[], "Jan", [1], [{"id": "J", "start": "2024-01-01"}]]:
                with self.subTest(windows=windows):
                    exc = KeyError if windows and isinstance(windows[0], dict) else ValueError
                    self.assertInvalid(w.spec(windows=windows), w.dir, exc)

    def test_windows_semantics(self):
        cases = {
            "empty interval": [{"id": "J", "start": "2024-01-01", "end": "2024-01-01"}],
            "reversed": [{"id": "J", "start": "2024-02-01", "end": "2024-01-01"}],
            "duplicate id": [
                {"id": "J", "start": "2024-01-01", "end": "2024-02-01"},
                {"id": "J", "start": "2024-02-01", "end": "2024-03-01"},
            ],
            "overlap": [
                {"id": "J", "start": "2024-01-01", "end": "2024-02-02"},
                {"id": "F", "start": "2024-02-01", "end": "2024-03-01"},
            ],
            "bad date": [{"id": "J", "start": "2024-13-01", "end": "2024-14-01"}],
            "not iso": [{"id": "J", "start": "01/01/2024", "end": "02/01/2024"}],
        }
        with Workspace() as w:
            w.csv([])
            for name, windows in cases.items():
                with self.subTest(case=name):
                    self.assertInvalid(w.spec(windows=windows), w.dir)

    def test_adjacent_and_gapped_windows_are_valid(self):
        with Workspace() as w:
            w.csv([["A", "2024-01-05", "a"]])
            spaced = [
                {"id": "Jan", "start": "2024-01-01", "end": "2024-01-10"},
                {"id": "Mar", "start": "2024-03-01", "end": "2024-03-10"},
            ]
            r = analyze(w.spec(tiles=["A"], windows=spaced), w.dir)
            self.assertEqual(r["summary"]["slots"], 2)
            self.assertEqual(r["summary"]["gaps"], 1)

    def test_min_scenes(self):
        with Workspace() as w:
            w.csv([])
            for value in [0, -1, 100001, True, 1.0, "1", None]:
                with self.subTest(min_scenes=value):
                    self.assertInvalid(w.spec(min_scenes=value), w.dir)
            r = analyze(w.spec(min_scenes=100000), w.dir)
            self.assertEqual(r["summary"]["gaps"], 4)

    def test_missing_keys(self):
        for key in ["csv", "tiles", "windows", "min_scenes"]:
            with self.subTest(key=key):
                data = dict(GOOD)
                del data[key]
                self.assertInvalid(data, EXAMPLES, KeyError)

    def test_csv_path_must_stay_inside_base_dir(self):
        with Workspace() as w:
            inner = w.dir / "inner"
            inner.mkdir()
            w.csv([["A", "2024-01-01", "a"]])
            self.assertInvalid(w.spec(csv_name="../scenes.csv"), inner)

    def test_csv_missing_file(self):
        with Workspace() as w:
            self.assertInvalid(w.spec(csv_name="nope.csv"), w.dir, FileNotFoundError)

    def test_csv_size_limit(self):
        with Workspace() as w:
            (w.dir / "big.csv").write_bytes(b"tile,date,scene\n" + b"x" * 10_000_000)
            with self.assertRaisesRegex(ValueError, "CSV path/size"):
                analyze(w.spec(csv_name="big.csv"), w.dir)

    def test_csv_headers(self):
        with Workspace() as w:
            w.csv([["A", "2024-01-01"]], header=("tile", "date"))
            with self.assertRaisesRegex(ValueError, "CSV headers"):
                analyze(w.spec(), w.dir)
            (w.dir / "empty.csv").write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "CSV headers"):
                analyze(w.spec(csv_name="empty.csv"), w.dir)

    def test_csv_row_values(self):
        with Workspace() as w:
            w.csv([["A", "2024-01-01", ""]])
            with self.assertRaisesRegex(ValueError, "empty scene"):
                analyze(w.spec(), w.dir)
            w.csv([["A", "2024/01/01", "a"]])
            self.assertInvalid(w.spec(), w.dir)
            w.csv([["A", "2024-02-30", "a"]])
            self.assertInvalid(w.spec(), w.dir)


class CoverageBehaviourTest(unittest.TestCase):
    def test_bom_and_extra_columns_are_accepted(self):
        with Workspace() as w:
            w.csv(
                [
                    ["A", "2024-01-03", "a", "12"],
                    ["B", "2024-01-04", "b", "5"],
                    ["A", "2024-02-03", "c", "40"],
                    ["B", "2024-02-04", "d", "0"],
                ],
                header=("tile", "date", "scene", "cloud"),
                bom=True,
            )
            r = analyze(w.spec(), w.dir)
            self.assertTrue(r["ok"], r)

    def test_window_start_inclusive_end_exclusive(self):
        with Workspace() as w:
            w.csv(
                [
                    ["A", "2024-01-01", "s1"],  # Jan start -> Jan
                    ["A", "2024-01-31", "s2"],  # last day of Jan -> Jan
                    ["A", "2024-02-01", "s3"],  # Jan end == Feb start -> Feb
                    ["A", "2024-03-01", "s4"],  # Feb end -> outside
                    ["A", "2023-12-31", "s5"],  # before first window -> outside
                ]
            )
            r = analyze(w.spec(tiles=["A"]), w.dir)
            cells = {c["window"]: c["scenes"] for c in r["details"]["cells"]}
            self.assertEqual(cells, {"Jan": 2, "Feb": 1})
            self.assertEqual(
                r["details"]["outside"],
                [["A", "2024-03-01", "s4"], ["A", "2023-12-31", "s5"]],
            )
            self.assertFalse(r["ok"])

    def test_date_between_windows_is_outside(self):
        with Workspace() as w:
            w.csv([["A", "2024-02-15", "x"]])
            windows = [
                {"id": "Jan", "start": "2024-01-01", "end": "2024-02-01"},
                {"id": "Mar", "start": "2024-03-01", "end": "2024-04-01"},
            ]
            r = analyze(w.spec(tiles=["A"], windows=windows), w.dir)
            self.assertEqual(r["details"]["outside"], [["A", "2024-02-15", "x"]])
            self.assertEqual(r["summary"]["gaps"], 2)

    def test_unknown_tile_is_outside(self):
        with Workspace() as w:
            w.csv(
                [
                    ["A", "2024-01-02", "a"],
                    ["A", "2024-02-02", "b"],
                    ["Z", "2024-01-02", "z"],
                ]
            )
            r = analyze(w.spec(tiles=["A"]), w.dir)
            self.assertEqual(r["summary"], {"slots": 2, "gaps": 0, "duplicates": 0, "outside": 1})
            self.assertEqual(r["details"]["outside"], [["Z", "2024-01-02", "z"]])
            self.assertFalse(r["ok"])

    def test_duplicates_never_fill_a_gap(self):
        with Workspace() as w:
            w.csv(
                [
                    ["A", "2024-01-02", "a"],
                    ["A", "2024-02-02", "a"],  # same scene ID re-listed in Feb
                    ["A", "2024-01-03", "a"],
                ]
            )
            r = analyze(w.spec(tiles=["A"]), w.dir)
            cells = {c["window"]: c["scenes"] for c in r["details"]["cells"]}
            self.assertEqual(cells, {"Jan": 1, "Feb": 0})
            self.assertEqual(r["details"]["duplicates"], [["A", "a"], ["A", "a"]])
            self.assertEqual(r["details"]["gaps"], [{"window": "Feb", "tile": "A", "scenes": 0}])

    def test_same_scene_id_on_different_tiles_is_not_duplicate(self):
        with Workspace() as w:
            w.csv(
                [
                    ["A", "2024-01-02", "shared"],
                    ["B", "2024-01-02", "shared"],
                    ["A", "2024-02-02", "a2"],
                    ["B", "2024-02-02", "b2"],
                ]
            )
            r = analyze(w.spec(), w.dir)
            self.assertTrue(r["ok"], r)

    def test_duplicate_of_outside_row_is_still_duplicate(self):
        with Workspace() as w:
            w.csv([["Z", "2024-01-02", "z"], ["Z", "2024-01-02", "z"]])
            r = analyze(w.spec(tiles=["A"]), w.dir)
            self.assertEqual(r["summary"]["outside"], 1)
            self.assertEqual(r["summary"]["duplicates"], 1)

    def test_min_scenes_threshold(self):
        r1 = analyze(GOOD, EXAMPLES)
        r2 = analyze(dict(GOOD, min_scenes=2), EXAMPLES)
        self.assertEqual(r1["summary"]["gaps"], 0)
        self.assertEqual(r2["summary"]["gaps"], 4)
        self.assertEqual(r1["details"]["cells"], r2["details"]["cells"])
        with Workspace() as w:
            w.csv([["A", "2024-01-02", "a"], ["A", "2024-01-09", "b"]])
            windows = JAN_FEB[:1]
            self.assertTrue(
                analyze(w.spec(tiles=["A"], windows=windows, min_scenes=2), w.dir)["ok"]
            )
            self.assertFalse(
                analyze(w.spec(tiles=["A"], windows=windows, min_scenes=3), w.dir)["ok"]
            )

    def test_cells_ordered_by_window_start_then_tile_order(self):
        data = dict(GOOD, windows=list(reversed(GOOD["windows"])), tiles=["B", "A"])
        cells = [(c["window"], c["tile"]) for c in analyze(data, EXAMPLES)["details"]["cells"]]
        self.assertEqual(cells, [("Jan", "B"), ("Jan", "A"), ("Feb", "B"), ("Feb", "A")])

    def test_leap_day_counts_in_february(self):
        cells = analyze(GOOD, EXAMPLES)["details"]["cells"]
        self.assertIn({"window": "Feb", "tile": "B", "scenes": 1}, cells)

    def test_empty_inventory_reports_every_slot_as_gap(self):
        with Workspace() as w:
            w.csv([])
            r = analyze(w.spec(), w.dir)
            self.assertEqual(r["summary"], {"slots": 4, "gaps": 4, "duplicates": 0, "outside": 0})

    def test_many_tiles_and_windows(self):
        tiles = [f"T{i:02d}" for i in range(12)]
        windows = [
            {"id": f"M{m:02d}", "start": f"2024-{m:02d}-01", "end": f"2024-{m + 1:02d}-01"}
            for m in range(1, 12)
        ]
        with Workspace() as w:
            data_rows = [
                [t, f"2024-{m:02d}-15", f"{t}-{m}"]
                for t in tiles
                for m in range(1, 12)
                if not (t == "T05" and m == 7)
            ]
            w.csv(data_rows)
            r = analyze(w.spec(tiles=tiles, windows=windows), w.dir)
            self.assertEqual(r["summary"]["slots"], 132)
            self.assertEqual(r["details"]["gaps"], [{"window": "M07", "tile": "T05", "scenes": 0}])


class NaiveCountRegressionTest(unittest.TestCase):
    """The flagged fixture is exactly the case a flat per-tile row count gets wrong."""

    def test_flat_group_by_hides_the_problem(self):
        with (EXAMPLES / "bad.csv").open(encoding="utf-8", newline="") as f:
            naive = {}
            for row in csv.DictReader(f):
                naive[row["tile"]] = naive.get(row["tile"], 0) + 1
        self.assertEqual(naive, {"A": 3})  # B never appears, A looks over-covered

    def test_grid_exposes_the_problem(self):
        r = analyze(BAD, EXAMPLES)
        by_tile = {}
        for c in r["details"]["cells"]:
            by_tile[c["tile"]] = by_tile.get(c["tile"], 0) + c["scenes"]
        self.assertEqual(by_tile, {"A": 2, "B": 0})
        self.assertEqual([g["tile"] for g in r["details"]["gaps"]], ["B", "B"])
        self.assertEqual(r["details"]["duplicates"], [["A", "a"]])


class CliTest(unittest.TestCase):
    def test_version(self):
        p = run_cli("--version")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout.strip(), aga.__version__)
        self.assertEqual(aga.__version__, "0.1.0")

    def test_help(self):
        p = run_cli("--help")
        self.assertEqual(p.returncode, 0)
        self.assertIn(aga.TAGLINE, p.stdout)
        self.assertIn("--json", p.stdout)

    def test_missing_argument_is_usage_error(self):
        p = run_cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("usage:", p.stderr)

    def test_human_summary(self):
        for name, code, verdict, gaps, dupes in [
            ("clean", 0, "PASS", 0, 0),
            ("flagged", 1, "REVIEW", 2, 1),
        ]:
            with self.subTest(name=name):
                p = run_cli(EXAMPLES / f"{name}.json")
                self.assertEqual(p.returncode, code, p.stderr)
                lines = p.stdout.splitlines()
                self.assertEqual(lines[0], f"AcquisitionGapAtlas  |  {verdict}")
                self.assertEqual(lines[1].split(), ["slots", "4"])
                self.assertEqual(lines[2].split(), ["gaps", str(gaps)])
                self.assertEqual(lines[3].split(), ["duplicates", str(dupes)])
                self.assertEqual(lines[4].split(), ["outside", "0"])
                self.assertEqual(lines[5], "  use --json for diagnostic details")
                self.assertEqual(len(lines), 6)

    def test_direct_script_invocation(self):
        p = subprocess.run(
            [sys.executable, str(SCRIPT), str(EXAMPLES / "flagged.json"), "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(json.loads(p.stdout), golden("flagged"))

    def test_relative_input_path_resolves_csv_next_to_spec(self):
        p = run_cli(Path("examples") / "clean.json", "--json", cwd=REPO)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), golden("clean"))

    def test_main_in_process(self):
        code, out, err = call_main([EXAMPLES / "clean.json", "--json"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), golden("clean"))
        code, out, _ = call_main([EXAMPLES / "flagged.json"])
        self.assertEqual(code, 1)
        self.assertIn("REVIEW", out)

    def test_input_errors_exit_2(self):
        cases = {
            "malformed": ("{not json", "input error"),
            "duplicate key": ('{"tiles": [], "tiles": []}', "duplicate JSON key: tiles"),
            "nan": ('{"min_scenes": NaN}', "invalid JSON constant: NaN"),
            "infinity": ('{"min_scenes": Infinity}', "invalid JSON constant: Infinity"),
            "array root": ("[1, 2]", "input must be JSON object"),
            "string root": ('"x"', "input must be JSON object"),
            "missing key": ('{"csv": "x.csv"}', "input error"),
            "bad tiles": (
                '{"csv": "x.csv", "tiles": [], "windows": [], "min_scenes": 1}',
                "input error: tiles",
            ),
            "missing csv": (
                json.dumps(dict(GOOD, csv="absent.csv")),
                "input error",
            ),
            "bool min_scenes": (json.dumps(dict(GOOD, min_scenes=True)), "input error"),
        }
        with Workspace() as w:
            for name, (text, needle) in cases.items():
                with self.subTest(case=name):
                    path = w.write_json(text)
                    code, out, err = call_main([path, "--json"])
                    self.assertEqual(code, 2)
                    self.assertEqual(out, "")
                    self.assertIn(needle, err)

    def test_nonexistent_input_file(self):
        p = run_cli(EXAMPLES / "does-not-exist.json")
        self.assertEqual(p.returncode, 2)
        self.assertTrue(p.stderr.startswith("input error:"), p.stderr)
        self.assertEqual(p.stdout, "")

    def test_flagged_csv_errors_via_cli(self):
        with Workspace() as w:
            w.csv([["A", "2024-01-01", ""]])
            path = w.write_json(json.dumps(w.spec()))
            code, _, err = call_main([path])
            self.assertEqual(code, 2)
            self.assertIn("empty scene", err)


if __name__ == "__main__":
    unittest.main()
