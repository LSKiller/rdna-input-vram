# Vodka RDNA · DualSense input and VRAM

The first eight changes are under review on GTA Hub in [DualSense #64](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/64) and [VRAM #65](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/65). The [VRAM follow-up](followup/README.md) contains four additional patches and isolated D3D12 measurements. It applies on top of the GPU changes in #65. The instructions below cover the original eight patches.

All 1,250 enabled library tests passed when applying the twelve patches together. [View the GPU follow-up diff](https://git.gtahub.st/LSKiller/vodka-rdna/compare/gpu/vram-lifetime...gpu/vram-followup) or [reproduce the measurements](followup/README.md#reproduce).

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
