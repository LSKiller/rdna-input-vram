# Releasing unused GPU resources after settings changes

The four changes are in [GTA Hub PR #66](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/66). For individual comparisons, patches 09–12 below each apply on their own to [VRAM #65](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/65) at `317a8ba12938dcc68edc87aeb445b88322024a0d`. [Compare the split series on GTA Hub](https://git.gtahub.st/LSKiller/vodka-rdna/compare/gpu/vram-lifetime...gpu/vram-followup).

## Standalone pull request

The [single patch for #66](../standalone/0066-vram-cleanup.patch) applies directly to `5564fcdbd3b48e52b9ccdd1167502db2a4d4c854`. It includes its own alias heap test and uses the original reservation lookup to keep the change independent of #65. Choose this patch or the split series, never both.

Run the following in a clean source checkout at that revision with this repository beside it.

```powershell
git am --whitespace=error ..\rdna-input-vram\standalone\0066-vram-cleanup.patch
if ($LASTEXITCODE -ne 0) { throw 'Patch replay stopped' }
git rev-parse 'HEAD^{tree}'
cargo test --locked --no-fail-fast -p larp-gpu -p larp-overlay --lib
```

The replay matched [commit 5cad065](https://git.gtahub.st/LSKiller/vodka-rdna/commit/5cad065db59b63170ed80e09e466c8b1e8659e87) with tree `940d80323acac3f9c6769d708f7011bd549888fe`. All 904 enabled GPU and 49 overlay tests passed. Four additional isolated D3D12 tests passed. Use the first three names under [Reproduce](#reproduce) and replace the fourth with `poolheap::cleanup_tests::placed_buffers_keep_the_heap_alive_after_pruning`.

Merging #65 and #66 in either order produced tree `74f8c255a3fbcfe5b6fe460c45570a76dd781ae1`. All 913 GPU and 49 overlay tests passed there along with five separate D3D12 checks, including both alias heap tests.

## What stays allocated

| Patch | Problem | Change and trade-off |
|---|---|---|
| [09 · FSR capture](0009-fsr-hudless.patch) | Only FSR reads the pre-composite image. Four full-resolution textures could stay cached after switching away. | Capture only for FSR. Retire the ring and both queues on exit, and drop an incompatible ring before reallocating. On re-entry, the capture path must observe each presented target again. |
| [10 · Depth and motion](0010-inactive-inputs.patch) | An outstanding list can keep a depth and motion pair busy during the one-time cleanup at switch-off. | Recheck once a second during the host sweep. Skip active frame generation, the XeSS swap chain and Frame Warp. Retry busy locks later. Retire completed Streamline tag lists even while DLSS generation stays off. |
| [11 · Sharpening](0011-sharpen-scratch.patch) | FSR's internal sharpening can bypass the external pass while strength stays positive. | Release the scratch texture after 120 unused title frames or on disable. The next use may require another allocation. A resize releases the old cache reference before replacement. |
| [12 · Alias layouts](0012-alias-cleanup.patch) | A new reservation can leave a superseded layout cached until another placement misses. | Signal the change from the reservation hook and prune at frame start. Retry busy locks. Drop obsolete references outside both locks. Driver cleanup can still cost frame time. A free without an observed reservation change remains invisible to this path. |

## Isolated hardware checks

Windows x64, Radeon RX 9070 XT, Rust 1.98.1. The tests read the layer's D3D12 allocation counters. Each runs in a fresh process with real GPU resources and simulated ownership changes. No game assets, rendering workload or GPU timing data were used.

| Independent case | Tracked allocation | Observed lifetime after the change |
|---|---:|---|
| Four 1920×1080 RGBA8 captures | 33.75 MiB | On FSR exit the cache released three images. The remaining 8.4375 MiB stayed until the unsubmitted command list released its reference. |
| One 1920×1080 depth and motion pair | 16.875 MiB | The pair survived an external reference, reactivation and a busy pool. The next inactive sweep released it. |
| One 3840×2160 RGBA16F sharpening target | 63.75 MiB | The simulated idle deadline cleared the cache. Dropping the last independent reference returned the counter to baseline. |
| One 2 MiB alias heap with two placed buffers | 2 MiB | Pruning removed the cached layout. The heap stayed counted until both buffers were released. |

The [test-only controls](control/retention-check.patch) on #65 retained 35,389,440 bytes for the four captures, 17,694,720 bytes for the input pair and 66,846,720 bytes for sharpening after the external references were dropped. The follow-up returned each of those counters to its starting value after cleanup. The scenarios use different resolutions and settings. Do not add these numbers or interpret them as changes in physical residency. In-game memory growth, frame times and visible quality still need measurement.

The control tests simulate switching via the original generator flags and input cleanup, enqueue captures as the original draw path did and invoke the original sharpening cleanup 120 times at positive strength. The follow-up exercises its switch helper, inactive sweep and sharpening expiry check directly. The alias test checks ownership after pruning. It has no paired before-and-after measurement.

## Verification

The four patches reproduced the GTA Hub follow-up tree `8cdbafa38a2761db4729b33873225629c25fc9a1` from #65. All 913 enabled GPU and 49 overlay tests passed both on the development branch and on a clean patch replay. Four of the 28 opt-in GPU tests were run separately and passed on both. Clippy passed its correctness gate with the existing FFI lint exception.

A second clean checkout started at `5564fcdbd3` and applied patches 01–12 in order with `git am`. All 1,250 enabled tests passed across the GPU, HLE and overlay libraries, including 288 HLE tests. The resulting tree is `fe68fce86f47aef33ab87c874956d6b2f55f222a`.

## Reproduce

For the split series, start with a clean checkout of the #65 revision above and this repository beside it. If you have applied patches 01–08, you can start there too. From a clean upstream checkout, apply the [first series](../README.md#apply-to-an-existing-checkout) before checking the follow-up. In PowerShell, from the source checkout, run

```powershell
$patches = (Get-ChildItem ..\rdna-input-vram\followup\*.patch | Sort-Object Name).FullName
git apply --check --whitespace=error $patches
if ($LASTEXITCODE -ne 0) { throw 'Check the base revision' }
git am --whitespace=error $patches
if ($LASTEXITCODE -ne 0) { throw 'Patch replay stopped' }
cargo test --locked --no-fail-fast -p larp-gpu -p larp-overlay --lib
```

With Frame Warp off and HUD capture enabled, run each opt-in hardware test alone.

```powershell
$tests = @(
  'hudless::tests::hudless_ring_releases_only_cache_references_when_fsr_stops',
  'dlssfg::tests::inactive_sweep_releases_depth_and_vectors_after_the_list_finishes',
  'sharpen::tests::idle_sharpen_target_survives_in_a_recorded_list_only',
  'poolheap::alias_policy_tests::alias_heap_stays_counted_until_the_last_placed_resource_drops'
)
foreach ($test in $tests) {
  cargo test --locked -p larp-gpu --lib $test -- --ignored --exact --nocapture --test-threads=1
  if ($LASTEXITCODE -ne 0) { throw $test }
}
```

### Original behavior

For comparison, use a separate clean checkout at `317a8ba129` with the same hardware and environment. The control patch adds tests only and must be kept separate from patches 09–12.

```powershell
git apply --whitespace=error ..\rdna-input-vram\followup\control\retention-check.patch
if ($LASTEXITCODE -ne 0) { throw 'Check the control revision' }
$controls = @(
  'hudless::control65_hudless_ring_remains_after_fsr_stops',
  'dlssfg::tests::control65_inactive_pair_remains_after_last_hold',
  'sharpen::tests::control65_idle_sharpen_target_remains_at_positive_strength'
)
foreach ($test in $controls) {
  cargo test --locked -p larp-gpu --lib $test -- --ignored --exact --nocapture --test-threads=1
  if ($LASTEXITCODE -ne 0) { throw $test }
}
```

## In-game follow-up

Use the [same-scene procedure](../TESTING.md#vram) on #65 and the new branch. Record the frame-generation and sharpening pools, alias cache and outside bytes, DXGI dedicated and shared usage, and frame times at matching points. Repeat each cycle three times.

1. Switch FSR frame generation off and back on. Check HUD stability, especially the first few frames on re-entry. Repeat with MVFG and with separate interface planes.
2. Leave generation off for several seconds after active rendering. Verify late depth and motion copies drain. Repeat with Frame Warp or XeSS presentation active to check that inputs remain available.
3. Switch from external NIS to FSR's built-in sharpening at positive strength. Wait over 120 title frames, then switch back. Check for a hitch on reallocation.
4. Repeat a scene reset or resolution change. Compare cached and outside alias bytes separately. Outstanding resource owners may legitimately outlive a removed layout.
