"""Selection and result checks for the isolated GPU test runner, no device required."""

import os
from pathlib import Path
import unittest
from unittest.mock import patch

from gpu_checks import ADAPTER_CHECKS, CHECKS, DEBUG, FLAGS, LARGE_HEAP, adapter_report, environment, passed, plan


class CheckSelection(unittest.TestCase):
    def test_only_known_cases_run_and_duplicates_are_ignored(self):
        name = CHECKS[0]
        listing = f"unrelated::ignored_benchmark: test\n{name}: test\n{name}: test\n{DEBUG}: test\n"
        self.assertEqual(plan(listing, False, 1), [name])
        self.assertEqual(plan(listing, True, 2), [name, DEBUG])
        self.assertEqual(len(set(CHECKS)), len(CHECKS))
        self.assertNotIn(DEBUG, CHECKS)
        self.assertTrue(set(FLAGS).issubset(CHECKS))

    def test_small_adapter_excludes_only_the_large_tile_check(self):
        listing = "\n".join(f"{case}: test" for case in CHECKS)
        selected = plan(listing, False, len(CHECKS) - 1, skip_large_heap=True)
        self.assertEqual(selected, [case for case in CHECKS if case != LARGE_HEAP])
        self.assertEqual(plan(listing, False, len(CHECKS)), list(CHECKS))

    def test_adapter_subset_requires_a_device_match(self):
        listing = "\n".join(f"{case}: test" for case in CHECKS)
        self.assertEqual(plan(listing, False, len(ADAPTER_CHECKS), adapter_only=True), list(ADAPTER_CHECKS))
        self.assertNotIn(LARGE_HEAP, ADAPTER_CHECKS)
        marker = "rdna_device name=Example GPU dedicated=12345678 uma=false"
        self.assertEqual(adapter_report("test case ... " + marker + "\nok", "Example GPU"), marker)
        with self.assertRaises(RuntimeError):
            adapter_report(marker, "Example")
        with self.assertRaises(RuntimeError):
            adapter_report("test result: ok.", "Example GPU")

    def test_adapter_override_is_local(self):
        binary = Path("target/debug/deps/test.exe")
        with patch.dict(os.environ, {"RDNA_TEST_ADAPTER": "inherited"}):
            self.assertNotIn("RDNA_TEST_ADAPTER", environment(binary, CHECKS[0]))
            env = environment(binary, CHECKS[0], "Example GPU")
            self.assertEqual(env["RDNA_TEST_ADAPTER"], "Example GPU")
            self.assertEqual(os.environ["RDNA_TEST_ADAPTER"], "inherited")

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
