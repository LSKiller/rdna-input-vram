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


if __name__ == "__main__":
    unittest.main()
