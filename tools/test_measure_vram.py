# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for the paired build helper."""
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import measure_vram as m


class PairedBuilds(unittest.TestCase):
    def setUp(self):
        stack = tempfile.TemporaryDirectory()
        self.addCleanup(stack.cleanup)
        self.root = Path(stack.name).resolve()
        src = self.root / "source repo"
        manifest = src / "crates/larp-gpu/Cargo.toml"
        manifest.parent.mkdir(parents=True)
        manifest.touch()
        self.src = src
        self.out = self.root / "capture"
        self.common = ["--source", str(src), "--output", str(self.out), "--adapter", "GPU A"]

    def reject(self, args):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as failure:
            m.parse(args)
        self.assertEqual(failure.exception.code, 2)

    def test_default_profiles_and_multiple_devices(self):
        self.assertEqual(m.parse(["startup", *self.common]).profile, "test")
        args = m.parse(["dxr", *self.common, "--adapter", "GPU B"])
        self.assertEqual((args.profile, args.adapter, args.repeats), ("release", ["GPU A", "GPU B"], 8))
        self.assertFalse(self.out.exists())
        self.assertTrue(m.parse(["dxr", *self.common, "--timestamps"]).timestamps)
        self.reject(["startup", *self.common, "--timestamps"])

    def test_same_queue_needs_dxr_timestamps(self):
        args = m.parse(["dxr", *self.common, "--same-queue"])
        self.assertTrue(args.same_queue and args.timestamps)
        self.reject(["startup", *self.common, "--same-queue"])

    def test_same_queue_workflow_without_running_gpu_programs(self):
        calls = []

        def simulate(command, cwd, env, capture=False):
            calls.append((Path(cwd).name, list(map(str, command))))
            if command[:2] == ["git", "write-tree"]:
                return m.ORIGINAL if Path(cwd).name == "a" else m.TESTS["dxr"][-1]
            return None

        bins = [self.root / name for name in ("upstream", "reuse", "two-recordings")]
        argv = ["measure_vram.py", "dxr", *self.common, "--adapter", "GPU B", "--same-queue"]
        with (patch.object(m.sys, "argv", argv), patch.object(m.shutil, "which", return_value=__file__),
              patch.object(m, "run", side_effect=simulate), patch.object(m, "build", side_effect=bins) as build,
              patch.object(m.subprocess, "run", side_effect=AssertionError("unexpected external process")),
              patch("builtins.print")):
            m.main()
        self.assertEqual([c.args[0].name for c in build.call_args_list], ["a", "b", "b"])
        timed = [(tree, Path(cmd[-1]).name) for tree, cmd in calls if cmd[-1].endswith("timestamps.patch")]
        self.assertEqual(timed, [("a", "timestamps.patch"), ("b", "timestamps.patch")])
        process, control, paired = calls[-3:]
        self.assertEqual(control[0], "b")
        self.assertEqual(Path(control[1][-1]).name, "same-queue.patch")
        self.assertEqual(Path(process[1][2]).name, "dxr_compare.py")
        self.assertEqual(process[1][3:5], list(map(str, bins[:2])))
        self.assertIn("--timestamps", process[1])
        self.assertEqual(Path(paired[1][2]).name, "same_queue.py")
        self.assertEqual(paired[1][3:5], [str(bins[2]), str(self.out / "same-queue.csv")])
        self.assertEqual(paired[1][5:], ["--adapter", "GPU A", "--adapter", "GPU B"])

    def test_invalid_pair_settings(self):
        for option in (["--adapter", " "], ["--adapter", "GPU A"], ["--repeats", "3"], ["--repeats", "0"]):
            self.reject(["dxr", *self.common, *option])

    def test_avoid_the_input_and_existing_output_paths(self):
        self.reject(["startup", *self.common, "--output", str(self.src / "child")])
        self.out.mkdir()
        self.reject(["dxr", *self.common])
        self.assertFalse(any(self.out.iterdir()))

    def test_refuse_redirected_git_index(self):
        with patch.dict(os.environ, GIT_INDEX_FILE=str(self.root / "other")):
            self.reject(["startup", *self.common])

    def test_build_uses_exact_test_artifact_and_profile(self):
        target = self.root / "b"
        target.mkdir()
        binary = target / "gpu-test.exe"
        binary.touch()
        artifact = {"reason": "compiler-artifact", "target": {"name": "larp_gpu"},
                    "executable": str(binary), "profile": {"test": True}}
        with patch.object(m, "run", return_value=json.dumps(artifact)) as run:
            self.assertEqual(m.build(self.src, target, {}, "release"), binary)
            args = run.call_args.args
            self.assertIn("--release", args[0])
            self.assertEqual(args[2]["CARGO_TARGET_DIR"], str(target))
            with self.assertRaises(RuntimeError):
                m.build(self.src, self.root / "other", {}, "test")
            self.assertNotIn("--release", run.call_args.args[0])
        with patch.object(m, "run", return_value="\n".join([json.dumps(artifact)]*2)):
            with self.assertRaises(RuntimeError):
                m.build(self.src, target, {}, "test")

    def test_both_experiments_have_runtime_and_control_files(self):
        for folder, runtime, control, runner, tree in m.TESTS.values():
            root = m.REVIEW / folder
            self.assertRegex(tree, r"^[0-9a-f]{40}$")
            self.assertNotEqual(tree, m.ORIGINAL)
            self.assertTrue((root / runtime).is_file())
            self.assertTrue((root / "control" / control).is_file())
            self.assertTrue((root / "control" / runner).is_file())
        for name in ("query.hlsl", "same_queue.py", "timestamps.patch", "same-queue.patch"):
            self.assertTrue((m.REVIEW / "rt-scratch/control" / name).is_file())


if __name__ == "__main__":
    unittest.main()
