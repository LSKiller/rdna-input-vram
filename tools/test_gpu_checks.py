"""Selection and result checks for the isolated GPU test runner, no device required."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch

from gpu_checks import CHECKS, DEBUG, FLAGS, environment, passed, plan


class CheckSelection(unittest.TestCase):
    def test_only_known_cases_run_and_duplicates_are_ignored(self):
        name = CHECKS[0]
        listing = f"unrelated::ignored_benchmark: test\n{name}: test\n{name}: test\n{DEBUG}: test\n"
        self.assertEqual(plan(listing, False, 1), [name])
        self.assertEqual(plan(listing, True, 2), [name, DEBUG])
        self.assertEqual(len(set(CHECKS)), len(CHECKS))
        self.assertNotIn(DEBUG, CHECKS)
        self.assertTrue(set(FLAGS).issubset(CHECKS))

    def test_missing_and_unexpected_counts_stop_the_run(self):
        with self.assertRaises(RuntimeError):
            plan("other: test\n", False, None)
        with self.assertRaises(RuntimeError):
            plan(CHECKS[0] + ": test\n", False, 18)
        with self.assertRaises(RuntimeError):
            plan(CHECKS[0] + ": test\n", True, None)

    def test_flags_are_per_process(self):
        binary = Path("target/debug/deps/test.exe")
        original = {key: "unchanged" for key, _ in FLAGS.values()}
        with patch.dict(os.environ, original):
            for name in CHECKS:
                child = environment(binary, name)
                for key in original:
                    expected = dict([FLAGS[name]]).get(key) if name in FLAGS else None
                    self.assertEqual(child.get(key), expected)
                    self.assertEqual(os.environ[key], original[key])

    def test_only_the_requested_test_can_pass(self):
        name = CHECKS[0]
        text = f"test {name} ... ok\ntest result: ok. 1 passed; 0 failed; 0 ignored\n"
        self.assertTrue(passed(name, 0, text))
        self.assertFalse(passed(CHECKS[1], 0, text))
        self.assertFalse(passed(name, 1, text))
        self.assertFalse(passed(name, 0, text.replace("1 passed", "0 passed")))
        self.assertFalse(passed(name, 0, text.replace(name, name + "_other")))


if __name__ == "__main__":
    unittest.main()
