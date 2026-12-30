"""Run the copy heap comparison on two locally built larp-gpu test binaries."""

import argparse
import csv
import os
import subprocess
import sys
from pathlib import Path

MIXES = ("small", "mostly", "mixed", "even", "large")
CASE = "copyheaps::sample_copy_heap_mix"


def run_case(exe, mix, seed):
    env = dict(os.environ, LARP_PACK_COPIES="1", LARP_TEST_COPY_MIX=mix,
               LARP_TEST_COPY_SEED=str(seed))
    result = subprocess.run(
        [str(exe), CASE, "--exact", "--ignored", "--nocapture", "--test-threads=1"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60,
        text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode or "test result: ok. 1 passed" not in result.stdout:
        raise RuntimeError(f"Missing or failed test for {mix} seed {seed}")
    marker = f"sample,{mix},{seed},"
    if result.stdout.count(marker) != 1:
        raise ValueError(f"Expected one measurement for {mix} seed {seed}")
    payload, heaps, peak, kept, swept, idle, micros = map(int, result.stdout.split(marker)[1].splitlines()[0].split(","))
    if not (0 < payload <= peak == heaps * 262144 and 0 <= idle <= swept <= kept <= peak and micros >= 0):
        raise ValueError(f"Invalid allocation counts for {mix} seed {seed}")
    return payload, heaps, peak, kept, swept, idle, micros


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Local control test executable")
    parser.add_argument("after", type=Path, help="Local patched test executable")
    args = parser.parse_args()
    binaries = {"before": args.before.resolve(strict=True), "after": args.after.resolve(strict=True)}
    if binaries["before"].samefile(binaries["after"]):
        parser.error("Use two separately built test binaries")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("mix", "seed", "build", "payload_bytes", "heaps", "peak_bytes",
                     "kept_bytes", "swept_bytes", "idle_bytes", "allocation_us"))
    for mix in MIXES:
        for seed in range(1, 9):
            # Alternate execution order to distribute driver warm-up effects.
            order = ("before", "after") if seed % 2 else ("after", "before")
            pair = {build: run_case(binaries[build], mix, seed) for build in order}
            if pair["before"][0] != pair["after"][0]:
                raise ValueError(f"Mismatched workloads for {mix} seed {seed}")
            for build in ("before", "after"):
                writer.writerow((mix, seed, build, *pair[build]))
            sys.stdout.flush()


if __name__ == "__main__":
    main()
