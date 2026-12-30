# SPDX-License-Identifier: GPL-3.0-or-later
"""Time two recordings on one DXR queue, varying allocation and submission order."""
import argparse
import csv
import os
from pathlib import Path
import re

from dxr_compare import CASES, TEST, gpu


TIMES = re.compile(
    r"rdna_pair step=(\d+) first=(\d+) hz=(\d+) rays=(\d+) a=(\d+) b=(\d+) "
    r"build_a=(\d+) build_b=(\d+) trace_a=(\d+) trace_b=(\d+)"
)


def run(binary, device, case, reverse, rounds, mode):
    lists, group, title, compute, scope, sizes = CASES[case]
    os.environ.pop("LARP_RT_FAST_TRACE", None)
    os.environ.update(RDNA_RT_BATCH=str(group), RDNA_RT_LISTS=str(lists),
                      RDNA_RT_SUPPLIED=str(title), RDNA_RT_COMPUTE=str(compute),
                      RDNA_RT_REUSE=str(int(reverse)), RDNA_RT_SIZES=",".join(map(str, sizes)),
                      RDNA_RT_ROUNDS=str(rounds), RDNA_RT_MODE=mode,
                      LARP_RT_SCOPED_BARRIERS=str(scope),
                      LARP_RT_POSITIONS_MB="4", LARP_RT="hardware", LARP_ALLOC_PREWARM="0")
    result = gpu.run(binary, [TEST, "--exact", "--ignored", "--nocapture", "--test-threads=1"], TEST, device)
    if not gpu.passed(TEST, result.returncode, result.stdout):
        raise RuntimeError(f"{case} reverse={reverse}\n{result.stdout[-2200:]}")
    gpu.adapter_report(result.stdout, device)
    rows = TIMES.findall(result.stdout)
    if len(rows) != rounds:
        raise RuntimeError("Unexpected number of submitted pairs")
    for step, row in enumerate(rows):
        index, first, hz, rays, a, b, *times = map(int, row)
        if index != step or first != step % 2 or not hz or rays != lists*(sum(sizes)+len(sizes)) or b > a:
            raise RuntimeError("Invalid pair or clock")
        if mode != "AB" and a != b:
            raise RuntimeError("Control must allocate equally on both sides")
        yield [device, case, "BA" if reverse else "AB", step+1, "BA" if first else "AB",
               hz, rays, a, b, *times]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", required=True, action="append")
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--control", choices=("AA", "BB"), help="use two original or two reuse recordings")
    args = parser.parse_args()
    cases = args.case or list(CASES)
    if not 4 <= args.rounds <= 36 or args.rounds % 2:
        parser.error("Use an even number of rounds from 4 to 36")
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    if len(set(cases)) != len(cases):
        parser.error("Specify each scenario once")
    binary = args.binary.resolve(strict=True)
    total = 0
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        prefix = ["control"] if args.control else []
        writer.writerow(prefix + ["adapter", "case", "allocation", "round", "submission", "hz", "rays",
                         "unique_a", "unique_b", "build_a", "build_b", "trace_a", "trace_b"])
        for device in args.adapter:
            for case in cases:
                for reverse in (False, True):
                    for row in run(binary, device, case, reverse, args.rounds, args.control or "AB"):
                        writer.writerow([args.control, *row] if args.control else row)
                        total += 1
                    f.flush()
    print(f"{total} verified same-queue pairs")


if __name__ == "__main__":
    main()
