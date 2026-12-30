"""Summarize local card memory samples. Emit numeric observations only."""

import argparse
import csv
import re
import sys
from pathlib import Path


ANSI = re.compile(r"\x1b\[[0-9;]*m")
FIELD = re.compile(
    r"\b(card_mb|budget_mb|target_mb|kept_mb|heaps_mb|taken_mb|level|placed_evicted_held|"
    r"alias_layouts_made|alias_cached_mb|alias_outside_mb)\s*=\s*(\d+)\b"
)
POOL = re.compile(r"\b(AliasPool|Copies|FrameGen|Streamed)\s+(\d+)\b")
COLUMNS = ("card_mb", "budget_mb", "headroom_mb", "AliasPool", "Copies", "FrameGen",
           "Streamed", "target_mb", "heaps_mb", "taken_mb", "kept_mb", "level",
           "alias_layouts_made", "alias_cached_mb", "alias_outside_mb", "placed_evicted_held")


def samples(lines):
    """Keep simultaneous observations together when the effective budget moves."""
    for raw in lines:
        if "card memory summary" not in raw:
            continue
        line = ANSI.sub("", raw)
        values = {key: int(n) for key, n in FIELD.findall(line)}
        if "card_mb" not in values or "budget_mb" not in values:
            continue
        values.update({key: int(n) for key, n in POOL.findall(line)})
        values["headroom_mb"] = values["budget_mb"] - values["card_mb"]
        yield values


def summary(rows):
    headroom = [r["headroom_mb"] for r in rows]
    return {
        "samples": len(rows),
        "over_budget_samples": sum(value < 0 for value in headroom),
        "min_headroom_mb": min(headroom),
        "peak_card_mb": max(r["card_mb"] for r in rows),
        "first_card_mb": rows[0]["card_mb"],
        "last_card_mb": rows[-1]["card_mb"],
        "first_alias_mb": rows[0].get("AliasPool"),
        "last_alias_mb": rows[-1].get("AliasPool"),
        "peak_alias_mb": max((r["AliasPool"] for r in rows if "AliasPool" in r), default=None),
        "layout_samples": sum("alias_outside_mb" in r for r in rows),
        "first_outside_mb": rows[0].get("alias_outside_mb"),
        "last_outside_mb": rows[-1].get("alias_outside_mb"),
        "peak_outside_mb": max((r["alias_outside_mb"] for r in rows if "alias_outside_mb" in r), default=None),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path, help="One session per file, in comparison order")
    parser.add_argument("--series", action="store_true", help="Write each sample instead of one row per run")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    for run, path in enumerate(args.logs, 1):
        try:
            with path.open(encoding="utf-8-sig", errors="replace") as log:
                rows = list(samples(log))
        except OSError:
            parser.error(f"Cannot open log {run}")
        if not rows:
            parser.error(f"No valid card memory summary records in log {run}")
        if args.series:
            if run == 1:
                writer.writerow(("run", "sample", *COLUMNS))
            for index, row in enumerate(rows, 1):
                writer.writerow((run, index, *(row.get(key) for key in COLUMNS)))
        else:
            totals = summary(rows)
            if run == 1:
                writer.writerow(("run", *totals))
            writer.writerow((run, *totals.values()))


if __name__ == "__main__":
    main()
