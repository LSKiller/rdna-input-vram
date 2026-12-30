# SPDX-License-Identifier: GPL-3.0-or-later
"""Run from a source root with separately compiled, instrumented test binaries."""
import argparse
import csv
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import gpu_checks as gpu

TEST = "sparse::measure_mapping_runs"
TRACES = ("single", "eight", "cross", "overlap", "positions", "geometry", "graphics")


def run(binary, adapter, trace):
    os.environ["LARP_COPY_QUEUE_TILES"] = "0" if trace == "graphics" else "1"
    os.environ["RDNA_TRACE"] = "geometry" if trace == "graphics" else trace
    result = gpu.run(binary, [TEST, "--exact", "--ignored", "--nocapture", "--test-threads=1"], TEST, adapter)
    if not gpu.passed(TEST, result.returncode, result.stdout):
        raise RuntimeError(result.stdout[-2500:])
    gpu.adapter_report(result.stdout, adapter)
    match = re.findall(r"rdna_runs trace=(\w+) copy=(\w+) calls=(\d+) regions=(\d+) tiles=(\d+) map_ns=(\d+) submit_ns=(\d+)", result.stdout)
    if len(match) != 1 or match[0][0] != os.environ["RDNA_TRACE"] or match[0][1] != str(trace == "geometry").lower():
        raise RuntimeError("Unexpected measurement or queue")
    calls, regions, tiles, ns, submit = map(int, match[0][2:])
    if not (0 < calls <= regions <= tiles and ns and submit):
        raise RuntimeError("Unexpected region count")
    return calls, tiles, regions, ns, submit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", action="append", required=True)
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--small-heaps", action="store_true", help="force 4 MiB fixed tile heaps")
    args = parser.parse_args()
    os.environ["LARP_LARGE_TILE_HEAPS"] = "0" if args.small_heaps else "1"
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    binaries = dict(A=args.original.resolve(strict=True), B=args.candidate.resolve(strict=True))
    if binaries["A"].samefile(binaries["B"]) or args.repeats < 2 or args.repeats % 2:
        parser.error("Use separate binaries and a positive even repeat count")
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("adapter,repeat,order,trace,calls,tiles,regions_a,regions_b,map_ns_a,map_ns_b,submit_ns_a,submit_ns_b".split(","))
        for adapter in args.adapter:
            for index in range(args.repeats):
                order = "AB" if index % 2 == 0 else "BA"
                for trace in TRACES:
                    reads = {key: run(binaries[key], adapter, trace) for key in order}
                    a, b = reads["A"], reads["B"]
                    if a[:2] != b[:2]:
                        raise RuntimeError("Different count of calls or tiles")
                    writer.writerow([adapter, index + 1, order, trace, a[0], a[1], a[2], b[2], a[3], b[3], a[4], b[4]])
                    f.flush()
    print(f"{len(args.adapter) * len(TRACES) * args.repeats} verified pairs")


if __name__ == "__main__":
    main()
