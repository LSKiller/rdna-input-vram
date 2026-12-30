# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the startup worker and controlled list demand in isolated D3D12 processes."""
import argparse
import csv
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import gpu_checks as gpu

TEST = "allocators::measure_warm_allocators"
# Held at startup, extra direct lists after warmup, launch budget in MiB, enabled.
CASES = {
    "worker_default": (0, 32, 0, 1),
    "worker_room": (0, 32, 4096, 1),
    "worker_medium": (0, 32, 512, 1),
    "worker_low": (0, 32, 256, 1),
    "worker_min": (0, 32, 128, 1),
    "worker_disabled": (0, 32, 256, 0),
    "normal": (0, 0, 0, 1),
    "next": (24, 32, 0, 1),
    "room": (0, 32, 1024, 1),
    "low": (0, 32, 256, 1),
    "low_held": (24, 32, 256, 1),
    "target": (24, 32, 512, 1),
    "large": (0, 200, 512, 1),
    "cross": (0, 32, 640, 1),
    "no_room": (0, 32, 128, 1),
    "disabled": (24, 32, 256, 0),
}
OUT = ["local_delta", "shared_delta", "direct", "copy", "bulk", "warm_ns", "load_ns",
       "ready", "end_local_delta", "end_shared_delta"]


def run(binary, adapter, case):
    n, extra, cap, warm = CASES[case]
    mode = "worker" if case.startswith("worker_") else "manual"
    os.environ.update(RDNA_WARM_MODE=mode, RDNA_HOLD=str(n), RDNA_EXTRA=str(extra),
                      RDNA_BUDGET_MB=str(cap), LARP_ALLOC_PREWARM=str(warm), LARP_ALLOC_ASYNC_RESET="1")
    result = gpu.run(binary, [TEST, "--exact", "--ignored", "--nocapture", "--test-threads=1"], TEST, adapter)
    if not gpu.passed(TEST, result.returncode, result.stdout):
        raise RuntimeError(result.stdout[-2000:])
    gpu.adapter_report(result.stdout, adapter)
    rows = re.findall(
        r"rdna_alloc phase=(\w+) local=(\d+) shared=(\d+) budget=(\d+) sys=(\d+) direct=(\d+) copy=(\d+) compute=(\d+) bulk=(\d+) ns=(\d+)",
        result.stdout,
    )
    if [r[0] for r in rows] != ["before", "after", "load", "done"]:
        raise RuntimeError("Unexpected measurement")
    before, after, load, done = [list(map(int, row[1:])) for row in rows]
    if before[4:8] != [0]*4 or after[6] or done[5:8] != after[5:8]:
        raise RuntimeError("Unexpected initial pool or kind")
    if not warm and any(after[4:8]):
        raise RuntimeError("Prewarm disabled but free pool grew")
    if any(v > limit for v, limit in zip(after[4:8], (240, 20, 0, 144))):
        raise RuntimeError("Unexpected prewarm count")
    if done[4] != max(n + after[4], n + extra) or load[4] != max(0, after[4] - extra):
        raise RuntimeError("Unexpected number of free direct allocators")
    return [after[0]-before[0], after[1]-before[1], after[4], after[5], after[7],
            after[8], load[8], done[4], done[0]-before[0], done[1]-before[1]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", action="append", required=True)
    parser.add_argument("--repeats", type=int, default=8)
    args = parser.parse_args()
    if len(set(args.adapter)) != len(args.adapter) or not all(a.strip() for a in args.adapter):
        parser.error("Provide each exact device name once")
    binaries = dict(A=args.original.resolve(strict=True), B=args.candidate.resolve(strict=True))
    if binaries["A"].samefile(binaries["B"]) or args.repeats < 2 or args.repeats % 2:
        parser.error("Use separate binaries and a positive even repeat count")
    with args.output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["adapter", "repeat", "order", "case", "held", "extra", "cap", "prewarm",
                         *(f"{name}_{side}" for side in "ab" for name in OUT)])
        for adapter in args.adapter:
            for index in range(args.repeats):
                order = "AB" if index % 2 == 0 else "BA"
                for name, cfg in CASES.items():
                    pair = {key: run(binaries[key], adapter, name) for key in order}
                    if pair["A"][2:5] != ([240, 20, 144] if cfg[-1] else [0]*3):
                        raise RuntimeError("Unexpected original startup size")
                    writer.writerow([adapter, index + 1, order, name, *cfg, *pair["A"], *pair["B"]])
                    f.flush()
    print(f"{len(args.adapter) * len(CASES) * args.repeats} verified pairs")


if __name__ == "__main__":
    main()
