# VRAM experiments 13–16

These are the original experiments on top of [PRs #65 and #66](../README.md). For the independent version in [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67), use [the VramEleven set](../README.md#test-pr-67). Its version of patch 15 tracks successful copies directly. Each patch applies independently to the combined VRAM changes. The test notes below show how to replay all four.

## What changed

The table shows four independent D3D12 tests on an AMD Radeon RX 9070 XT. Rows 13–15 measure layer-tracked allocations or heap capacity. Row 16 measures how much more the placement policy would admit. The numbers describe different workloads and cannot be added.

| Patch | Reproduction | Before | After |
|---|---|---:|---:|
| [13 · Streamline images](0013-streamline-tag-images.patch) | Turn off the tag path and drop the last external reference to a 3840 × 2160 RGBA8 copy | 31.875 MiB cached | 0 MiB cached |
| [14 · Ray tracing spare](0014-tile-spare-budget.patch) | Force a spare check with a 256 MiB launch limit and more than 1 GiB of DXGI headroom | 32 MiB spare | 0 MiB spare |
| [15 · Old depth and motion sizes](0015-cold-input-sizes.patch) | Return three 1080p pairs late, then reuse a 720p pair for 600 simulated title frames | 50.625 MiB in old sizes | 0 MiB in old sizes |
| [16 · Copy admission](0016-streaming-copy-room.patch) | Allocate two 512 × 512 textures in one new 64 MiB block between budget samples | 66 MiB admissible | 2 MiB admissible |

**13** clears the layer's direct copy, optional stretch target and pending warped reference on stop or resize. The test uses a private composition swap chain and GPU copy. An in-flight list and a presentation owner can each keep an image alive. The measurement covers the direct copy alone. Streamline's own allocations and a live DLSS session were outside this test.

**14** applies the lower of the launch limit and fresh DXGI budget before and after creating a speculative spare. The 256 MiB test limit is deliberately below the 512 MiB reserve. A required allocation still obtains a 32 MiB heap. The existing choice of block size stays in place. In eight alternating runs of a local 100-cycle burst test, forcing 4 MiB blocks on this card raised the median unoptimized test duration from 0.24 s to 0.62 s. That discarded experiment measured allocator churn.

**15** releases up to one obsolete, unreferenced pair on each maintenance sweep after 120 title frames without reuse. A busy pair stays alive and the current 7.5 MiB pair remains reusable. The test advances the frame counter explicitly. A return to a formerly idle size may need another allocation.

**16** charges net local texture heap growth and newly admitted copies against the same sample. Reusing the first block adds no second charge. A shrinking heap cannot create extra credit beyond that sample. The test uses real allocations and a synthetic budget edge. A small additive accessor in the bundled D3D12 Memory Allocator reads the local block counter without another driver budget query. Tighter admission may move copies to system memory.

## Reproduce on Windows

Use a clean source checkout and keep this patch repository beside it. The commands below create a separate worktree from the fork's split 09–12 series on top of #65. Use the project's build prerequisites, including DXC. Keep a separate Cargo target directory for each checkout.

```powershell
$fork = 'https://git.gtahub.st/LSKiller/vodka-rdna.git'
git fetch --no-tags $fork refs/heads/gpu/vram-followup
if ($LASTEXITCODE -ne 0 -or (git rev-parse FETCH_HEAD) -ne 'b014b4e35711333a314f10e8692ecf9aaee2176d') { throw 'Check the base' }
git worktree add --detach ..\rdna-streaming FETCH_HEAD
if ($LASTEXITCODE -ne 0) { throw 'Could not create worktree' }
Set-Location ..\rdna-streaming
$patches = @(Get-ChildItem ..\rdna-input-vram\streaming\*.patch | Sort-Object Name | ForEach-Object FullName)
if ($patches.Count -ne 4) { throw 'Expected patches 13 through 16' }
git am --whitespace=error $patches
if ($LASTEXITCODE -ne 0 -or (git rev-parse 'HEAD^{tree}') -ne '11b357591f9551f2845b20307899a4726e5b631f') { throw 'Unexpected result' }
$env:CARGO_TARGET_DIR = Join-Path $PWD 'target'
cargo test --locked --no-fail-fast -p larp-gpu -p larp-overlay --lib
if ($LASTEXITCODE -ne 0) { throw 'Library tests failed' }
```

The four hardware tests need a fresh process each. Leave Frame Warp and frame generation off and tile settings at their defaults. The spare test needs at least 10 GiB of dedicated VRAM and more than 1 GiB of local headroom. It sets the low test limit internally.

```powershell
function Test-StreamingCase([string]$CaseName) {
    $out = cargo test --locked -p larp-gpu --lib $CaseName -- --ignored --exact --nocapture --test-threads=1
    $code = $LASTEXITCODE
    $out
    if ($code -ne 0 -or -not ($out -match '^test result: ok\. 1 passed')) { throw "Failed or missing test $CaseName" }
}
Test-StreamingCase 'dlssfg::streamline_off_releases_only_finished_tag_images'
Test-StreamingCase 'heaps::launch_cap_limits_only_speculative_tile_growth'
Test-StreamingCase 'dlssfg::tests::active_generation_reclaims_only_cold_old_sizes'
Test-StreamingCase 'cardmem::copy_room_charges_heap_growth_once'
```

## Baselines

Use separate unmodified worktrees for these test-only diffs. Neither control patch belongs in a build with the fixes. Run the same `Test-StreamingCase` function from the corresponding source worktree after applying its control. Set `CARGO_TARGET_DIR` to that worktree's own target folder.

| Base | Apply with `git apply` | Test names |
|---|---|---|
| [#66 head](https://git.gtahub.st/LSKiller/vodka-rdna/commit/5cad065db59b63170ed80e09e466c8b1e8659e87) | [Images and spares](control/images-and-spares.patch) | `dlssfg::control66_streamline_hudless` and `heaps::control66_fixed_tile_spare` |
| Merge #65 and #66, tree `74f8c255a3fbcfe5b6fe460c45570a76dd781ae1` | [Inputs and copies](control/inputs-and-copies.patch) | `dlssfg::control_old_sizes_during_active_generation` and `cardmem::control_copy_room_after_texture_growth` |

## Integration

The split-series replay above passed 917 GPU tests, 49 overlay tests and all four isolated checks in a fresh build. With 13–16 applied to the merged #65 and #66 reviews, tree `99b42ef4d9efa1efe3f193aa2252086762b90bd7` passed 917 GPU and 49 overlay tests plus 15 isolated opt-in tests. With #64 included, tree `474d1ec5c5c1e163a7fee96316fd1c0f77cff313` passed another 288 HLE tests, for 1,254 enabled tests plus those 15 isolated checks.

A fresh `cargo test --locked --no-fail-fast --workspace --lib` run on that last tree passed all 1,816 enabled tests in 14 libraries. The 46 opt-in tests are outside that count. Of 23 non-benchmark GPU opt-ins, 20 passed with default settings. Two older tests also passed when run individually with the assumptions they expect.

| Isolated test | Process setting |
|---|---|
| `host::wait_test_support::sparse_unmap_waits_for_pending_copies` | `LARP_TILES_AFTER_COPIES=0` |
| `list::wait_tests::wait32_mask_on_guest_queues` | `LARP_DEFER_LISTS=0` |

Those settings are for test processes only. Both default-setting failures also reproduced on unmodified upstream. The remaining detile test could not initialize the Direct3D debug layer on either build (0x887A002D). A separate diagnostic run compared all eight GPU readbacks byte for byte with the CPU output successfully. Debug-layer validation is still outstanding.

For a gameplay comparison, use the same scene, resolution sequence, settings and budget on both builds. Include a steady interval after each change. Record frame times and shared memory as well as local usage. See [testing notes](../TESTING.md). The checks above do not establish an in-game VRAM or frame-rate improvement.
