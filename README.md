# Vodka RDNA · DualSense input and VRAM

The three GTA Hub pull requests each target the same upstream revision. Reviewers can test any one on its own.

| Pull request | Scope | Local reproduction |
|---|---|---|
| [#64 · DualSense](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/64) | Native pad input and motor stop retry | Patches 01 and 05 |
| [#65 · VRAM budget and tracking](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/65) | Copy budget, frame inputs and alias heap tracking | Patches 02–04 and 06–08 |
| [#66 · VRAM cleanup](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/66) | Four cache lifetime changes after graphics settings change | [Standalone patch and checks](followup/README.md#standalone-pull-request) |

The [individual follow-up patches 09–12](followup/README.md) remain available for testing each change on top of #65. Choose **either** those four patches **or** the single #66 patch. Applying both would duplicate the changes. All 1,250 enabled library tests passed with patches 01–12 together.

The three published branches together produce tree `40289a7a13d96ec41e07e40d82c0ed7e05609a74`. The same tree reconstructed from this repository passed **1,885 regular workspace tests** and [18 separate GPU checks](TESTING.md#isolated-gpu-checks). The optimized executable started with both help commands. Six of these checks also passed on both a dedicated RX 9070 XT and an integrated Radeon using the [test-only adapter selector](TESTING.md#small-adapters-and-systems-with-two-gpus). In-game measurements and physical controller checks remain open.

## Test the combined changes on GTA Hub

The [test branch](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/input-vram/) has the three reviews together as [one starting point](https://git.gtahub.st/LSKiller/vodka-rdna/commit/bfe322381ea9afe8bb662f876f6b7d8199d610a5). Experiments 13–23 follow as eleven individual commits. The [code through experiment 23](https://git.gtahub.st/LSKiller/vodka-rdna/commit/fb4334231dddfe1b9df3cbe3ef1ca83e1d7021c4) passed **1,896 regular workspace tests** and **29 isolated GPU checks**. Experiments 18, 21 and 23 have measured trade-offs. The [fork guide](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/input-vram/scripts/rdna-review) explains how to reproduce the measurements. If the DXIL counter test fails, see the [isolated check](TESTING.md#intermittent-dxil-counter-test).

## Reproduce a review

Use a local upstream clone containing `5564fcdbd3b48e52b9ccdd1167502db2a4d4c854`, Git with a committer identity, and PowerShell. Put this repository beside the upstream clone. From the upstream checkout, [prepare a detached worktree](tools/New-RdnaReview.ps1) for the four changes in #66 and run the regular library tests with the project's Windows build prerequisites.

```powershell
..\rdna-input-vram\tools\New-RdnaReview.ps1 -Set VramCleanup -Destination ..\rdna-check-66
if (-not $?) { throw 'Preparation failed' }
Push-Location ..\rdna-check-66
try {
    cargo test --locked --no-fail-fast -p larp-gpu -p larp-overlay --lib --target-dir target
    if ($LASTEXITCODE) { throw 'Tests failed' }
} finally { Pop-Location }
```

Choose a **new destination** for each run. The script uses local patches, applies #66 with Git's three-way fallback where it overlaps #65, and checks file trees against the tested revisions. It leaves the original working files and branch alone. It never pushes or merges a remote branch.

| `-Set` | Contents |
|---|---|
| `DualSense` | Only #64 |
| `VramLifetime` | Only #65 |
| `VramCleanup` | Only #66 |
| `Reviews` (default) | All three PRs together |
| `Streaming` | Reviews and 13–16 |
| `Buffers` | Reviews and 13–18 |
| `Reconstruction` | Reviews and 13–20 |
| `Detiling` | Reviews and 13–21 |
| `OwnedSlabs` | Reviews and 13–22 |
| `RayTracing` | Reviews and 13–23 |

For a set including #64 add `-p larp-hle` to the library tests. The isolated GPU checks are described in the linked experiment notes. Use [the test guide](TESTING.md) to check controller behavior and compare memory use in a game.

## Further VRAM experiments

[Experiments 13–16 and hardware checks](streaming/README.md) cover Streamline tag images, speculative ray tracing heaps, old depth and motion sizes, and the admission of optional copies during texture streaming. These four patches are separate from the open reviews. Each includes a regression test. The baseline comparisons use real D3D12 resources on a Radeon RX 9070 XT and controlled inputs.

[Experiments 17 and 18](buffers/README.md) cover Frame Warp output lifetime and packing small GPU buffers. A [40-pair D3D12 comparison](buffers/packing.csv) shows both peak reductions and cases with higher retained memory after a partial release. The patch for each experiment applies directly to the base revision.

[Experiments 19 and 20](reconstruction/README.md) address refused Ray Reconstruction requests and redundant fallback masks. The tests include a gated queue and byte comparisons with synthetic shader inputs. A live NVIDIA run is still needed.

[Experiment 21](detiling/README.md) retires one 8 MiB detiling buffer only after sustained pressure and idle time. It keeps the first buffer warm and limits repeated allocation stalls. The [timings](detiling/timing.csv) include slow recreations.

[Experiment 22](slabs/README.md) lets a full 16 MiB owned-copy heap go with its last buffer. [Eight D3D12 sequences](slabs/endings.csv) showed earlier release when the last heap filled exactly, with no change in peak usage.

[Experiment 23](raytracing/README.md) removes a stale ray tracing table from the cache even when a scene ends without another top-level build. Five controlled workloads exercised real D3D12 buffers with both retirement modes. The last outstanding list and the normal release delay still govern when the buffers can go. The [sweep timing test](raytracing/README.md#sweep-cost) measured up to 3.10 ms when releasing 32,768 small allocations together. An [optional allocator patch](raytracing/README.md#optional-comparison-for-large-tables) reduced the median CPU cost by about 10% in a separate paired test of that case. Neither the VRAM totals nor the three pull requests change.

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
