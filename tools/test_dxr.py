# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the DXR measurements offline. Timing fields are not pass thresholds."""
from collections import Counter
import csv
from itertools import product
from pathlib import Path
import statistics
import unittest


DATA = Path(__file__).resolve().parents[1] / "rt-scratch"
RX = "AMD Radeon RX 9070 XT"
UMA = "AMD Radeon(TM) Graphics"
MIB = 1 << 20

# BLAS count, triangles, layer scratch calls, distinct allocations with reuse,
# original and new live sizes in 64 KiB units, first RX and then UMA.
CASES = {
    "one":       (1, 16384, 1, 1, 35, 35, 46, 46),
    "same":      (16, 524288, 16, 1, 1104, 69, 1456, 91),
    "many":      (32, 1048576, 32, 1, 2208, 69, 2912, 91),
    "down":      (15, 322563, 15, 1, 684, 137, 897, 181),
    "grow":      (7, 119873, 7, 7, 255, 255, 335, 335),
    "mixed":     (12, 237696, 12, 3, 504, 211, 662, 278),
    "scope":     (16, 524288, 16, 1, 1104, 69, 1456, 91),
    "compute":   (16, 524288, 16, 1, 1104, 69, 1456, 91),
    "parallel":  (32, 524288, 32, 4, 1120, 140, 1472, 184),
    "provided":  (6, 98304, 0, 0, 0, 0, 0, 0),
    "interleave":(12, 393216, 6, 1, 414, 69, 546, 91),
    "group":     (16, 262144, 4, 1, 548, 137, 724, 181),
    "group_mix": (32, 262144, 8, 2, 382, 104, 500, 136),
    "wrap":      (16, 1048576, 2, 1, 1024, 512, 1024, 512),
}


def capture(filename):
    with (DATA / filename).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class RecordedDxr(unittest.TestCase):
    def check_run(self, filename, adapters, repeats):
        rows = capture(filename)
        actual = Counter((r["adapter"], r["case"], int(r["repeat"]), int(r["wave"])) for r in rows)
        self.assertEqual(actual, Counter(product(adapters, CASES, range(1, repeats+1), (1, 2))))
        for r in rows:
            builds, triangles, calls, unique, *sizes = CASES[r["case"]]
            self.assertEqual(r["order"], "AB" if int(r["repeat"]) % 2 else "BA")
            self.assertEqual(int(r["builds"]), builds)
            self.assertEqual(int(r["triangles"]), triangles)
            self.assertEqual(r["requested_a"], r["requested_b"])
            self.assertEqual(r["requested_a"], r["allocated_a"])
            self.assertLessEqual(int(r["allocated_b"]), int(r["allocated_a"]))
            self.assertLessEqual(int(r["card_b"]), int(r["card_a"]))
            start = 2 if r["adapter"] == UMA else 0
            for i, side in enumerate("ab"):
                self.assertEqual(int(r["calls_"+side]), calls)
                self.assertEqual(int(r["unique_"+side]), unique if i else calls)
                self.assertEqual(int(r["rays_"+side]), triangles + builds)
                live = int(r["rt_"+side])
                self.assertEqual(live, sizes[start+i] << 16)
                self.assertGreaterEqual(live, int(r["allocated_"+side]))
                self.assertGreaterEqual(int(r["record_ns_"+side]), 0)
                self.assertGreaterEqual(int(r["submit_ns_"+side]), 0)
            if r["case"] in ("parallel", "group_mix"):
                self.assertEqual(r["unique_b"], r["lists"])
        for adapter in adapters:
            for name, rx, uma in (("same", 128, 64), ("many", 256, 192), ("parallel", 128, 64)):
                sample = [r for r in rows if r["adapter"] == adapter and r["case"] == name and r["wave"] == "1"]
                for key in ("card", "local"):
                    saving = [int(r[key+"_a"])-int(r[key+"_b"]) for r in sample]
                    self.assertEqual(statistics.median(saving), (uma if adapter == UMA else rx)*MIB)

    def test_isolated_timestamps(self):
        for file, adapter in (("time-rx.csv", RX), ("time-uma.csv", UMA)):
            rows = capture(file)
            actual = Counter((r["adapter"], r["case"], int(r["repeat"]), int(r["wave"])) for r in rows)
            self.assertEqual(actual, Counter(product((adapter,), CASES, range(1, 9), (1, 2))))
            for r in rows:
                builds, triangles, calls, unique = CASES[r["case"]][:4]
                self.assertEqual(r["order"], "AB" if int(r["repeat"]) % 2 else "BA")
                for i, side in enumerate("ab"):
                    self.assertEqual(int(r["rays_"+side]), builds+triangles)
                    self.assertEqual(int(r["unique_"+side]), unique if i else calls)
                    self.assertGreater(int(r["hz_"+side]), 0)
                    self.assertGreater(int(r["build_ticks_"+side]), 0)
                    self.assertGreaterEqual(int(r["trace_ticks_"+side]), 0)

    def test_shared_queue_order_and_counts(self):
        rows = capture("same-queue.csv")
        keys = Counter((r["adapter"], r["case"], r["allocation"], int(r["round"])) for r in rows)
        self.assertEqual(keys, Counter(product((RX, UMA), CASES, ("AB", "BA"), range(1, 13))))
        for r in rows:
            builds, triangles, calls, unique = CASES[r["case"]][:4]
            self.assertEqual(r["submission"], "AB" if int(r["round"]) % 2 else "BA")
            self.assertEqual(int(r["rays"]), builds+triangles)
            self.assertEqual((int(r["unique_a"]), int(r["unique_b"])), (calls, unique))
            for field in ("hz", "build_a", "build_b"):
                self.assertGreater(int(r[field]), 0)
            for field in ("trace_a", "trace_b"):
                self.assertGreaterEqual(int(r[field]), 0)

    def test_repeated_layout_and_equal_policy_controls(self):
        for file, modes in (("uma-repeat.csv", ("AB",)), ("uma-control.csv", ("AA", "BB"))):
            rows = capture(file)
            actual = Counter((int(r["run"]), r.get("control", "AB"), r["allocation"], int(r["round"]))
                             for r in rows)
            self.assertEqual(actual, Counter(product(range(1, 5), modes, ("AB", "BA"), range(1, 13))))
            for r in rows:
                self.assertEqual((r["adapter"], r["case"]), (UMA, "same"))
                self.assertEqual(r["submission"], "AB" if int(r["round"]) % 2 else "BA")
                self.assertEqual(int(r["rays"]), 524304)
                for side, policy in zip("ab", r.get("control", "AB"), strict=True):
                    self.assertEqual(int(r["unique_"+side]), 16 if policy == "A" else 1)
                    self.assertGreater(int(r["build_"+side]), 0)
                    self.assertGreaterEqual(int(r["trace_"+side]), 0)
                self.assertGreater(int(r["hz"]), 0)

    def test_release_counts_by_first_recording(self):
        rows = [r for f in ("dxr-rx.csv", "dxr-uma.csv") for r in capture(f) if r["wave"] == "1"]
        self.assertEqual(len(rows), 224)
        for key, fewer in (("rt", 176), ("local", 112)):
            delta = [int(r[key+"_a"]) - int(r[key+"_b"]) for r in rows]
            self.assertGreaterEqual(min(delta), 0)
            self.assertEqual(sum(d > 0 for d in delta), fewer)

    def test_test_profile(self):
        self.check_run("dxr-test.csv", (RX, UMA), 2)

    def test_release_discrete(self):
        self.check_run("dxr-rx.csv", (RX,), 8)

    def test_release_unified(self):
        self.check_run("dxr-uma.csv", (UMA,), 8)


if __name__ == "__main__":
    unittest.main()
