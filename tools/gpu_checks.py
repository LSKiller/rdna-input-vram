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
CHECKS = (
    "cardmem::copy_room_charges_heap_growth_once",
    "copyback::readbacks::tests::a_shader_write_right_before_the_copy_lands_on_hardware",
    "copyback::readbacks::tests::readback_write_ranges_on_hardware",
    "copyheaps::packing_tests::mixed_copies_keep_only_the_heaps_they_own",
    "detile_gpu::tests::pressure_trim_keeps_one_warm_detile_buffer",
    "dlssfg::streamline_off_releases_only_finished_tag_images",
    "dlssfg::tests::active_generation_reclaims_only_cold_old_sizes",
    "dlssfg::tests::inactive_sweep_releases_depth_and_vectors_after_the_list_finishes",
    "draw::every_rebound_stride_table_lives_until_the_list_is_released",
    "framewarp::inactive_output_lives_through_successful_and_failed_recordings",
    "heaps::launch_cap_limits_only_speculative_tile_growth",
    "heaps::tests::private_data_failure_rolls_back_card_and_upload_buffers",
    "host::wait_test_support::card_constant_pool_limits_spare_vram_after_release",
    "host::wait_test_support::card_constant_pool_reuses_slabs_after_release_reset_and_drop",
    "host::wait_test_support::sparse_unmap_waits_for_pending_copies",
    "hudless::tests::hudless_ring_releases_only_cache_references_when_fsr_stops",
    "list::wait_tests::wait32_mask_on_guest_queues",
    "ownedslab::tests::full_owned_slab_follows_the_last_buffer_held_by_a_list",
    "pipeline::blobs::offline_tests::offline_real_d3d12_cache_roundtrip",
    "poolheap::alias_policy_tests::alias_heap_stays_counted_until_the_last_placed_resource_drops",
    "poolheap::cleanup_tests::placed_buffers_keep_the_heap_alive_after_pruning",
    "resource::placed_unmap_tests::empty_reap_skips_the_queue_lock",
    "resource::placed_unmap_tests::evicted_held_keeps_staged_identity_until_its_copy_goes",
    "resource::twin_tests::depth_plane_is_absent_until_first_request_and_then_shared",
    "rr::convert::refused_guides_live_only_until_their_recorded_conversion_finishes",
    "rr::convert::tests::conversions_on_one_list_share_the_ring_heap_until_the_list_is_released",
    "rr::convert::tests::title_mask_skips_fallback_until_the_input_is_unavailable",
    "sharpen::tests::idle_sharpen_target_survives_in_a_recorded_list_only",
)
DEBUG = "detile_gpu::tests::gpu_matches_cpu_detile_byte_for_byte"
FLAGS = {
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


def environment(binary, name):
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join((str(binary.parent), str(binary.parent.parent), env.get("PATH", "")))
    for key, _ in FLAGS.values():
        env.pop(key, None)
    if name in FLAGS:
        key, value = FLAGS[name]
        env[key] = value
    return env


def run(binary, args, name=None):
    return subprocess.run(
        [str(binary), *args], cwd="crates/larp-gpu", env=environment(binary, name),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace", timeout=120,
    )


def plan(output, debug, expect):
    available = set(re.findall(r"^(.+): test$", output, re.MULTILINE))
    names = [name for name in CHECKS if name in available]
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="build and list tests without running them")
    parser.add_argument("--expect", type=int, help="require exactly this number of matching tests")
    parser.add_argument("--debug-layer", action="store_true", help="also run the D3D12 debug-layer check")
    args = parser.parse_args()
    if not Path("crates/larp-gpu/Cargo.toml").is_file():
        parser.error("Run from the root of the Vodka RDNA source checkout")
    binary = test_binary()
    listing = run(binary, ["--list", "--ignored"])
    if listing.returncode:
        raise RuntimeError(listing.stdout[-2000:] or "Cannot list GPU checks")
    names = plan(listing.stdout, args.debug_layer, args.expect)
    if not args.debug_layer:
        print("The D3D12 debug-layer check is separate. Use --debug-layer to include it.")
    failures = 0
    for name in names:
        flag = " [" + "=".join(FLAGS[name]) + "]" if name in FLAGS else ""
        if args.list:
            print(name + flag)
            continue
        print(f"Running {name}{flag}", flush=True)
        try:
            result = run(binary, [name, "--exact", "--ignored", "--nocapture", "--test-threads=1"], name)
        except subprocess.TimeoutExpired:
            print(f"Timed out after 120 seconds on {name}", file=sys.stderr)
            failures += 1
            continue
        if not passed(name, result.returncode, result.stdout):
            failures += 1
            print(f"Failed {name} (exit {result.returncode})\n{result.stdout[-3000:]}", file=sys.stderr)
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
