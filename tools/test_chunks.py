# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate the public GPU captures on any machine, independent of the runners."""
from collections import Counter
import csv
from itertools import product
from pathlib import Path
import unittest


DATA = Path(__file__).resolve().parents[1] / "chunks"
RX = "AMD Radeon RX 9070 XT"
UMA = "AMD Radeon(TM) Graphics"
FIRST = 256 << 10
CHUNK = 4 << 20

# Entries, samples checked in each wave, additional 4 MiB chunks before and after.
SCRATCH = {
    "short": (128, 5, 0, 0),
    "small": (768, 16, 1, 0),
    "reverse": (768, 16, 1, 0),
    "wider": (768, 16, 1, 0),
    "grouped": (768, 16, 0, 0),
    "aligned": (768, 16, 1, 1),
    "large": (10000, 122, 2, 1),
    "boundary": (16384, 187, 2, 2),
}
# 64 KiB tiles, original regions, regions using a single heap.
TILES = {
    "single": (1, 1, 1),
    "eight": (8, 8, 1),
    "cross": (96, 96, 1),
    "overlap": (48, 48, 3),
    "positions": (128, 8, 1),
    "geometry": (256, 4, 1),
    "graphics": (256, 4, 1),
}


class ChunkCaptures(unittest.TestCase):
    def capture(self, filename, devices, repeats, **axes):
        with (DATA / filename).open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        seen = Counter()
        for row in rows:
            self.assertNotIn(None, row)
            self.assertNotIn(None, row.values())
            index = int(row["repeat"])
            self.assertEqual(row["order"], "AB" if index % 2 else "BA")
            seen[(row["adapter"], index, *(row[name] for name in axes))] += 1
        self.assertEqual(seen, Counter(product(devices, range(1, repeats + 1), *axes.values())))
        return rows

    def scratch(self, path, devices, repeats, upload):
        rows = self.capture(path, devices, repeats, trace=SCRATCH, queue=("graphics", "compute"), wave="012")
        for r in rows:
            total, samples, old, new = SCRATCH[r["trace"]]
            self.assertEqual((int(r["pairs"]), int(r["samples"])), (total, samples))
            self.assertEqual(r["mapped"], "true")  # Device capability, even with forced fallback.
            for suffix, chunks in (("a", old), ("b", new)):
                size = FIRST + CHUNK * chunks
                self.assertEqual(int(r["kept_" + suffix]), size)
                self.assertEqual(int(r["card_" + suffix]), 0 if upload else size)
                self.assertEqual(int(r["pc_" + suffix]), size if upload else 0)
                self.assertGreater(int(r["ns_" + suffix]), 0)
        self.assertEqual(len(rows), 384)
        self.assertEqual(sum(int(r["samples"]) for r in rows), 18912)
        self.assertEqual(sum(int(r["pairs"]) for r in rows), 1456896)
        self.assertEqual(Counter(int(r["kept_a"]) - int(r["kept_b"]) for r in rows), {0: 192, CHUNK: 192})

    def test_scratch_dedicated(self):
        self.scratch("scratch-rx.csv", (RX,), 8, False)

    def test_scratch_unified(self):
        self.scratch("scratch-uma.csv", (UMA,), 8, False)

    def test_scratch_system_upload(self):
        self.scratch("scratch-upload.csv", (RX, UMA), 4, True)

    def lists(self, path, warm):
        rows = self.capture(path, (RX, UMA), 8, trace=("small", "grouped"), lists=("1", "8", "24"))
        for r in rows:
            n = int(r["lists"])
            fixed = n == 24 and r["adapter"] == UMA
            for side in "ab":
                size = n * (FIRST + (CHUNK if r["trace"] == "small" and side == "a" else 0))
                self.assertEqual(int(r["pool_" + side]), size)
                self.assertEqual(int(r["active_" + side]), size)
                residual = int(r["trimmed_" + side])
                self.assertEqual(residual, (521359360 if warm else 72568832) if fixed else 0)
                self.assertEqual(int(r["reset2_" + side]), size + residual)
                for stage in ("reset", "reuse"):
                    usage = int(r[stage + "_" + side])
                    self.assertGreaterEqual(usage, size)
                    self.assertLessEqual(usage, size + residual)
                    if not warm or not fixed:
                        self.assertEqual(usage, size + residual)
        self.assertEqual(sum(int(r["lists"]) for r in rows), 1056)

    def test_simultaneous_lists(self):
        self.lists("lists.csv", True)

    def test_simultaneous_lists_without_allocator_prewarm(self):
        self.lists("lists-no-prewarm.csv", False)

    def tiles(self, path, small):
        rows = self.capture(path, (RX, UMA), 8, trace=TILES)
        for r in rows:
            tiles, old, new = TILES[r["trace"]]
            split = (small or r["adapter"] == UMA) and r["trace"] in ("cross", "positions")
            self.assertEqual(int(r["calls"]), 2 if split else 1)
            self.assertEqual(int(r["tiles"]), tiles)
            self.assertEqual(int(r["regions_a"]), old)
            self.assertEqual(int(r["regions_b"]), 2 if split else new)
            for column in ("map_ns_a", "map_ns_b", "submit_ns_a", "submit_ns_b"):
                self.assertGreater(int(r[column]), 0)
        self.assertEqual(sum(int(r["tiles"]) for r in rows), 12688)
        self.assertEqual(sum(int(r["regions_a"]) > int(r["regions_b"]) for r in rows), 96)

    def test_mapping_default(self):
        self.tiles("order-default.csv", False)

    def test_mapping_small_heaps(self):
        self.tiles("order-small.csv", True)


if __name__ == "__main__":
    unittest.main()
