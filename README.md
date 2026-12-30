# Vodka RDNA · DualSense input and VRAM

The four GTA Hub pull requests each target the same upstream revision. Reviewers can test any one on its own.

| Pull request | Scope | Local reproduction |
|---|---|---|
| [#64 · DualSense](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/64) | Native pad input and motor stop retry | Patches 01 and 05 |
| [#65 · VRAM budget and tracking](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/65) | Copy budget, frame inputs and alias heap tracking | Patches 02–04 and 06–08 |
| [#66 · VRAM cleanup](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/66) | Four cache lifetime changes after graphics settings change | [Standalone patch and checks](followup/README.md#standalone-pull-request) |
| [#67 · VRAM and heap growth](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67) | Eleven changes to buffer lifetimes, copies and allocation budgets | [Eleven-commit mailbox](standalone/0067-vram-eleven.patch) |

The [individual follow-up patches 09–12](followup/README.md) remain available for testing each change on top of #65. Choose **either** those four patches **or** the single #66 patch. Applying both would duplicate the changes. All 1,250 enabled library tests passed with patches 01–12 together.

## Reuse ray-tracing build scratch

[Try patch 31 on GTA Hub](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/vram-rt-scratch) or [read the measurements and reproduce them](rt-scratch/README.md). Successive builds on one list can use a buffer that an existing GPU barrier has already ordered. Each list has a separate slot. Larger requests keep every older buffer alive until the recording finishes.

On the RX 9070 XT, scratch for 16 matching builds went from 69 to 4.3125 MiB. The process avoided an extra 128 MiB heap in this workload. Seven strictly growing requests needed the same storage on both versions. Every triangle was traced after the builds. The results describe synthetic DXR workloads.

| Helper setting | Contents | Enabled workspace tests passed | Opt-in tests excluded | Separate GPU checks passed |
|---|---|---:|---:|---:|
| `VramRtScratch` | 31 on upstream | 1,863 | 39 | 14 |
| `WithRtScratch` | `WithChunks` plus 31 | 1,901 | 60 | 35 |

[Experiment 30](prewarm/README.md) separately limits startup allocations under memory pressure. It reduced shared-memory use on the integrated Radeon under a low launch budget. At extremely low limits the first lists took longer to open. No preset applies it.

Use [measure_vram.py](tools/measure_vram.py) to build the original and the selected patch in two new directories, check the selected adapter and write the paired measurements. Run `python -B -m unittest discover -s tools` from this guide's folder for the offline checks.

## Scratch storage and sparse tile mappings

[Try the two commits on GTA Hub](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/vram-chunks) or use the [individual patches and measurement tools](chunks/README.md). Both patches apply independently to `5564fcd`. PRs #64–67 remain unchanged.

- **28** packs small descriptor lists and constants into opposite ends of a buffer. For 24 simultaneously held lists with 768 alternating pairs each, DXGI local usage rose by 102 MiB on the original and 6 MiB on the candidate. Grouping the same requests took 6 MiB on both. The result depends on the order and size of requests.
- **29** preserves the order of tile allocations. A 96-tile test on the RX 9070 XT went from 96 mapping regions to one. It used the same 6 MiB and the same number of API calls. Smaller heaps needed two regions.

| Helper setting | Contents | Enabled workspace tests passed | Opt-in tests excluded | Separate GPU checks passed |
|---|---|---:|---:|---:|
| `VramChunks` | 28 and 29 on upstream | 1,865 | 40 | 15 |
| `WithChunks` | PRs #64–67 and 24–26, 28, 29 | 1,901 | 59 | 34 |

Compare `Upstream` with `VramChunks` or `WithNext` with `WithChunks`. Neither includes experiment 27. The [GPU runner](tools/gpu_checks.py) accepts `--expect 15` or `--expect 34` respectively. Use `--skip-large-heap --expect 33` for the combined checkout on a smaller adapter. A [separate diagnostics fix](tools/diagnostics-build.patch) lets the optional feature build on the original revision.

## Test PR 67

[PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67) contains eleven commits for experiments 13–23. Use `VramEleven` for this PR alone or `FourReviews` to include #64, #65 and #66. Avoid adding 13–23 to either checkout a second time.

The original test series used the input pool from #65 and #66 for experiment 15. The [revised implementation](https://git.gtahub.st/LSKiller/vodka-rdna/commit/61ab2878b3c034027b06074de7d545d69de88763) observes successful input copies independently. After 120 stable frames, a sweep may release one idle depth/motion pair of a different size. A controlled D3D12 test released 50.625 MiB of old 1080p inputs and retained 7.5 MiB of active 720p inputs. The combined source differs from the original `RayTracing` checkout only in `dlssfg.rs` and `host.rs`.

| Checkout | Enabled workspace tests passed | Opt-in tests excluded | Separate GPU checks passed | Git tree |
|---|---:|---:|---:|---|
| `VramEleven` · #67 | 1,874 | 49 | 24 | `eb9033e71ecb352ad79da33d5146345948d00757` |
| `VramReviews` · #65–67 | 1,891 | 54 | 29 | `e1721ee4bd5880329646626b9f529b936a07d561` |
| `FourReviews` · #64–67 | 1,896 | 54 | 29 | `0bb0eee38a95cee294c7daef963a5f80a9fa660d` |

A [test-only adapter selector](tools/d3d12-test-adapter.patch) also verified 11 of the 24 checks in `VramEleven` and 16 of the 29 checks in `FourReviews` on each of an RX 9070 XT and an integrated Radeon. These are repeat runs of existing cases.

All 24 merge orders of the four PR heads produced the same source tree on `5564fcd`. The workspace runs used one test thread and a fresh temporary directory. Each selected GPU check ran in its own process. The counts overlap. A game session, a physical controller and live NVIDIA runtime checks are still needed.

## Additional VRAM candidates

These three patches can be tried separately. They sit outside PRs #64–67. The names below work with [New-RdnaReview.ps1](tools/New-RdnaReview.ps1). Use a new destination and a local Git committer identity. The helper creates one local commit per experiment and checks each source tree.

| Candidate | Controlled result | When it helps |
|---|---|---|
| [24 · Raw reflection grid](raygrid/README.md) | 40.3125 → 31.875 MiB for a 1080p ↔ 4K resize | Only when the old grid is idle and the experimental raw path is active |
| [25 · Ray tracing table uploads](livetables/README.md) | 2–2.5 MiB released earlier in 128 of 160 pairs | A table slab cannot fit another slice and its last owner finishes |
| [26 · Optional conversion outputs](guidecache/README.md) | 7 MiB at 1080p and 24.375 MiB at 4K for both optional outputs | Sustained over-budget samples and no requests for those outputs |

Start with 25 for a test that can exercise GPU uploads and the fallback path without a vendor runtime. For 26, watch frame times when an input returns. The more aggressive full-set experiment has a higher reallocation cost and stays separate. None of the figures measures game-wide savings.

| Checkout | Enabled tests passed | Opt-in tests excluded | Separate GPU checks passed | Tree |
|---|---:|---:|---:|---|
| `VramNext` · 24–26 on upstream | 1,866 | 41 | 16 | `b6a82ca348476b01a3b99641142a5ccc9e440d28` |
| `WithNext` · 24–26 on all four PRs | 1,899 | 57 | 32 | `d3a17923fccf0f97b43336349bd09a101f32a2ff` |

For a direct checkout of all three changes on the original base, use [test/vram-next](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/vram-next) at [69d3585](https://git.gtahub.st/LSKiller/vodka-rdna/commit/69d35851c893cdcd4ade783720227059108a30f5). The clone below has the same source tree as `VramNext`.

```powershell
git clone --branch test/vram-next --single-branch https://git.gtahub.st/LSKiller/vodka-rdna.git vodka-next
if ($LASTEXITCODE) { throw 'Test branch clone failed' }
git -C vodka-next rev-parse 'HEAD^{tree}'
```

The [GPU runner](tools/gpu_checks.py) accepts `--expect 16` for `VramNext` and `--expect 32` for `WithNext`. Use `--skip-large-heap --expect 31` on smaller adapters with `WithNext`. The [adapter selector](tools/d3d12-test-adapter.patch) confirmed 4 of the 16 checks and 19 of the 32 on each of the two Radeon devices. These counts overlap with the separate GPU checks.

Run `python -B tools/test_measurements.py` from this guide directory to verify the case coverage, order balance and memory differences in the 800 pairs for patches 24–26 and the [372 timed observations](guidecache/submissions.csv) from real host submissions. This checks the CSV files offline. The three individual guides explain how to collect fresh results.

A local merge check covered every subset of the four PR heads and the three independent additions. All 448 ways to add one missing change to a subset converged on one source tree per resulting set. Compare `Upstream` to `VramNext` or `FourReviews` to `WithNext`. Use the separate control patches only to reproduce the measurements.

### Separate test for a nearly full copy heap

[Patch 27](ownedtail/README.md) lets an idle 16 MiB heap go after eleven over-budget checks on a small memory budget. It is an optional patch outside the PRs and `test/vram-next`. The next request can become slower. In the [recovery test on PR 67](ownedtail/recovery.csv), a new 16 MiB heap could outlive a burst that would have released the old one. The [window test](ownedtail/windows.csv) compares four 64 KiB copies with one 256 KiB copy through the application's allocation path.

The patch alone passed 1,864 workspace tests and 14 isolated GPU checks. On top of `WithNext` it passed 1,900 and 33. Across the four PRs and four experiments, all 1,024 ways of adding one missing change to a subset converged on one source tree per resulting set. The offline checks also validate the 960 paired heap trials, 256 paired window trials and 96 additional timed submissions.

## Reproduce the earlier comparisons

PRs #64, #65 and #66 together produce tree `40289a7a13d96ec41e07e40d82c0ed7e05609a74`. The same tree reconstructed from this repository passed **1,885 regular workspace tests** and [18 separate GPU checks](TESTING.md#isolated-gpu-checks). The optimized executable started with both help commands. Six of these checks also passed on both a dedicated RX 9070 XT and an integrated Radeon using the [test-only adapter selector](TESTING.md#small-adapters-and-systems-with-two-gpus). In-game measurements and physical controller checks remain open.

The original [test branch](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/input-vram/) has #64–66 together as [one starting point](https://git.gtahub.st/LSKiller/vodka-rdna/commit/bfe322381ea9afe8bb662f876f6b7d8199d610a5). The earlier versions of experiments 13–23 follow as eleven individual commits. The [code through experiment 23](https://git.gtahub.st/LSKiller/vodka-rdna/commit/fb4334231dddfe1b9df3cbe3ef1ca83e1d7021c4) passed **1,896 regular workspace tests** and **29 isolated GPU checks**. Experiments 18, 21 and 23 have measured trade-offs. The [fork guide](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/input-vram/scripts/rdna-review) explains how to reproduce the measurements. If the DXIL counter test fails, see the [isolated check](TESTING.md#intermittent-dxil-counter-test).

## Reproduce a review

Use a local upstream clone containing `5564fcdbd3b48e52b9ccdd1167502db2a4d4c854`, Git with a committer identity, Python 3 and PowerShell. Put this repository beside the upstream clone. From the upstream checkout, [prepare a detached worktree](tools/New-RdnaReview.ps1) for PR #67 and run the workspace tests with the project's Windows build prerequisites.

```powershell
..\rdna-input-vram\tools\New-RdnaReview.ps1 -Set VramEleven -Destination ..\rdna-check-67
if (-not $?) { throw 'Preparation failed' }
$previousTarget = $env:CARGO_TARGET_DIR
Push-Location ..\rdna-check-67
try {
    $env:CARGO_TARGET_DIR = Join-Path (Get-Location) 'target'
    cargo test --locked --no-fail-fast --workspace -- --test-threads=1
    if ($LASTEXITCODE) { throw 'Tests failed' }
    python -B ..\rdna-input-vram\tools\gpu_checks.py --expect 24
    if ($LASTEXITCODE) { throw 'GPU checks failed' }
} finally {
    $env:CARGO_TARGET_DIR = $previousTarget
    Pop-Location
}
```

Choose a **new destination** for each run. The script uses local patches, applies #66 with Git's three-way fallback where it overlaps #65, and checks file trees against the tested revisions. It leaves the original working files and branch alone. It never pushes or merges a remote branch.

| `-Set` | Contents |
|---|---|
| `Upstream` | Original 5564fcd |
| `DualSense` | Only #64 |
| `VramLifetime` | Only #65 |
| `VramCleanup` | Only #66 |
| `VramEleven` | Only #67 |
| `VramReviews` | #65, #66 and #67 |
| `FourReviews` | All four PRs |
| `VramNext` | 24–26 on the upstream base |
| `WithNext` | 24–26 on FourReviews |
| `VramChunks` | 28–29 on upstream |
| `WithChunks` | 28–29 on WithNext |
| `Reviews` (default) | #64, #65 and #66 |
| `Streaming` | Reviews and 13–16 |
| `Buffers` | Reviews and 13–18 |
| `Reconstruction` | Reviews and 13–20 |
| `Detiling` | Reviews and 13–21 |
| `OwnedSlabs` | Reviews and 13–22 |
| `RayTracing` | Reviews and the earlier 13–23 series |

Use `--expect 29` for `VramReviews` or `FourReviews`. The isolated GPU checks are described in the linked experiment notes. Use [the test guide](TESTING.md) to check controller behavior and compare memory use in a game.

## Measurements for the original series

[Experiments 13–16 and hardware checks](streaming/README.md) cover Streamline tag images, speculative ray tracing heaps, old depth and motion sizes, and the admission of optional copies during texture streaming. The standalone PR uses the revised version of 15 described above. Each includes a regression test. The baseline comparisons use real D3D12 resources on a Radeon RX 9070 XT and controlled inputs.

[Experiments 17 and 18](buffers/README.md) cover Frame Warp output lifetime and packing small GPU buffers. A [40-pair D3D12 comparison](buffers/packing.csv) shows both peak reductions and cases with higher retained memory after a partial release. The patch for each experiment applies directly to the base revision.

[Experiments 19 and 20](reconstruction/README.md) address refused Ray Reconstruction requests and redundant fallback masks. The tests include a gated queue and byte comparisons with synthetic shader inputs. A live NVIDIA run is still needed.

[Experiment 21](detiling/README.md) retires one 8 MiB detiling buffer only after sustained pressure and idle time. It keeps the first buffer warm and limits repeated allocation stalls. The [timings](detiling/timing.csv) include slow recreations.

[Experiment 22](slabs/README.md) lets a full 16 MiB owned-copy heap go with its last buffer. [Eight D3D12 sequences](slabs/endings.csv) showed earlier release when the last heap filled exactly, with no change in peak usage.

[Experiment 23](raytracing/README.md) removes a stale ray tracing table from the cache even when a scene ends without another top-level build. Five controlled workloads exercised real D3D12 buffers with both retirement modes. The last outstanding list and the normal release delay still govern when the buffers can go. The [sweep timing test](raytracing/README.md#sweep-cost) measured up to 3.10 ms when releasing 32,768 small allocations together. An [optional allocator patch](raytracing/README.md#optional-comparison-for-large-tables) reduced the median CPU cost by about 10% in a separate paired test of that case. The optional patch leaves the VRAM totals unchanged and is outside all four PRs.

The [route comparison](TESTING.md#compare-two-test-route-batches) pairs completed runs from the project’s `test-route.ps1`. It compares whole-run memory readings alongside the original per-segment frame times and flags incompatible runs.

Use the [local CSV reader](TESTING.md#compare-logs-without-sharing-raw-data) to compare the layer's accounting with Windows local and shared memory on a real run. It reads both summary lines and the more frequent host device reports.

## Initial review

Eight independent Rust patches for review against **v1.5.0-pre.4.1** at `5564fcdbd3b48e52b9ccdd1167502db2a4d4c854`. Each patch includes a regression test and applies directly to that revision. If you have the first four patches, apply only **05–08**.

| Patch | What changes | Main check |
|---|---|---|
| [01 · DualSense input](patches/0001-dualsense-input.patch) | Every reporting native PlayStation controller can contribute to the single player. Minor stick drift can no longer replace a stronger movement on another pad. | Idle USB pad followed by an active Bluetooth pad, plus mixed input |
| [02 · XeSS frame generation](patches/0002-xess-headroom.patch) | Apply the existing 512 MiB allowance for frame generation to the XeSS swap chain when the effective budget is below 10 GiB. | Optional GPU copy limit on either side of the budget threshold |
| [03 · Copy quotas](patches/0003-copy-quotas.patch) | Check device support and pool limits before charging the shared placement budget. | Full pools, exact fit, overflow and interleaved requests |
| [04 · F9 memory breakdown](patches/0004-alias-pool-overlay.patch) | Give large shared alias heaps their own row so testers can track them during FSR mode changes. | Row totals and residual bytes as the pool grows and shrinks |
| [05 · Motor stop](patches/0005-motor-stop.patch) | Retry a lost motor-stop report once, using the latest requested speeds. | Either motor stopping and a simultaneous trigger release |
| [06 · Frame input resize](patches/0006-frame-input-resize.patch) | Release a mismatched idle depth and motion pair before trying to allocate its replacement. | Failure, retry, full capacity and preservation of busy slots |
| [07 · Stale layout requests](patches/0007-stale-layout.patch) | Recheck a reservation before a delayed cache miss can evict a newer layout. | Reused addresses and split ranges |
| [08 · Alias heap lifetime](patches/0008-alias-lifetime.patch) | Separate cached heap bytes from tagged bytes held outside the layout cache. | Synthetic snapshots and an isolated hardware D3D12 lifetime test |

**Review status** — The latest full run passed 1,242 enabled library tests on Windows x64. Seven additional tests passed in isolation, including the new heap-lifetime test on a Radeon RX 9070 XT. One existing timing assertion failed once and passed on reruns. The controller reports were simulated. In-game performance, physical reconnection and the cause of long-session memory growth are still open. The 512 MiB figure is a policy change to a limit. Actual savings depend on the workload.

[Read the findings and test results](REVIEW.md) · [Run the hardware checks](TESTING.md) · [Compare memory logs locally](tools/vram.py)

## Apply to an existing checkout

Use a clean branch based on the revision above. The example assumes this review repository is in a sibling folder named `rdna-input-vram`. Run these PowerShell commands in the source checkout. To review only one patch, replace the wildcard with its filename.

```powershell
git rev-parse HEAD
git status --short
$patches = (Get-ChildItem ..\rdna-input-vram\patches\*.patch | Sort-Object Name).FullName
git apply --check --whitespace=error $patches
if ($LASTEXITCODE -eq 0) { git am --whitespace=error $patches }
cargo test --locked --no-fail-fast -p larp-gpu -p larp-hle -p larp-overlay --lib
```

For performance comparisons, measure patches 02, 03, 06 and 07 independently before combining them. Apply the same reporting patches (04 and 08) to both sides of each comparison.

## Scope and license

This independent review contains focused diffs, regression tests, an offline log reader and technical notes. It includes no upstream checkout, binaries, assets or user logs. Patch context belongs to the respective upstream contributors. Changes and tools are available under [GPL-3.0-or-later](LICENSE), matching the source workspace.
