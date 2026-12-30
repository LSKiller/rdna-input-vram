# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the recorded allocation data without a GPU or a timing threshold."""
from collections import Counter
import csv
from itertools import product
from pathlib import Path
import unittest


DATA = Path(__file__).resolve().parents[1] / "prewarm"
RX = "AMD Radeon RX 9070 XT"
UMA = "AMD Radeon(TM) Graphics"
MIB = 1 << 20
ALL = (240, 20, 144)
NONE = (0, 0, 0)
# Held lists, extra lists, requested MiB, enabled, expected free pool on UMA.
CASES = {
    "worker_default": (0, 32, 0, 1, ALL),
    "worker_room": (0, 32, 4096, 1, ALL),
    "worker_medium": (0, 32, 512, 1, (240, 20, 12)),
    "worker_low": (0, 32, 256, 1, (24, 0, 0)),
    "worker_min": (0, 32, 128, 1, NONE),
    "worker_disabled": (0, 32, 256, 0, NONE),
    "normal": (0, 0, 0, 1, ALL),
    "next": (24, 32, 0, 1, ALL),
    "room": (0, 32, 1024, 1, ALL),
    "low": (0, 32, 256, 1, (24, 0, 0)),
    "low_held": (24, 32, 256, 1, NONE),
    "target": (24, 32, 512, 1, (240, 0, 0)),
    "large": (0, 200, 512, 1, (240, 20, 12)),
    "cross": (0, 32, 640, 1, (240, 20, 132)),
    "no_room": (0, 32, 128, 1, NONE),
    "disabled": (24, 32, 256, 0, NONE),
}


class Prewarm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (DATA / "startup.csv").open(newline="", encoding="utf-8") as f:
            cls.rows = list(csv.DictReader(f))

    def test_population(self):
        actual = Counter((r["adapter"], r["case"], int(r["repeat"])) for r in self.rows)
        self.assertEqual(actual, Counter(product((RX, UMA), CASES, range(1, 9))))
        for r in self.rows:
            self.assertEqual(r["order"], "AB" if int(r["repeat"]) % 2 else "BA")
            self.assertEqual(tuple(int(r[c]) for c in ("held", "extra", "cap", "prewarm")), CASES[r["case"]][:4])

    def test_pools_and_allocations(self):
        for r in self.rows:
            held, extra, _, enabled, expected = CASES[r["case"]]
            unified = r["adapter"] == UMA
            for side in "ab":
                values = {k[:-2]: int(v) for k, v in r.items() if k.endswith("_"+side)}
                pool = expected if side == "b" and unified else ALL if enabled else NONE
                self.assertEqual(tuple(values[k] for k in ("direct", "copy", "bulk")), pool)
                direct, copy, bulk = pool
                self.assertEqual(values["ready"], held + max(direct, extra))
                # Measured costs on these two devices, specific to this capture.
                local = ((direct + bulk)*17*(MIB//16) + copy*MIB) if unified else 0
                shared = 0 if unified else sum(pool)*MIB
                self.assertEqual(values["local_delta"], local)
                self.assertEqual(values["shared_delta"], shared)
                missing = max(0, extra - direct)
                local += (missing*17+18)*(MIB//16) if unified else MIB
                shared += 0 if unified else missing*MIB
                self.assertEqual(values["end_local_delta"], local)
                self.assertEqual(values["end_shared_delta"], shared)
                self.assertGreaterEqual(values["warm_ns"], 0)
                self.assertGreaterEqual(values["load_ns"], 0)


if __name__ == "__main__":
    unittest.main()
