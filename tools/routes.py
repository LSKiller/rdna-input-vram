# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare two local test-route.ps1 batches. Export fixed labels and numeric values."""

import argparse
import csv
import filecmp
import re
import sys
from decimal import Decimal
from pathlib import Path

from vram import host_samples, open_log, summary

TIMES = {"Frames": "frames", "AvgFps": "avg_fps", "Low1Fps": "low1_fps",
         "Low01Fps": "low01_fps", "LongestMs": "longest_ms"}
FIELDS = ("scene", "run", "segment", "status", "metric", "before", "after", "delta")
EXTRA = {"AliasPool": "peak_alias_mb", "RayReconstruction": "peak_rr_mb"}


def local(parent, name):
    """Only direct children of the selected folder, including resolved links."""
    path = (parent / name).resolve()
    if path.parent != parent:
        raise ValueError("A result entry resolves outside its folder")
    return path


def batch(folder):
    folder = folder.resolve(strict=True)
    records = {}
    with local(folder, "summary.csv").open("r", encoding="utf-8-sig", newline="") as stream:
        table = csv.DictReader(stream, strict=True)
        headers = table.fieldnames or ()
        if (len(set(headers)) != len(headers)
                or not {"Scene", "Run", "Segment", "Result", *TIMES}.issubset(headers)):
            raise ValueError("Missing or repeated test-route columns")
        for row in table:
            if None in row:
                raise ValueError("Unexpected columns")
            scene = row["Scene"]
            if (not scene or re.search(r'[\\/:*?"<>|\x00-\x1f]', scene)
                    or not re.fullmatch(r"[1-9]\d{0,8}", row["Run"] or "")):
                raise ValueError("Invalid scene or run")
            key = scene, int(row["Run"])
            records.setdefault(key, []).append(row)
    # A terminated process can leave a folder but no summary rows.
    for path in sorted(folder.iterdir()):
        parts = re.fullmatch(r"(.+)-([1-9]\d{0,8})", path.name)
        if parts and path.is_dir():
            records.setdefault((parts[1], int(parts[2])), [])
    return {key: (local(folder, f"{key[0]}-{key[1]}"), rows) for key, rows in records.items()}


def validate(pair):
    if any(side is None for side in pair):
        return "missing_run"
    for folder, rows in pair:
        if not folder.is_dir():
            return "missing_folder"
        if local(folder, "crashes.log").is_file():
            return "crash_log"
        if not rows or any(row["Result"] != "done" for row in rows):
            return "incomplete"
        for row in rows:
            if row["Segment"] is None or any(
                not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,6})?", row[key] or "") for key in TIMES
            ):
                return "bad_timing"
            if not row["Frames"].isdigit() or int(row["Frames"]) < 1:
                return "bad_timing"
    routes = [local(folder, "route.txt") for folder, _ in pair]
    if not all(p.is_file() and p.stat().st_size for p in routes):
        return "missing_route"
    if not filecmp.cmp(*routes, shallow=False):
        return "different_route"
    labels = [[row["Segment"] for row in rows] for _, rows in pair]
    if labels[0] != labels[1]:
        return "different_segments"
    return "ok"


def memory(folder):
    path = local(folder, "log.txt")
    if not path.is_file():
        return {}
    peaks = {}

    def observe(lines):
        for row in host_samples(lines):
            for source, field in EXTRA.items():
                if source in row:
                    peaks[field] = max(peaks.get(field, row[source]), row[source])
            yield row

    with open_log(path) as stream:
        try:
            totals = summary(observe(stream), host=True)
        except ValueError:
            return {}
    return {**totals, **peaks}


def compare(left, right, stream):
    keys = list(dict.fromkeys([*left, *right]))
    if not keys:
        raise ValueError("No runs")
    scenes = {}
    out = csv.writer(stream, lineterminator="\n")
    out.writerow(FIELDS)
    problems = 0
    for scene, run in keys:
        index = scenes.setdefault(scene, len(scenes) + 1)
        pair = left.get((scene, run)), right.get((scene, run))
        status = validate(pair)
        if status != "ok":
            out.writerow([index, run, "", status, "", "", "", ""])
            problems += 1
            continue
        a, b = [memory(folder) for folder, _ in pair]
        if not a or not b:
            status = "missing_memory"
            problems += 1
        # The memory log covers a whole process. Never associate its peak with a segment.
        for metric in dict.fromkeys([*a, *b]):
            before, after = a.get(metric), b.get(metric)
            if before is not None or after is not None:
                delta = after - before if before is not None and after is not None else ""
                out.writerow([index, run, "", status, metric, before, after, delta])
        for number, (old, new) in enumerate(zip(pair[0][1], pair[1][1]), 1):
            for column, metric in TIMES.items():
                before, after = Decimal(old[column]), Decimal(new[column])
                out.writerow([index, run, number, status, metric, before, after, after - before])
    return len(keys), problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="first batch folder with summary.csv")
    parser.add_argument("after", type=Path, help="second batch folder with summary.csv")
    args = parser.parse_args(argv)
    try:
        if args.before.samefile(args.after):
            raise ValueError("Two distinct result folders required")
        total, problems = compare(batch(args.before), batch(args.after), sys.stdout)
    except (OSError, ValueError, csv.Error, RuntimeError) as error:
        print(f"Cannot read test-route batch ({type(error).__name__}). Check both folders and CSV files.",
              file=sys.stderr)
        return 2
    print(f"{total} pairs, {problems} incomplete or incompatible", file=sys.stderr)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
