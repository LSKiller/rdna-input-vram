import unittest

from vram import samples, summary


class LogTests(unittest.TestCase):
    def test_budget_is_paired_with_the_same_sample(self):
        rows = list(samples([
            "card memory summary pools=Copies 512, AliasPool 1200 card_mb=7000 budget_mb=7050",
            "card memory summary pools=AliasPool 1800, FrameGen 200 card_mb=6970 budget_mb=6800",
        ]))
        totals = summary(rows)
        self.assertEqual(totals["min_headroom_mb"], -170)
        self.assertEqual(totals["over_budget_samples"], 1)
        self.assertEqual(totals["peak_card_mb"], 7000)
        self.assertEqual(totals["first_alias_mb"], 1200)
        self.assertEqual(totals["last_alias_mb"], 1800)

    def test_skip_truncated_and_unrelated_records(self):
        self.assertEqual(list(samples([
            "card memory summary card_mb=1234 pool_budget_mb=5000",
            "streaming pressure card_mb=12 budget_mb=42",
            "card memory summary budget_mb=5000",
        ])), [])

    def test_ansi_missing_pools_and_budget_equality(self):
        rows = list(samples([
            "card memory summary \x1b[3mcard_mb\x1b[0m=12 budget_mb=12 pool_budget_mb=20",
        ]))
        self.assertEqual(summary(rows)["over_budget_samples"], 0)
        self.assertIsNone(summary(rows)["peak_alias_mb"])
        self.assertEqual(rows[0]["budget_mb"], 12)

    def test_no_free_text_is_preserved(self):
        row, = samples(["card memory summary name=private card_mb=0 budget_mb=20 pools=AliasPool 0"])
        self.assertEqual(row, {"card_mb": 0, "budget_mb": 20, "headroom_mb": 20, "AliasPool": 0})

    def test_outside_bytes_can_return_to_zero_after_a_layout_change(self):
        prefix = "card memory summary card_mb=5500 budget_mb=6400 alias_cached_mb=990 "
        rows = list(samples([
            prefix + "alias_layouts_made=1 alias_outside_mb=0 placed_evicted_held=2",
            prefix + "alias_layouts_made=2 alias_outside_mb=256",
            prefix + "alias_layouts_made=2 alias_outside_mb=0",
        ]))
        self.assertEqual(rows[1]["alias_cached_mb"], 990)
        self.assertEqual(rows[1]["alias_layouts_made"], 2)
        self.assertEqual(rows[0]["placed_evicted_held"], 2)
        self.assertEqual(summary(rows)["peak_outside_mb"], 256)
        self.assertEqual(summary(rows)["last_outside_mb"], 0)

    def test_busy_or_older_sample_does_not_invent_zero(self):
        rows = list(samples([
            "card memory summary card_mb=4700 budget_mb=5000 alias_outside_mb=512",
            "card memory summary card_mb=4600 budget_mb=5000 pools=AliasPool 1200",
        ]))
        self.assertEqual(summary(rows)["layout_samples"], 1)
        self.assertEqual(summary(rows)["peak_outside_mb"], 512)
        self.assertIsNone(summary(rows)["last_outside_mb"])


if __name__ == "__main__":
    unittest.main()
