# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a pair of disposable local checkouts and compare one VRAM change."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


REVIEW = Path(__file__).resolve().parents[1]
UPSTREAM = "5564fcdbd3b48e52b9ccdd1167502db2a4d4c854"
ORIGINAL = "1da492158c59f31829b135e7b9c50c2a4a5f06b4"
TESTS = {
    "startup": (
        "prewarm", "0030-budget.patch", "warm-control.patch", "warm_compare.py",
        "55b5bd9d9bc32ad95b1c71c31e9ff54a3101607c",
    ),
    "dxr": (
        "rt-scratch", "0031-rt-scratch.patch", "rt-control.patch", "dxr_compare.py",
        "c790bd2c6d5ac6ec0c18015046494b15f84eb57d",
    ),
}


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=TESTS)
    parser.add_argument("--source", type=Path, default=Path.cwd(), help="local Vodka RDNA repository root")
    parser.add_argument("--output", type=Path, required=True, help="new directory outside the source checkout")
    parser.add_argument("--adapter", required=True, action="append", help="exact DXGI device name, repeatable")
    parser.add_argument("--dxc", help="path to dxc.exe, otherwise use DXC or PATH")
    parser.add_argument("--repeats", type=int, default=8, help="even number of A/B pairs per case and adapter")
    parser.add_argument("--profile", choices=["test", "release"], help="defaults to test for startup and release for DXR")
    parser.add_argument("--timestamps", action="store_true", help="add GPU query timestamps to the DXR test")
    parser.add_argument("--same-queue", action="store_true", help="also time two recordings on one queue (implies --timestamps)")
    args = parser.parse_args(argv)
    args.timestamps = args.timestamps or args.same_queue
    if args.timestamps and args.experiment != "dxr":
        parser.error("--timestamps and --same-queue only apply to dxr")
    if args.repeats < 2 or args.repeats % 2:
        parser.error("--repeats must be a positive even number")
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    args.profile = args.profile or ("release" if args.experiment == "dxr" else "test")
    args.source = args.source.resolve()
    args.output = args.output.resolve()
    if not (args.source / "crates/larp-gpu/Cargo.toml").is_file():
        parser.error("--source must point to a local Vodka RDNA checkout")
    if args.output.exists() or args.output.is_relative_to(args.source):
        parser.error("Choose an unused path outside the source checkout")
    if any(os.environ.get(key) for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")):
        parser.error("Run outside a Git hook with the normal working directory and index")
    return args


def run(cmd, cwd, env, capture=False):
    return subprocess.run(cmd, cwd=cwd, env=env, check=True,
                          stdout=subprocess.PIPE if capture else None,
                          text=True, encoding="utf-8", errors="replace").stdout


def build(tree, target, env, profile):
    settings = dict(env, CARGO_TARGET_DIR=str(target))
    cmd = ["cargo", "test", "--locked", "-p", "larp-gpu", "--lib", "--no-run",
           "--message-format=json-render-diagnostics"]
    if profile == "release":
        cmd.append("--release")
    output = run(cmd, tree, settings, True)
    binaries = []
    for line in output.splitlines():
        item = json.loads(line)
        if (item.get("reason") == "compiler-artifact" and item["target"]["name"] == "larp_gpu"
                and item.get("executable") and item["profile"]["test"]):
            binaries.append(Path(item["executable"]).resolve(strict=True))
    if len(binaries) != 1 or not binaries[0].is_relative_to(target):
        raise RuntimeError(f"Expected one test binary in {target}")
    return binaries[0]


def main():
    args = parse()
    folder, patch, control, runner, expected = TESTS[args.experiment]
    root = REVIEW / folder
    controls = root / "control"
    selector = REVIEW / "tools/d3d12-test-adapter.patch"
    env = dict(os.environ)
    env.setdefault("CARGO_PROFILE_TEST_DEBUG", "0")
    run(["git", "cat-file", "-e", UPSTREAM+"^{commit}"], args.source, env)
    dxc = shutil.which(args.dxc or env.get("DXC") or "dxc")
    if not dxc:
        raise RuntimeError("Set --dxc to the Windows SDK shader compiler")
    env["DXC"] = str(Path(dxc).resolve(strict=True))
    work = args.output
    work.mkdir(parents=True, exist_ok=False)
    tmp = work / "tmp"
    tmp.mkdir()
    env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    if args.experiment == "dxr":
        shader = work / "query.dxil"
        run([env["DXC"], "-T", "cs_6_5", "-E", "main", "-WX", "-Fo", shader, controls / "query.hlsl"], work, env)
        env["RDNA_TRACE_SHADER"] = str(shader)
    binaries = []
    for side in ("a", "b"):
        tree = work / side
        run(["git", "clone", "--local", "--no-hardlinks", "--no-checkout", "--no-tags",
             args.source, tree], work, env)
        run(["git", "checkout", "--detach", UPSTREAM], tree, env)
        if side == "b":
            run(["git", "apply", "--index", "--whitespace=error", root / patch], tree, env)
        actual = run(["git", "write-tree"], tree, env, True).strip()
        if actual != (ORIGINAL if side == "a" else expected):
            raise RuntimeError(f"Unexpected runtime tree for {side} ({actual})")
        print(f"Verified {side} before instrumentation ({actual})", flush=True)
        run(["git", "apply", "--whitespace=error", controls / control, selector], tree, env)
        if args.timestamps:
            run(["git", "apply", "--whitespace=error", controls / "timestamps.patch"], tree, env)
        binaries.append(build(tree, work / ("target-" + side), env, args.profile))
    adapters = [arg for device in args.adapter for arg in ("--adapter", device)]
    output = work / (args.experiment + ".csv")
    timing = ["--timestamps"] if args.timestamps else []
    run([sys.executable, "-B", controls / runner, *binaries, output, "--repeats", str(args.repeats),
         *adapters, *timing], work / "b", env)
    print(f"Measurements saved in {output}", flush=True)
    if args.same_queue:
        tree = work / "b"
        run(["git", "apply", "--whitespace=error", controls / "same-queue.patch"], tree, env)
        binary = build(tree, work / "target-b", env, args.profile)
        output = work / "same-queue.csv"
        run([sys.executable, "-B", controls / "same_queue.py", binary, output, *adapters], tree, env)
        print(f"Queue measurements saved in {output}")


if __name__ == "__main__":
    main()
