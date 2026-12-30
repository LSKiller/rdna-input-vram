"""Synthetic fixtures mirror hostmem::line and cardmem::summary on the reviewed base."""

import csv
import io
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from vram import COLUMNS, HOST_COLUMNS, POOLS, host_samples, main, samples, summary


SYSTEM = ("the system's count: the card's own memory in use 7990 of a budget of 8100, "
          "the PC's shared with the card in use 400 of 12000; on the card and in no pool "
          "(the runtime's and the driver's, DLSS's, the swap chain, pipelines, descriptor heaps): -10")
POLICY = "target 7500 of a budget of 7800 (--card-budget), the use over it by 479"


def trace(card="frame generation 42", pc="upload, staging 24", system=SYSTEM, policy=POLICY, event=False):
    crossing = ", as the card's use passes its budget" if event else ""
    return (
        f"INFO GPU: the layer's memory on the host device, MB{crossing}: on the card 8000: {card}; "
        f"free in the layer's heaps there 7 (of it in the streamed textures' heaps 3); "
        f"in the PC's memory 250: {pc}; free in the layer's heaps there 100; {system}; "
        f"the card's budget: {policy}; by class: cache 0, required 0"
    )


class HostLogTests(unittest.TestCase):
    def test_pool_names_with_commas_and_both_locations(self):
        names = ", ".join(f"{p} {i}" for i, p in enumerate(POOLS))
        row, = host_samples([trace(names, names)])
        for i, name in enumerate(POOLS.values()):
            self.assertEqual(row[name], i)
            self.assertEqual(row["pc_" + name], i)
        self.assertEqual((row["free_pc_mb"], row["free_streamed_mb"], row["free_card_mb"]), (100, 3, 7))
        self.assertTrue(row.keys() <= set(HOST_COLUMNS))
        self.assertEqual(len(set(HOST_COLUMNS)), len(HOST_COLUMNS))

    def test_shared_copy_does_not_replace_gpu_copy(self):
        line = trace("streamed textures 13 (kept mip textures 0), title memory copies 22",
                     "title memory copies 100, upload, staging 3, read-backs 5")
        row, = host_samples(["\x1b[32m" + line + "\x1b[0m"])
        self.assertEqual((row["Streamed"], row["kept_mb"], row["Copies"], row["pc_Copies"]), (13, 0, 22, 100))
        self.assertNotIn("Upload", row)
        self.assertNotIn("pc_kept_mb", row)

    def test_budget_and_target_are_independent(self):
        row, = host_samples([trace()])
        self.assertEqual(row["dxgi_local_mb"], 7990)
        self.assertEqual(row["dxgi_budget_mb"], 8100)
        self.assertEqual(row["dxgi_headroom_mb"], 110)
        self.assertEqual(row["effective_budget_mb"], 7800)
        self.assertEqual(row["launch_limited"], 1)
        self.assertEqual(row["target_headroom_mb"], -479)
        self.assertEqual(row["unpooled_mb"], -10)
        self.assertEqual(row["layer_pc_mb"], 250)
        self.assertEqual(row["shared_mb"], 400)
        self.assertEqual(row["shared_budget_mb"], 12000)
        self.assertEqual(row["dxgi_crossing"], 0)

    def test_zero_rounding_still_records_above_target(self):
        row, = host_samples([trace(policy="target 7500 of a budget of 8100, the use over it by 0")])
        self.assertEqual(row["over_target"], 1)
        self.assertEqual(row["target_headroom_mb"], 0)
        self.assertEqual(row["launch_limited"], 0)

    def test_no_dxgi_figures_or_policy(self):
        line = trace("", "", "the system reports no figures",
                     "the system reports no figures, so nothing is bounded")
        row, = host_samples([line])
        totals = summary([row], host=True)
        self.assertNotIn("FrameGen", row)
        self.assertNotIn("dxgi_headroom_mb", row)
        self.assertEqual(totals["samples"], 1)
        self.assertEqual(totals["dxgi_samples"], 0)
        self.assertEqual(totals["target_samples"], 0)
        self.assertIsNone(totals["min_dxgi_headroom_mb"])
        self.assertIsNone(totals["over_dxgi_budget_samples"])
        self.assertIsNone(totals["over_target_samples"])

    def test_sample_pairs_do_not_cross_lines(self):
        second = trace("sharpening 6", "", SYSTEM.replace("7990 of a budget of 8100", "7000 of a budget of 6800"),
                       "target 7420 of a budget of 7700, the use under it by 420", True)
        third = trace("", "", "the system reports no figures", "truncated")
        rows = list(host_samples([trace(), second, third]))
        self.assertEqual(rows[1]["dxgi_crossing"], 1)
        self.assertEqual(rows[1]["target_headroom_mb"], 420)
        self.assertNotIn("target_mb", rows[2])
        totals = summary(iter(rows), host=True)
        self.assertEqual(totals["min_dxgi_headroom_mb"], -200)
        self.assertEqual(totals["over_dxgi_budget_samples"], 1)
        self.assertEqual(totals["peak_dxgi_local_mb"], 7990)
        self.assertEqual(totals["over_target_samples"], 1)
        self.assertEqual(totals["peak_sharpen_mb"], 6)
        self.assertEqual(totals["peak_framegen_mb"], 42)
        self.assertEqual(totals["dxgi_samples"], 2)

    def test_incomplete_or_ambiguous_mandatory_fields(self):
        lines = [trace("frame generation 10, frame generation 7"), trace("frame generation 1, "),
                 trace("frame generation -4"), trace("sharpening 4 (kept mip textures 9)"),
                 trace("streamed textures " + "9" * 10000), trace() + trace(), trace()[:118],
                 trace() + "; the card's budget: " + POLICY,
                 trace(system=SYSTEM.replace("7990", "7990.25")), trace(system="broken"),
                 trace("alias pool, shared 2, read-backs"), "card memory summary card_mb=0 budget_mb=1"]
        self.assertEqual(list(host_samples(lines)), [])


class SummaryAndCliTests(unittest.TestCase):
    def test_all_summary_pools_and_counters(self):
        pools = ", ".join(f"{p} {i}" for i, p in enumerate(POOLS.values()))
        line = ("card memory summary placed_textures=1 idle_lists=42 ram_mb=777 " +
                f"pools={pools} card_mb=50 budget_mb=53 pool_budget_mb=44 refused=7 pipelines=190")
        row, = samples([line])
        self.assertEqual([row[p] for p in POOLS.values()], list(range(len(POOLS))))
        self.assertEqual((row["pipelines"], row["refused"], row["idle_lists"], row["placed_textures"]), (190, 7, 42, 1))
        self.assertEqual(summary([row])["peak_ram_mb"], 777)
        self.assertTrue(row.keys() <= set(COLUMNS))
        self.assertEqual(len(set(COLUMNS)), len(COLUMNS))

    def test_ignore_unrelated_prefix_and_do_not_join_two_lines(self):
        message = "card memory summary card_mb=1 budget_mb=7 pools=Copies 1"
        row, = samples(["FrameGen 88 " + message, "card memory summary budget_mb=2 " + message])
        self.assertNotIn("FrameGen", row)
        self.assertEqual(row["Copies"], 1)

    def test_reject_ambiguous_or_malformed_numbers(self):
        lines = ["card memory summary budget_mb=10 card_mb=" + bad for bad in
                 ("50,000", "10.0", "2e10", "-4", str(1 << 64), "0" * 8000,
                  "5 card_mb=6", "5 budget_mb=3", "5 pools=Sharpen 1, Sharpen 3")]
        self.assertEqual(list(samples(lines)), [])

    def test_cli_writes_numeric_data_only_with_correct_run_order(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "private-session.log"
            path.write_text("personal-name " + trace() + "\ncard memory summary card_mb=7 budget_mb=9\n" +
                            trace("", "") + "\n", encoding="utf-8-sig")
            for mode in ([], ["--host"]):
                for series in ([], ["--series"]):
                    output = io.StringIO()
                    with redirect_stdout(output):
                        main([*mode, *series, str(path), str(path)])
                    data = output.getvalue()
                    self.assertNotIn("private", data)
                    self.assertNotIn("personal", data)
                    rows = list(csv.DictReader(io.StringIO(data)))
                    self.assertEqual([r["run"] for r in rows], ["1", "1", "2", "2"] if mode and series else ["1", "2"])
                    self.assertTrue(all(re.fullmatch(r"(?:-?[0-9]+)?", v) for r in rows for v in r.values()))
                    if mode and series:
                        self.assertEqual([r["FrameGen"] for r in rows], ["42", "", "42", ""])

    def test_empty_log_errors_do_not_echo_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sensitive-title.log"
            for create in (False, True):
                if create:
                    path.write_text("private\n", encoding="utf-8")
                error = io.StringIO()
                with self.assertRaises(SystemExit), redirect_stderr(error):
                    main(["--host", str(path)])
                self.assertIn("log 1", error.getvalue())
                self.assertNotIn("sensitive-title", error.getvalue())


if __name__ == "__main__":
    unittest.main()
