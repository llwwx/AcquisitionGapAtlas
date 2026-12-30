"""Regressions for repeat visits."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from acquisitiongapatlas import analyze

ROOT = Path(__file__).resolve().parents[1] / "examples"


def example(name="repeat_visits"):
    return json.loads((ROOT / (name + ".json")).read_text(encoding="utf-8"))


class RepeatVisitsTests(unittest.TestCase):
    def test_published_report_and_input_stability(self):
        data = example()
        self.assertEqual(analyze(data, ROOT), example("repeat_visits.report"))
        self.assertEqual(data, example())

    def test_same_day_different_scene_ids(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "good.csv"
            path.write_text(
                "tile,date,scene\nA,2024-02-29,x\nA,2024-02-29,y\nB,2024-03-01,z\n", encoding="utf8"
            )
            report = analyze(example(), path.parent)
            self.assertEqual(
                report["summary"], {"slots": 2, "gaps": 2, "outside": 1, "duplicates": 0}
            )
            self.assertEqual(
                [(v["scenes"], v["distinct_days"]) for v in report["details"]["gaps"]],
                [(2, 1), (0, 0)],
            )

    def test_duplicate_scene_with_changed_date_cannot_add_visit(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "good.csv"
            path.write_text("tile,date,scene\nA,2024-01-01,x\nA,2024-01-18,x\n", encoding="utf8")
            r = analyze(example(), path.parent)
            self.assertEqual(r["details"]["cells"][0]["distinct_days"], 1)
            self.assertEqual(r["summary"]["duplicates"], 1)

    def test_malformed_rows_and_duplicate_headers(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "good.csv"
            for raw in [
                "tile,date,scene,scene",
                "tile,date,scene\na,b",
                'tile,date,scene\n"oops',
                "tile,date,scene\n ,x,y",
            ]:
                path.write_text(raw, encoding="utf8")
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    analyze(example(), path.parent)

    def test_threshold_and_window_identifier(self):
        for bad in (True, 0, 1.5, 100001):
            with self.assertRaises(ValueError):
                analyze(dict(example(), min_distinct_days=bad), ROOT)
        data = example()
        data["windows"][0]["id"] = None
        with self.assertRaises(ValueError):
            analyze(data, ROOT)
