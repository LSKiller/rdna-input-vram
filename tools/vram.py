"""Read Vodka RDNA GPU memory logs. Emit only numeric observations and fixed headers."""

import argparse
import csv
import io
import re
import sys
from contextlib import contextmanager
from itertools import chain
from pathlib import Path


# Keep the original --series columns first. The same names identify pools on
# both log lines. The host log also lists PC allocations with the same labels.
POOLS = {
    "streamed textures": "Streamed", "texture objects": "Textures",
    "title memory copies": "Copies", "fed graphics heap": "FedHeap",
    "geometry pieces": "Geometry", "ray tracing": "RayTracing",
    "bind scratch, tables": "Bind", "frame generation": "FrameGen",
    "sharpening": "Sharpen", "ray reconstruction": "RayReconstruction",
    "upload, staging": "Upload", "read-backs": "ReadBack",
    "diagnostics": "Diagnostics", "alias pool, shared": "AliasPool",
}
COLUMNS = (
    "card_mb", "budget_mb", "headroom_mb", "AliasPool", "Copies", "FrameGen",
    "Streamed", "target_mb", "heaps_mb", "taken_mb", "kept_mb", "level",
    "alias_layouts_made", "alias_cached_mb", "alias_outside_mb", "placed_evicted_held",
    "Textures", "FedHeap", "Geometry", "RayTracing", "Bind", "Sharpen",
    "RayReconstruction", "Upload", "ReadBack", "Diagnostics", "placed_textures",
    "placed_hosted", "placed_hosted_mb", "idle_lists", "pooled_allocators",
    "loose_windows", "ram_mb", "free_in_layer_heaps_mb", "moved", "moved_mb",
    "dropped", "no_room", "pool_mb", "pool_budget_mb", "refused", "pipelines",
)
HOST_COLUMNS = (
    "dxgi_local_mb", "dxgi_budget_mb", "dxgi_headroom_mb", "shared_mb",
    "shared_budget_mb", "unpooled_mb", "dxgi_crossing", "effective_budget_mb",
    "launch_limited", "target_mb", "over_target", "target_headroom_mb",
    "layer_card_mb", "layer_pc_mb", "free_card_mb", "free_streamed_mb",
    "free_pc_mb", "kept_mb", *POOLS.values(), "pc_kept_mb",
    *("pc_" + key for key in POOLS.values()),
)

ANSI = re.compile(r"\x1b\[[0-9;:]*m")
NUMBER = r"[0-9]{1,20}"
COUNTERS = [k for k in COLUMNS if k not in POOLS.values() and k != "headroom_mb"]
FIELD = re.compile(r"\b(" + "|".join(COUNTERS) + r")\s*=\s*(" + NUMBER + r")(?=\s|$|,\s)")
POOL = re.compile(r"\b(" + "|".join(POOLS.values()) + r") +(" + NUMBER + r")(?=\s|$|,\s)")
HOST_MARK = "the layer's memory on the host device, MB"
HOST = re.compile(
    r"(?P<crossing>, as the card's use passes its budget)?: on the card (?P<layer_card_mb>[0-9]+): "
    r"(?P<card>[^;]*); free in the layer's heaps there (?P<free_card_mb>[0-9]+) "
    r"\(of it in the streamed textures' heaps (?P<free_streamed_mb>[0-9]+)\); "
    r"in the PC's memory (?P<layer_pc_mb>[0-9]+): (?P<pc>[^;]*); "
    r"free in the layer's heaps there (?P<free_pc_mb>[0-9]+); "
)
HOST_POOL = re.compile(
    r"(" + "|".join(map(re.escape, POOLS)) + r") ([0-9]+)(?: \(kept mip textures ([0-9]+)\))?"
)
SYSTEM = re.compile(
    r"the system's count: the card's own memory in use (?P<dxgi_local_mb>[0-9]+) "
    r"of a budget of (?P<dxgi_budget_mb>[0-9]+), the PC's shared with the card in use "
    r"(?P<shared_mb>[0-9]+) of (?P<shared_budget_mb>[0-9]+); "
    r"on the card and in no pool \([^;()]*\): (?P<unpooled_mb>-?[0-9]+)(?=;|$)"
)
POLICY = re.compile(
    r"target ([0-9]+) of a budget of ([0-9]+)( \(--card-budget\))?, "
    r"the use (over|under) it by ([0-9]+)(?=;|$)"
)


@contextmanager
def open_log(path):
    """Read UTF-8 logs or Windows PowerShell output with a UTF-16 BOM."""
    with path.open("rb") as raw:
        encoding = "utf-16" if raw.peek(2).startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        with io.TextIOWrapper(raw, encoding=encoding, errors="replace") as stream:
            yield stream


def number(digits):
    """Bound parsing before int() conversion, including on malformed log lines."""
    if len(digits) > 20:
        raise ValueError("Invalid counter length")
    value = int(digits)
    if not -(1 << 63) <= value < (1 << 64):
        raise ValueError("Invalid counter")
    return value


def samples(lines):
    """Keep simultaneous observations together when the effective budget moves."""
    for raw in lines:
        if raw.count("card memory summary") != 1:
            continue
        line = ANSI.sub("", raw)
        row = {}
        try:
            # A user label or unrelated prefix can also contain a pool name.
            pool_list = line.partition("pools=")[2]
            for key, n in chain(FIELD.findall(line), POOL.findall(pool_list)):
                if key in row:
                    raise ValueError("Ambiguous observation")
                row[key] = number(n)
            row["headroom_mb"] = row["budget_mb"] - row["card_mb"]
        except (KeyError, ValueError):
            continue
        yield row


def add_pools(row, text, prefix):
    # Some labels contain commas. Match a complete label first, then its delimiter.
    pos = 0
    while pos < len(text):
        match = HOST_POOL.match(text, pos)
        if not match:
            raise ValueError("Unknown pool")
        name, size, kept = match.groups()
        key = prefix + POOLS[name]
        if key in row or (kept and name != "streamed textures"):
            raise ValueError("Ambiguous pool")
        row[key] = number(size)
        if kept is not None:
            row[prefix + "kept_mb"] = number(kept)
        pos = match.end()
        if pos == len(text):
            break
        if not text.startswith(", ", pos) or pos + 2 == len(text):
            raise ValueError("Incomplete pool list")
        pos += 2


def host_sample(line):
    """Decode hostmem::line. DXGI and cardmem::line have separate sampling times."""
    _, marker, text = line.partition(HOST_MARK)
    match = HOST.match(text)
    if not marker or not match or HOST_MARK in text:
        raise ValueError("Incomplete host report")
    fields = match.groupdict()
    row = {"dxgi_crossing": int(fields.pop("crossing") is not None)}
    add_pools(row, fields.pop("card"), "")
    add_pools(row, fields.pop("pc"), "pc_")
    row.update((k, number(v)) for k, v in fields.items())

    system, _, policy = text[match.end():].partition("; the card's budget: ")
    if "; the card's budget: " in policy or system.count("the system's count: ") > 1:
        raise ValueError("Duplicate budget report")
    observed = SYSTEM.match(system)
    if observed:
        row.update((k, number(v)) for k, v in observed.groupdict().items())
        row["dxgi_headroom_mb"] = row["dxgi_budget_mb"] - row["dxgi_local_mb"]
    elif system.split(";", 1)[0] != "the system reports no figures":
        raise ValueError("Incomplete system report")

    # The policy uses its own potentially capped budget. Keep the reported
    # distance to target rather than mixing it with the other usage sample.
    reported = POLICY.match(policy)
    if reported:
        target, budget, limit, relation, distance = reported.groups()
        row.update(target_mb=number(target), effective_budget_mb=number(budget),
                   launch_limited=int(bool(limit)), over_target=int(relation == "over"),
                   target_headroom_mb=number(distance) * (-1 if relation == "over" else 1))
    return row


def host_samples(lines):
    for raw in lines:
        if HOST_MARK not in raw:
            continue
        try:
            yield host_sample(ANSI.sub("", raw).strip())
        except ValueError:
            continue


def summary(rows, *, host=False):
    """Accumulate a session in constant space, even with multi-hour logs."""
    first = last = None
    peak = {}
    count = layouts = measured = over = target_count = over_target = 0
    lowest = None
    room = "dxgi_headroom_mb" if host else "headroom_mb"
    for row in rows:
        if first is None:
            first = row
        last = row
        count += 1
        layouts += "alias_outside_mb" in row
        if room in row:
            measured += 1
            over += row[room] < 0
            lowest = row[room] if lowest is None else min(lowest, row[room])
        target_count += "over_target" in row
        over_target += row.get("over_target", 0)
        for key, value in row.items():
            peak[key] = max(peak.get(key, value), value)
    if first is None:
        raise ValueError("Empty session")
    if host:
        totals = {
            "samples": count, "dxgi_samples": measured,
            "over_dxgi_budget_samples": over if measured else None,
            "min_dxgi_headroom_mb": lowest, "peak_dxgi_local_mb": peak.get("dxgi_local_mb"),
            "peak_shared_mb": peak.get("shared_mb"), "peak_unpooled_mb": peak.get("unpooled_mb"),
            "target_samples": target_count, "over_target_samples": over_target if target_count else None,
            "peak_layer_card_mb": peak["layer_card_mb"], "peak_layer_pc_mb": peak["layer_pc_mb"],
        }
    else:
        totals = {
            "samples": count, "over_budget_samples": over, "min_headroom_mb": lowest,
            "peak_card_mb": peak["card_mb"], "first_card_mb": first["card_mb"],
            "last_card_mb": last["card_mb"], "first_alias_mb": first.get("AliasPool"),
            "last_alias_mb": last.get("AliasPool"), "peak_alias_mb": peak.get("AliasPool"),
            "layout_samples": layouts, "first_outside_mb": first.get("alias_outside_mb"),
            "last_outside_mb": last.get("alias_outside_mb"), "peak_outside_mb": peak.get("alias_outside_mb"),
            "peak_ram_mb": peak.get("ram_mb"),
        }
    for key in ("FrameGen", "Sharpen", "RayTracing", "Streamed", "Copies"):
        totals[f"peak_{key.lower()}_mb"] = peak.get(key)
    return totals


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path, help="One session per file, in comparison order")
    parser.add_argument("--series", action="store_true", help="Write each sample instead of one row per run")
    parser.add_argument("--host", action="store_true", help="Use host device lines from LARP_MEM_LOG=1")
    args = parser.parse_args(argv)
    reader = host_samples if args.host else samples
    columns = HOST_COLUMNS if args.host else COLUMNS
    record = "host device" if args.host else "card memory summary"
    writer = csv.writer(sys.stdout, lineterminator="\n")
    for run, path in enumerate(args.logs, 1):
        try:
            with open_log(path) as log:
                rows = reader(log)
                first = next(rows, None)
                if first is None:
                    parser.error(f"No valid {record} records in log {run}")
                data = chain((first,), rows)
                if args.series:
                    if run == 1:
                        writer.writerow(("run", "sample", *columns))
                    for index, row in enumerate(data, 1):
                        writer.writerow((run, index, *(row.get(key) for key in columns)))
                else:
                    totals = summary(data, host=args.host)
                    if run == 1:
                        writer.writerow(("run", *totals))
                    writer.writerow((run, *totals.values()))
        except OSError:
            parser.error(f"Cannot open log {run}")


if __name__ == "__main__":
    main()
