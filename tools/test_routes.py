"""Synthetic test-route fixtures. No title files or hardware required."""

import csv
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest

from routes import main
from test_host import trace


class RouteComparison(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.left, self.right = [Path(tmp.name, name) for name in ("left", "right")]
        self.old = self.make(self.left)
        self.new = self.make(self.right, fps="61.3", mb=9)

    def make(self, folder, fps="58.2", mb=25, result="done", label="private", scene="=secret-run"):
        directory = folder / "=secret-run-1"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "route.txt").write_bytes(b"identical private route")
        (directory / "log.txt").write_text(
            "raw-private-data\n" + trace(card=f"title memory copies {mb}, ray reconstruction 15, alias pool, shared 2")
            + "\n" + trace(card="title memory copies 3"), encoding="utf-8")
        with (folder / "summary.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            out = csv.writer(stream, quoting=csv.QUOTE_ALL)
            out.writerow("Scene Run Result Segment Frames AvgFps Low1Fps Low01Fps LongestMs".split())
            for segment in ["start", label]:
                out.writerow([scene, 1, result, segment, 500, fps, "36.2", "25", "40.0"])
        return directory

    def report(self, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main([str(self.left), str(self.right)])
        self.assertEqual(status, code, err.getvalue())
        for private in ["private", "secret", str(self.left.parent)]:
            self.assertNotIn(private, out.getvalue() + err.getvalue())
        return list(csv.DictReader(io.StringIO(out.getvalue())))

    def test_numeric_deltas_and_distinct_scopes(self):
        rows = self.report()
        values = {(r["segment"], r["metric"]): r for r in rows}
        self.assertEqual(len(values), len(rows))
        self.assertEqual(values["", "peak_copies_mb"]["delta"], "-16")
        self.assertEqual(values["", "peak_rr_mb"]["before"], "15")
        self.assertEqual(values["", "peak_alias_mb"]["after"], "2")
        self.assertEqual(values["1", "avg_fps"]["delta"], "3.1")
        self.assertEqual(values["2", "low1_fps"]["delta"], "0.0")
        self.assertNotIn(("1", "peak_copies_mb"), values)

    def test_missing_memory_preserves_timings_and_empty_cells(self):
        (self.new / "log.txt").unlink()
        rows = self.report(1)
        self.assertTrue(all(r["status"] == "missing_memory" for r in rows))
        peak = next(r for r in rows if r["metric"] == "peak_copies_mb")
        self.assertEqual((peak["after"], peak["delta"]), ("", ""))
        self.assertTrue(any(r["metric"] == "avg_fps" and r["delta"] == "3.1" for r in rows))
        (self.old / "log.txt").write_text("only malformed lines")
        self.assertEqual(len(self.report(1)), 10)

    def test_incomplete_or_crashed_pairs_do_not_emit_comparisons(self):
        self.make(self.right, result="timeout")
        self.assertEqual(self.report(1)[0]["status"], "incomplete")
        self.make(self.right)
        (self.new / "crashes.log").write_text("private")
        rows = self.report(1)
        self.assertEqual([(r["status"], r["metric"]) for r in rows], [("crash_log", "")])

    def test_unmatched_route_and_markers(self):
        (self.new / "route.txt").write_text("a different private route")
        self.assertEqual(self.report(1)[0]["status"], "different_route")
        (self.new / "route.txt").unlink()
        self.assertEqual(self.report(1)[0]["status"], "missing_route")
        self.make(self.right, label="different")
        self.assertEqual(self.report(1)[0]["status"], "different_segments")

    def test_windows_powershell_log_and_disjoint_counter_coverage(self):
        (self.new / "log.txt").write_text(trace(card="frame generation 64"), encoding="utf-16")
        data = self.report()
        frame = next(row for row in data if row["metric"] == "peak_framegen_mb")
        self.assertEqual((frame["before"], frame["after"], frame["delta"]), ("", "64", ""))
        self.assertEqual(next(row["after"] for row in data if row["metric"] == "samples"), "1")

    def test_empty_routes_have_no_comparable_inputs(self):
        for folder in (self.old, self.new):
            (folder / "route.txt").write_bytes(b"")
        self.assertEqual(self.report(1)[0]["status"], "missing_route")

    def test_runs_without_summary_rows_are_visible(self):
        (self.right / "unreported-2").mkdir()
        rows = self.report(1)
        self.assertEqual((rows[-1]["run"], rows[-1]["status"]), ("2", "missing_run"))
        (self.left / "unreported-2").mkdir()
        self.assertEqual(self.report(1)[-1]["status"], "incomplete")

    def test_rejects_bad_numbers_and_path_components(self):
        self.make(self.right, fps="NaN")
        self.assertEqual(self.report(1)[0]["status"], "bad_timing")
        self.make(self.right, scene="../secret-run")
        self.assertEqual(self.report(2), [])

    def test_rejects_ambiguous_columns_and_truncated_csv(self):
        path = self.right / "summary.csv"
        header = "Scene,Run,Result,Segment,Frames,AvgFps,Low1Fps,Low01Fps,LongestMs"
        row = "=secret-run,1,done,start,1000,60.1,50,45,20"
        for text in [header + ",Result\n" + row + ",done",
                     header + "\n" + row + ",private", header + '\n"private']:
            path.write_text(text, encoding="utf-8")
            self.assertEqual(self.report(2), [])

    def test_does_not_compare_a_batch_to_itself(self):
        self.left = self.right
        self.assertEqual(self.report(2), [])


if __name__ == "__main__":
    unittest.main()
