# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the known opt-in larp-gpu checks in separate processes on Windows."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

# Explicit names avoid running every ignored test, including unbounded benchmarks.
# Each adapter check must initialize the host and report the device selected.
ADAPTER_CHECKS = (
    "rt::ordered_scratch_stays_with_one_recording_through_growth",
    "host::wait_test_support::mixed_scratch_fits_one_first_chunk_and_resets_both_ends",
    "sparse::tests::consecutive_chunks_keep_heap_order_and_release_unused_tiles",
    "ownedslab::tests::idle_tail_preserves_the_list_buffer_until_completion",
    "rr::raw::tests::a_recorded_list_keeps_its_ray_grid_across_a_resize",
    "rr::convert::tests::conversions_on_one_list_share_the_ring_heap_until_the_list_is_released",
    "poolheap::alias_policy_tests::alias_heap_stays_counted_until_the_last_placed_resource_drops",
    "poolheap::cleanup_tests::placed_buffers_keep_the_heap_alive_after_pruning",
    "dlssfg::tests::inactive_sweep_releases_depth_and_vectors_after_the_list_finishes",
    "hudless::tests::hudless_ring_releases_only_cache_references_when_fsr_stops",
    "sharpen::tests::idle_sharpen_target_survives_in_a_recorded_list_only",
    "dlssfg::streamline_off_releases_only_finished_tag_images",
    "dlssfg::tests::active_generation_reclaims_only_cold_old_sizes",
    "cardmem::copy_room_charges_heap_growth_once",
    "framewarp::inactive_output_lives_through_successful_and_failed_recordings",
    "copyheaps::packing_tests::mixed_copies_keep_only_the_heaps_they_own",
    "rr::convert::refused_guides_live_only_until_their_recorded_conversion_finishes",
    "rr::convert::tests::pressure_trims_only_idle_guides_and_honours_the_recorded_list",
    "rr::convert::tests::pressure_trims_only_optional_guides_and_honours_the_recorded_list",
    "rr::convert::tests::title_mask_skips_fallback_until_the_input_is_unavailable",
    "detile_gpu::tests::pressure_trim_keeps_one_warm_detile_buffer",
    "ownedslab::tests::full_owned_slab_follows_the_last_buffer_held_by_a_list",
    "rt::stale_table_preserves_the_list_lease",
    "rt::full_live_table_slab_follows_the_last_list_reference",
)
CHECKS = tuple(sorted(ADAPTER_CHECKS + (
    "copyback::readbacks::tests::a_shader_write_right_before_the_copy_lands_on_hardware",
    "copyback::readbacks::tests::readback_write_ranges_on_hardware",
    "draw::every_rebound_stride_table_lives_until_the_list_is_released",
    "heaps::launch_cap_limits_only_speculative_tile_growth",
    "heaps::tests::private_data_failure_rolls_back_card_and_upload_buffers",
    "host::wait_test_support::card_constant_pool_limits_spare_vram_after_release",
    "host::wait_test_support::card_constant_pool_reuses_slabs_after_release_reset_and_drop",
    "host::wait_test_support::sparse_unmap_waits_for_pending_copies",
    "list::wait_tests::wait32_mask_on_guest_queues",
    "pipeline::blobs::offline_tests::offline_real_d3d12_cache_roundtrip",
    "resource::placed_unmap_tests::empty_reap_skips_the_queue_lock",
    "resource::placed_unmap_tests::evicted_held_keeps_staged_identity_until_its_copy_goes",
    "resource::twin_tests::depth_plane_is_absent_until_first_request_and_then_shared",
)))
LARGE_HEAP = "heaps::launch_cap_limits_only_speculative_tile_growth"
DEBUG = "detile_gpu::tests::gpu_matches_cpu_detile_byte_for_byte"
FLAGS = {
    "ownedslab::tests::idle_tail_preserves_the_list_buffer_until_completion": ("LARP_COPY_SLAB", "1"),
    "ownedslab::tests::full_owned_slab_follows_the_last_buffer_held_by_a_list": ("LARP_COPY_SLAB", "1"),
    "list::wait_tests::wait32_mask_on_guest_queues": ("LARP_DEFER_LISTS", "0"),
    "host::wait_test_support::sparse_unmap_waits_for_pending_copies": ("LARP_TILES_AFTER_COPIES", "0"),
    "copyheaps::packing_tests::mixed_copies_keep_only_the_heaps_they_own": ("LARP_PACK_COPIES", "1"),
}


def test_binary():
    command = [
        "cargo", "test", "--locked", "-p", "larp-gpu", "--lib", "--no-run",
        "--message-format=json-render-diagnostics",
    ]
    completed = subprocess.run(command, stdout=subprocess.PIPE, check=True)
    found = []
    for line in completed.stdout.splitlines():
        item = json.loads(line)
        if (item.get("reason") == "compiler-artifact"
                and item["target"]["name"] == "larp_gpu"
                and item.get("executable") and item["profile"]["test"]):
            found.append(Path(item["executable"]).resolve(strict=True))
    if len(found) != 1:
        raise RuntimeError(f"Expected one GPU test executable, found {len(found)}")
    return found[0]


def environment(binary, name, adapter=None):
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join((str(binary.parent), str(binary.parent.parent), env.get("PATH", "")))
    env.pop("RDNA_TEST_ADAPTER", None)
    if adapter:
        env["RDNA_TEST_ADAPTER"] = adapter
    for key, _ in FLAGS.values():
        env.pop(key, None)
    if name in FLAGS:
        key, value = FLAGS[name]
        env[key] = value
    return env


def run(binary, args, name=None, adapter=None):
    return subprocess.run(
        [str(binary), *args], cwd="crates/larp-gpu", env=environment(binary, name, adapter),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace", timeout=120,
    )


def plan(output, debug, expect, skip_large_heap=False, adapter_only=False):
    available = set(re.findall(r"^(.+): test$", output, re.MULTILINE))
    checks = ADAPTER_CHECKS if adapter_only else CHECKS
    names = [name for name in checks if name in available]
    if skip_large_heap and LARGE_HEAP in names:
        names.remove(LARGE_HEAP)
    if debug:
        if DEBUG not in available:
            raise RuntimeError("The requested debug-layer check is absent")
        names.append(DEBUG)
    if not names or (expect is not None and len(names) != expect):
        raise RuntimeError(f"Found {len(names)} matching tests, expected {expect or 'at least one'}")
    return names


def passed(name, code, output):
    return (code == 0 and "test result: ok. 1 passed; 0 failed" in output
            and re.search(r"^test " + re.escape(name) + r" \.\.\.", output, re.MULTILINE) is not None)


def adapter_report(output, expected):
    match = re.search(r"rdna_device name=([^\r\n]+) dedicated=(\d+) uma=(true|false)", output)
    if not match or match[1] != expected:
        raise RuntimeError(f"No matching device report for {expected}")
    return match[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="build and list tests without running them")
    parser.add_argument("--expect", type=int, help="require exactly this number of matching tests")
    parser.add_argument("--debug-layer", action="store_true", help="also run the D3D12 debug-layer check")
    parser.add_argument("--skip-large-heap", action="store_true",
                        help="exclude the test requiring at least 10 GiB dedicated VRAM and over 1 GiB free")
    parser.add_argument("--adapter", metavar="NAME",
                        help="run the host adapter subset with the optional test-only patch")
    args = parser.parse_args()
    if not Path("crates/larp-gpu/Cargo.toml").is_file():
        parser.error("Run from the root of the Vodka RDNA source checkout")
    if args.adapter is not None:
        if not args.adapter.strip() or args.debug_layer:
            parser.error("--adapter needs a device name and cannot select the separate debug-layer device")
        if "RDNA_TEST_ADAPTER" not in Path("crates/larp-gpu/src/host.rs").read_text(encoding="utf-8"):
            parser.error("Apply tools/d3d12-test-adapter.patch first")
    binary = test_binary()
    listing = run(binary, ["--list", "--ignored"])
    if listing.returncode:
        raise RuntimeError(listing.stdout[-2000:] or "Cannot list GPU checks")
    names = plan(listing.stdout, args.debug_layer, args.expect, args.skip_large_heap, bool(args.adapter))
    if args.skip_large_heap and not args.adapter and LARGE_HEAP + ": test" in listing.stdout:
        print(f"Excluded by --skip-large-heap: {LARGE_HEAP}")
    if args.adapter:
        print(f"Only host adapter checks for {args.adapter}")
    elif not args.debug_layer:
        print("The D3D12 debug-layer check is separate. Use --debug-layer to include it.")
    failures = 0
    device = None
    for name in names:
        flag = " [" + "=".join(FLAGS[name]) + "]" if name in FLAGS else ""
        if args.list:
            print(name + flag)
            continue
        print(f"Running {name}{flag}", flush=True)
        try:
            result = run(binary, [name, "--exact", "--ignored", "--nocapture", "--test-threads=1"], name, args.adapter)
        except subprocess.TimeoutExpired:
            print(f"Timed out after 120 seconds on {name}", file=sys.stderr)
            failures += 1
            continue
        if not passed(name, result.returncode, result.stdout):
            failures += 1
            print(f"Failed {name} (exit {result.returncode})\n{result.stdout[-3000:]}", file=sys.stderr)
        elif args.adapter:
            report = adapter_report(result.stdout, args.adapter)
            if device is not None and report != device:
                raise RuntimeError("Adapter details changed between checks")
            device = report
    if device:
        print(f"Confirmed for each successful check: {device}")
    if args.list:
        print(f"{len(names)} matching checks")
    else:
        print(f"{len(names) - failures} passed, {failures} failed")
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
