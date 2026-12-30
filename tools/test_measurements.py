"""Cross-check the published 24-27 measurements without a GPU or a game."""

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

    def test_timed_guide_submissions(self):
        phases = {"normal": 6, "mask": 6, "hit": 6, "repeated": 6, "recover": 1, "both": 6}
        expected = list(product(DEVICES, ("base", "next", "all"), "01"))
        samples = [(phase, str(i)) for phase, n in phases.items() for i in range(1, n + 1)]
        with (ROOT / "guidecache/submissions.csv").open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), len(expected) * len(samples))
        drops = []
        for config in expected:
            run = [r for r in rows if (r["adapter"], r["source"], r["sweep"]) == config]
            self.assertEqual([(r["phase"], r["sample"]) for r in run], samples)
            previous = 0
            for row in run:
                self.assertEqual(row["uma"], DEVICES[row["adapter"]])
                stamp = int(row["elapsed_ms"])
                self.assertGreaterEqual(stamp - previous, 1000)
                previous = stamp
                phase = row["phase"]
                over = phase not in ("normal", "recover")
                self.assertEqual(int(row["dxgi_used_bytes"]) > int(row["layer_budget_bytes"]), over)
                self.assertEqual(int(row["layer_budget_bytes"]) == MIB, over)
                remaining = 54.8125
                if row["source"] != "base" and row["sample"] == "6" and phase in ("mask", "hit", "both"):
                    remaining = {"mask": 52.3125, "hit": 50.3125, "both": 47.8125}[phase]
                    drops.append(int(row["interval_ms"]))
                self.assertEqual(int(row["remaining_bytes"]), remaining * MIB)
        self.assertEqual((len(drops), min(drops), max(drops)), (24, 5257, 5273))

    def test_idle_heap_pairs(self):
        released = 0
        for mode in ("packed", "separate", "refused"):
            with (ROOT / f"ownedtail/{mode}.csv").open(encoding="utf-8", newline="") as source:
                rows = list(csv.DictReader(source))
            expected = product(DEVICES, "01", ("AB", "BA"), "0123", "01", ("1", "2", "4", "5", "16"))
            fields = ("adapter", "worker", "order", "pass", "recovered", "copies")
            self.assertEqual(Counter(tuple(r[k] for k in fields) for r in rows), Counter(expected))
            for row in rows:
                self.assertEqual(row["uma"], DEVICES[row["adapter"]])
                self.assertEqual(row["mode"], mode)
                self.assertEqual(int(row["copy_bytes"]), 65536)
                n = int(row["copies"])
                trimmed = n <= (4 if mode == "packed" else 1)
                released += int(trimmed)
                self.assertEqual(int(row["original_idle_bytes"]), 16 * MIB)
                self.assertEqual(int(row["patch_idle_bytes"]), 0 if trimmed else 16 * MIB)
                self.assertEqual(int(row["original_placements"]), n)
                fallback = trimmed and row["recovered"] == "0"
                self.assertEqual(int(row["patch_placements"]), 0 if fallback else n)
                for side in ("original", "patch"):
                    self.assertGreaterEqual(int(row[f"{side}_settled_ns"]), int(row[f"{side}_trim_ns"]))
                    self.assertGreater(int(row[f"{side}_refill_ns"]), 0)
                    self.assertGreaterEqual(int(row[f"{side}_drop_ns"]), 0)
        self.assertEqual(released, 320)

    def test_idle_heap_submissions(self):
        with (ROOT / "ownedtail/submissions.csv").open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertEqual(len(rows), 96)
        for adapter, packed, variant in product(DEVICES, "01", ("original", "patch")):
            run = [r for r in rows if (r["adapter"], r["packed"], r["source"]) == (adapter, packed, variant)]
            self.assertEqual([int(r["step"]) for r in run], list(range(1, 13)))
            prev = 0
            for index, row in enumerate(run, 1):
                self.assertEqual(row["uma"], DEVICES[adapter])
                self.assertEqual(int(row["worker"]), 1 - int(packed))
                self.assertEqual(row["order"], "AB" if (packed == "1") == (row["uma"] == "true") else "BA")
                self.assertGreater(int(row["submit_us"]), 0)
                stamp = int(row["since_start_ms"])
                self.assertGreaterEqual(stamp - prev, 1000)
                prev = stamp
                self.assertGreater(int(row["dxgi_used_before_bytes"]), MIB)
                freed = index >= 11 and variant == "patch"
                self.assertEqual(int(row["slab_after_bytes"]), 0 if freed else 16 * MIB)
            observed = int(run[10]["dxgi_used_before_bytes"]) - int(run[11]["dxgi_used_before_bytes"])
            self.assertEqual(observed, 16 * MIB if variant == "patch" else 0)
            self.assertGreaterEqual(int(run[10]["since_start_ms"]) - int(run[0]["since_start_ms"]), 10000)

    def test_window_requests(self):
        requests = ((65536,) * 4, (131072, 131072), (196608, 65536), (196608,),
                    (196609,), (262144,), (327680,), (262144,))
        with (ROOT / "ownedtail/windows.csv").open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        fields = ("adapter", "order", "pass", "recovered", "case")
        expected = product(DEVICES, ("AB", "BA"), "0123", "01", "01234567")
        self.assertEqual(Counter(tuple(r[k] for k in fields) for r in rows), Counter(expected))
        for row in rows:
            self.assertEqual(row["uma"], DEVICES[row["adapter"]])
            case = int(row["case"])
            lengths = tuple(map(int, row["requests_bytes"].split("+")))
            self.assertEqual(lengths, requests[case])
            gap = int(row["gap_bytes"])
            self.assertEqual(gap, 65536 * (5 if case == 7 else 4))
            size = sum((n + 65535) // 65536 * 65536 for n in lengths)
            for side in ("original", "patch"):
                trim = side == "patch" and case != 7
                fallback = row["recovered"] == "0" and (trim or size > gap)
                small = sum(n <= 196608 for n in lengths)
                self.assertEqual(int(row[f"{side}_idle_bytes"]), 0 if trim else 16 * MIB)
                self.assertEqual(int(row[f"{side}_placed_bytes"]), 0 if fallback else size)
                self.assertEqual(int(row[f"{side}_packed"]), small if fallback else 0)
                self.assertEqual(int(row[f"{side}_committed"]), len(lengths) - small if fallback else 0)
                base = int(row[f"{side}_initial_bytes"])
                self.assertEqual(int(row[f"{side}_final_bytes"]), base if fallback else base + 16 * MIB)
                self.assertGreaterEqual(int(row[f"{side}_live_bytes"]), int(row[f"{side}_final_bytes"]))
                self.assertGreater(int(row[f"{side}_refill_ns"]), 0)

    def test_idle_heap_after_recovery_on_pr67(self):
        unit = 65536
        shapes = ((1,), (1,), (1, 1, 1, 1), (2, 2), (4,), (5,), (1,) * 5, (1,) * 16,
                  (1, 16), (1, 4), (1, 3, 16), (16,) * 8)
        with (ROOT / "ownedtail/recovery.csv").open(encoding="utf-8", newline="") as source:
            rows = list(csv.DictReader(source))
        columns = ("device", "packing", "order", "repeat", "case", "source")
        expected = product(("card", "uma"), "01", ("AB", "BA"), "01", map(str, range(len(shapes))), "AB")
        self.assertEqual(Counter(tuple(r[k] for k in columns) for r in rows), Counter(expected))
        for row in rows:
            packed = row["packing"] == "1"
            original = row["source"] == "A"
            gap = 4 if packed else 1
            shape = shapes[int(row["case"])]
            total = sum(shape)
            self.assertEqual(int(row["gap"]), gap * unit)
            self.assertEqual(int(row["requested"]), total * unit)
            self.assertEqual(int(row["idle"]), 16 * MIB if original else 0)
            used = 0
            fallback = ()
            if original and shape[0] <= gap < total:
                for index, n in enumerate(shape):
                    if used + n > gap:
                        fallback = shape[index:]
                        break
                    used += n
            self.assertEqual(int(row["slab"]), (used if fallback else total) * unit)
            self.assertEqual(int(row["packed"]), sum(n <= 3 for n in fallback) if packed else 0)
            keeps_large = not (original and (total == gap or fallback))
            large = 16 * MIB if keeps_large else 0
            tail = int(row["end"]) - large
            self.assertIn(tail, (0, 4 * unit, 8 * unit) if packed else (0,))
            self.assertGreaterEqual(int(row["live"]), int(row["end"]))
            self.assertGreaterEqual(int(row["batch_ns"]), int(row["first_ns"]))
            self.assertGreater(int(row["first_ns"]), 0)
            self.assertGreaterEqual(int(row["drop_ns"]), 0)
            self.assertGreaterEqual(int(row["release_ns"]), 0)
        pairs = {}
        for row in rows:
            case = tuple(row[name] for name in columns[:-1])
            pairs.setdefault(case, {})[row["source"]] = int(row["end"])
        differences = Counter(pair["B"] - pair["A"] for pair in pairs.values())
        self.assertEqual(differences, {16 * MIB: 76, 16 * MIB - 4 * unit: 52, 0: 44, -4 * unit: 20})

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
