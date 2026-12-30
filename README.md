# Vodka RDNA · DualSense input and VRAM

Four independent Rust patches for review against **v1.5.0-pre.4.1** at `5564fcdbd3b48e52b9ccdd1167502db2a4d4c854`. Each patch includes a regression test and applies directly to that revision.

| Patch | What changes | Main check |
|---|---|---|
| [01 · DualSense input](patches/0001-dualsense-input.patch) | Every reporting native PlayStation controller can contribute to the single player. Minor stick drift can no longer replace a stronger movement on another pad. | Idle USB pad followed by an active Bluetooth pad, plus mixed input |
| [02 · XeSS frame generation](patches/0002-xess-headroom.patch) | Apply the existing 512 MiB allowance for frame generation to the XeSS swap chain when the effective budget is below 10 GiB. | Optional GPU copy limit on either side of the budget threshold |
| [03 · Copy quotas](patches/0003-copy-quotas.patch) | Check device support and pool limits before charging the shared placement budget. | Full pools, exact fit, overflow and interleaved requests |
| [04 · F9 memory breakdown](patches/0004-alias-pool-overlay.patch) | Give large shared alias heaps their own row so testers can track them during FSR mode changes. | Row totals and residual bytes as the pool grows and shrinks |

**Review status** — The three affected library suites passed on Windows x64. The patched run passed 1,235 tests, including seven new cases, with 26 tests marked ignored. The controller reports were simulated. Hardware performance, physical reconnection and the cause of long-session memory growth are still open. The 512 MiB figure is a policy change to a limit. Actual savings depend on the workload.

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

For performance comparisons, measure patch 02 and patch 03 independently before combining them. Patch 04 only changes reporting. It can be applied to both sides of a comparison.

## Scope and license

This independent review contains focused diffs, regression tests, an offline log reader and technical notes. It includes no upstream checkout, binaries, assets or user logs. Patch context belongs to the respective upstream contributors. Changes and tools are available under [GPL-3.0-or-later](LICENSE), matching the source workspace.
