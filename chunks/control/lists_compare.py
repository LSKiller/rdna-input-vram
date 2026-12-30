# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare simultaneous command lists on GPU upload heaps. Run from the source root."""
import argparse
import csv
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import gpu_checks as gpu

TEST = "host::wait_test_support::measure_scratch_lists"
STAGES = [(0, "active"), (0, "reset"), (1, "active"), (1, "reset"), (2, "trimmed")]
SIZES = (1, 8, 24)
TRACES = ("small", "grouped")


def run(binary, adapter, trace, count):
    os.environ["RDNA_LISTS"] = str(count)
    os.environ["RDNA_TRACE"] = trace
    result = gpu.run(binary, [TEST, "--exact", "--ignored", "--nocapture", "--test-threads=1"], TEST, adapter)
    if not gpu.passed(TEST, result.returncode, result.stdout):
        raise RuntimeError(result.stdout[-2000:])
    gpu.adapter_report(result.stdout, adapter)
    rows = re.findall(
        r"rdna_lists n=(\d+) grouped=(\w+) wave=(\d+) stage=(\w+) held=(\d+) spare=(\d+) dxgi=(-?\d+)",
        result.stdout,
    )
    if len(rows) != len(STAGES):
        raise RuntimeError("Missing or repeated stage")
    pool = int(rows[0][4])
    if not pool:
        raise RuntimeError("Missing pool")
    deltas = []
    for row, step in zip(rows, STAGES):
        n, grouped, wave, stage, held, spare, dxgi = row
        if int(n) != count or grouped != str(trace == "grouped").lower() or (int(wave), stage) != step:
            raise RuntimeError("Unexpected workload")
        if int(held) != (pool if stage == "active" else 0) or int(spare) != (pool if stage == "reset" else 0):
            raise RuntimeError("Unexpected held or cached bytes")
        deltas.append(int(dxgi))
    return [pool, *deltas]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", action="append", required=True)
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--no-prewarm", action="store_true", help="disable startup allocator prewarm for test children")
    args = parser.parse_args()
    os.environ["LARP_ALLOC_PREWARM"] = "0" if args.no_prewarm else "1"
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    binaries = dict(A=args.original.resolve(strict=True), B=args.candidate.resolve(strict=True))
    if binaries["A"].samefile(binaries["B"]) or args.repeats < 2 or args.repeats % 2:
        parser.error("Use separate binaries and a positive even repeat count")
    columns = ["pool", "active", "reset", "reuse", "reset2", "trimmed"]
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["adapter", "repeat", "order", "trace", "lists",
                         *(f"{name}_{side}" for side in "ab" for name in columns)])
        for adapter in args.adapter:
            for index in range(args.repeats):
                order = "AB" if index % 2 == 0 else "BA"
                for trace in TRACES:
                    for count in SIZES:
                        pair = {key: run(binaries[key], adapter, trace, count) for key in order}
                        writer.writerow([adapter, index + 1, order, trace, count, *pair["A"], *pair["B"]])
                        f.flush()
    print(f"{len(args.adapter) * len(SIZES) * len(TRACES) * args.repeats} verified pairs")


if __name__ == "__main__":
    main()
