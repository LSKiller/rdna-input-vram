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

TEST = "host::wait_test_support::measure_scratch_streams"
TRACES = ("short", "small", "reverse", "wider", "grouped", "aligned", "large", "boundary")


def run(binary, adapter, trace, queue):
    os.environ["RDNA_QUEUE"] = queue
    os.environ["RDNA_TRACE"] = trace
    result = gpu.run(binary, [TEST, "--exact", "--ignored", "--nocapture", "--test-threads=1"], TEST, adapter)
    if not gpu.passed(TEST, result.returncode, result.stdout):
        raise RuntimeError(result.stdout[-2500:])
    gpu.adapter_report(result.stdout, adapter)
    rows = re.findall(
        r"rdna_scratch trace=(\w+) compute=(\w+) wave=(\d+) mapped=(\w+) pairs=(\d+) samples=(\d+) kept=(\d+) card=(\d+) pc=(\d+) fill_ns=(\d+)",
        result.stdout,
    )
    if len(rows) != 3:
        raise RuntimeError("Missing wave")
    measurements = []
    for index, row in enumerate(rows):
        if row[0] != trace or row[1] != str(queue == "compute").lower() or int(row[2]) != index:
            raise RuntimeError("Unexpected queue, trace or index")
        mapped = row[3]
        count, sample, kept, card, pc, ns = map(int, row[4:])
        if not (0 < sample <= count and 0 < kept <= card + pc and ns):
            raise RuntimeError("Unexpected memory use or time")
        if "RDNA_FORCE_UPLOAD" in os.environ and (card or pc < kept):
            raise RuntimeError("The test did not use system uploads. Check scratch-upload.patch in both builds")
        measurements.append((mapped, count, sample, kept, card, pc, ns))
    return measurements


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", action="append", required=True)
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--force-upload", action="store_true", help="require system uploads in both probes")
    args = parser.parse_args()
    if args.force_upload:
        os.environ["RDNA_FORCE_UPLOAD"] = "1"
    else:
        os.environ.pop("RDNA_FORCE_UPLOAD", None)
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    binaries = dict(A=args.original.resolve(strict=True), B=args.candidate.resolve(strict=True))
    if binaries["A"].samefile(binaries["B"]) or args.repeats < 2 or args.repeats % 2:
        parser.error("Use separate binaries and a positive even repeat count")
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("adapter,repeat,order,trace,queue,wave,mapped,pairs,samples,kept_a,kept_b,card_a,card_b,pc_a,pc_b,ns_a,ns_b".split(","))
        for adapter in args.adapter:
            for index in range(args.repeats):
                order = "AB" if index % 2 == 0 else "BA"
                for trace in TRACES:
                    for queue in ("graphics", "compute"):
                        runs = {key: run(binaries[key], adapter, trace, queue) for key in order}
                        for wave, (a, b) in enumerate(zip(runs["A"], runs["B"])):
                            if a[:3] != b[:3]:
                                raise RuntimeError("Different payloads")
                            writer.writerow([adapter, index + 1, order, trace, queue, wave, *a[:3],
                                             a[3], b[3], a[4], b[4], a[5], b[5], a[6], b[6]])
                        f.flush()
    print(f"{len(args.adapter) * len(TRACES) * 2 * args.repeats} verified pairs")


if __name__ == "__main__":
    main()
