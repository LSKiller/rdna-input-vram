"""Cross-check the published 24-26 measurements without a GPU or a game."""

import csv
from collections import Counter
from itertools import product
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
MIB = 1 << 20
DEVICES = {"AMD Radeon RX 9070 XT": "false", "AMD Radeon(TM) Graphics": "true"}


class PublishedMeasurements(unittest.TestCase):
    def pairs(self, filename, repeats, **axes):
        with (ROOT / filename).open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        combinations = list(product(DEVICES, *axes.values()))
        seen = Counter()
        for row in rows:
            self.assertNotIn(None, row)
            self.assertNotIn(None, row.values())
            self.assertEqual(row["uma"], DEVICES[row["adapter"]])
            key = (row["adapter"], *(row[name] for name in axes))
            seen[key, row["pass"]] += 1
        self.assertEqual(seen, Counter(product(combinations, map(str, range(repeats)))))
        orders = Counter(((r["adapter"], *(r[x] for x in axes)), r["order"]) for r in rows)
        for key in combinations:
            for order in ("AB", "BA"):
                self.assertEqual(orders[key, order], repeats // 2, key)
        return rows

    def test_resize_peaks(self):
        for row in self.pairs("raygrid/resize.csv", 4, case="01234567"):
            before, after = int(row["initial_bytes"]), int(row["settled_bytes"])
            changed = (row["width"], row["height"]) != (row["next_width"], row["next_height"])
            self.assertEqual(int(row["created"]), int(changed))
            idle = changed and row["retained"] == "false"
            self.assertEqual(int(row["control_peak_bytes"]), before + after if changed else before)
            saved = int(row["control_peak_bytes"]) - int(row["patch_peak_bytes"])
            self.assertEqual(saved, int(row["saved_bytes"]))
            self.assertEqual(saved, min(before, after) if idle else 0)
            if row["case"] in ("0", "1"):
                self.assertEqual(saved, 8.4375 * MIB)

    def test_cursor_ownership(self):
        released = 0
        for row in self.pairs("livetables/retention.csv", 2, reaper="01", force_upload="01", case="0123456789"):
            old, new = int(row["old_tail_bytes"]), int(row["new_tail_bytes"])
            size = sum(int(row[f"original_after_{p}_bytes"]) for p in ("card", "pc"))
            self.assertTrue(2 * MIB <= size <= 2.5 * MIB)
            self.assertEqual(new, -1 if old < 512 else old)
            self.assertEqual(int(row["checked_bytes"]), 24 * (1, 4, 8, 1, 1, 1, 2, 2, 1, 2)[int(row["case"])])
            for pool in ("card", "pc"):
                held = int(row[f"original_after_{pool}_bytes"])
                self.assertLessEqual(held, int(row[f"busy_{pool}_bytes"]))
                self.assertEqual(int(row[f"patched_after_{pool}_bytes"]), 0 if new == -1 else held)
            if row["force_upload"] == "1":
                self.assertEqual(int(row["busy_card_bytes"]), 0)
            released += int(new == -1)
        self.assertEqual(released, 128)

    def test_guide_reclamation(self):
        sizes = {"1920": (1080, 2.5, 4.5, 54.8125), "2560": (1440, 3.75, 7.5, 97.5),
                 "3840": (2160, 8.4375, 15.9375, 215.625)}
        samples = {"hit": 6, "mask": 6, "both": 6, "all": 16, "active": 16, "short": 5}
        for row in self.pairs("guidecache/pressure.csv", 4, policy=("optional", "full"),
                              batch="01", width=sizes, case=samples):
            height, mask, hit, full = sizes[row["width"]]
            self.assertEqual(int(row["height"]), height)
            self.assertEqual(int(row["samples"]), samples[row["case"]])
            expected = {"mask": mask, "hit": hit, "both": mask + hit, "active": 0, "short": 0,
                        "all": full if row["policy"] == "full" else mask + hit}
            saved = int(row["warm_bytes"]) - int(row["pressure_bytes"])
            self.assertEqual(int(row["warm_bytes"]), full * MIB)
            self.assertEqual(saved, int(row["saved_bytes"]))
            self.assertEqual(saved, expected[row["case"]] * MIB)
            for column, value in row.items():
                if column.endswith("_ns"):
                    self.assertGreaterEqual(int(value), 0)


if __name__ == "__main__":
    unittest.main()
