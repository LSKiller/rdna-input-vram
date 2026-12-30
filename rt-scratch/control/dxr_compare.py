# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare recording-local DXR scratch with identical synthetic geometry."""
import argparse
import csv
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import gpu_checks as gpu

TEST = "rt::scratch_probe::trace_rehydrated"
# Lists, builds per coalesced call (0 = synchronous), supply every nth scratch
# buffer outside the layer, compute list, scoped barriers, triangles per BLAS.
CASES = {
    "one":       (1, 0, 0, 0, 0, [16384]),
    "same":      (1, 0, 0, 0, 0, [32768]*16),
    "many":      (1, 0, 0, 0, 0, [32768]*32),
    "down":      (1, 0, 0, 0, 1, [65536, 32768, 8192, 1024, 1]*3),
    "grow":      (1, 0, 0, 0, 0, [1, 64, 1024, 4096, 16384, 32768, 65536]),
    "mixed":     (1, 0, 0, 1, 1, [2048, 32768, 2048, 16384, 65536, 64]*2),
    "scope":     (1, 0, 0, 0, 1, [32768]*16),
    "compute":   (1, 0, 0, 1, 0, [32768]*16),
    "parallel":  (4, 0, 0, 0, 1, [16384]*8),
    "provided":  (1, 0, 1, 0, 0, [16384]*6),
    "interleave":(1, 0, 2, 0, 1, [32768]*12),
    "group":     (1, 4, 0, 0, 1, [16384]*16),
    "group_mix": (2, 4, 3, 1, 1, [8192]*16),
    "wrap":      (1, 8, 0, 0, 0, [65536]*16),
}
MEASURE = re.compile(
    r"rdna_rt phase=(\w+) wave=(\d+) rt=(\d+) card=(\d+) local=(\d+) shared=(\d+) "
    r"made=(\d+) gone=(\d+) heaps=(\d+)"
)
TRACE = re.compile(
    r"rdna_trace wave=(\d+) calls=(\d+) unique=(\d+) requested=(\d+) allocated=(\d+) "
    r"rays=(\d+) record_ns=(\d+) submit_ns=(\d+)"
)
FIELDS = ["calls", "unique", "requested", "allocated", "rays", "record_ns", "submit_ns",
          "rt", "card", "local", "shared", "heaps", "done_card", "done_local", "trim_local"]


def read_samples(output, expected_rays, reuse):
    snapshots = MEASURE.findall(output)
    traces = TRACE.findall(output)
    phases = [(name, str(wave)) for wave in (1, 2) for name in ("before", "live", "done")]
    if [r[:2] for r in snapshots] != phases + [("trim", "2")] or [r[0] for r in traces] != ["1", "2"]:
        raise RuntimeError("Unexpected measurement order")
    rows = [list(map(int, row[2:])) for row in snapshots]
    result = []
    for i, trace in enumerate(traces):
        before, live, done = rows[i*3:i*3+3]
        info = list(map(int, trace[1:]))
        calls, unique, total, allocated, rays = info[:5]
        if done[0] != before[0] or live[0] < before[0]+allocated or rays != expected_rays:
            raise RuntimeError("Invalid live bytes, release or number of traced rays")
        if allocated > total or unique > calls or (not reuse and (unique != calls or total != allocated)):
            raise RuntimeError("Invalid allocation counts")
        delta = [live[k]-before[k] for k in (0, 1, 2, 3, 6)]
        result.append(info + delta + [done[1]-before[1], done[2]-before[2], rows[-1][2]-rows[0][2]])
    return result


def run(binary, adapter, case, reuse, timestamps=False):
    lists, group, title, compute, scope, sizes = CASES[case]
    os.environ.pop("LARP_RT_FAST_TRACE", None)
    os.environ.pop("RDNA_RT_ROUNDS", None)
    os.environ.update(RDNA_RT_BATCH=str(group), RDNA_RT_LISTS=str(lists),
                      RDNA_RT_SUPPLIED=str(title), RDNA_RT_COMPUTE=str(compute),
                      RDNA_RT_REUSE=str(int(reuse)), RDNA_RT_SIZES=",".join(map(str, sizes)),
                      LARP_RT_SCOPED_BARRIERS=str(scope), LARP_RT_POSITIONS_MB="4",
                      LARP_RT="hardware", LARP_ALLOC_PREWARM="0")
    result = gpu.run(binary, [TEST, "--exact", "--ignored", "--nocapture", "--test-threads=1"], TEST, adapter)
    if not gpu.passed(TEST, result.returncode, result.stdout):
        raise RuntimeError(f"{case} reuse={reuse}\n{result.stdout[-2500:]}")
    gpu.adapter_report(result.stdout, adapter)
    samples = read_samples(result.stdout, lists*(sum(sizes)+len(sizes)), reuse)
    timers = re.findall(r"rdna_timer wave=(\d+) hz=(\d+) build=(\d+) trace=(\d+)", result.stdout)
    if timestamps:
        if [t[0] for t in timers] != ["1", "2"] or any(int(t[1]) <= 0 for t in timers):
            raise RuntimeError("Two GPU timestamp intervals per recording are required")
        return [s + list(map(int, t[1:])) for s, t in zip(samples, timers, strict=True)]
    if timers:
        raise RuntimeError("Use --timestamps with the timer control")
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", action="append", required=True)
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--timestamps", action="store_true", help="read results from the optional GPU timer control")
    args = parser.parse_args()
    fields = FIELDS + (["hz", "build_ticks", "trace_ticks"] if args.timestamps else [])
    cases = args.case or list(CASES)
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    if len(set(cases)) != len(cases):
        parser.error("Specify each scenario once")
    binaries = dict(A=args.original.resolve(strict=True), B=args.candidate.resolve(strict=True))
    if binaries["A"].samefile(binaries["B"]) or args.repeats < 2 or args.repeats % 2:
        parser.error("Use separate binaries and a positive even repeat count")
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["adapter", "repeat", "order", "case", "wave", "lists", "group", "supplied", "compute",
                         "scoped", "builds", "triangles", *(f"{name}_{side}" for side in "ab" for name in fields)])
        for adapter in args.adapter:
            for index in range(args.repeats):
                order = "AB" if index % 2 == 0 else "BA"
                for name in cases:
                    cfg = CASES[name]
                    pair = {k: run(binaries[k], adapter, name, k == "B", args.timestamps) for k in order}
                    for wave, (a, b) in enumerate(zip(pair["A"], pair["B"], strict=True), 1):
                        if any(a[k] != b[k] for k in (0, 2, 4)) or b[7] > a[7]:
                            raise RuntimeError("Workload mismatch or higher active RT usage")
                        writer.writerow([adapter, index+1, order, name, wave, *cfg[:-1], len(cfg[-1])*cfg[0],
                                         sum(cfg[-1])*cfg[0], *a, *b])
                    f.flush()
    print(f"{len(args.adapter) * len(cases) * args.repeats} verified pairs")


if __name__ == "__main__":
    main()
