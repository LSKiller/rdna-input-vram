# Frame Warp and small copy buffers

These two experimental patches apply independently to the upstream [v1.5.0-pre.4.1 revision](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). They can also follow the [streaming experiments](../streaming/README.md). Both changes are in [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67).

## [17 · Frame Warp output](0017-frame-warp-output.patch)

Turning Frame Warp off left its output cached. A later resize skipped that cache while the mode was off. The output also lacked a memory accounting tag.

The maintenance sweep now tries the existing engine lock and drops only the cached output when the mode is off. Both the direct presentation path and Streamline keep a separate reference through command list retirement. This matters when an evaluation fails after transitions have been recorded. The fallback uses the original image, while the list still owns the transitioned resource. The patch also avoids repeatedly recording barriers for a failed backend.

A 3840 × 2160 RGBA8 output occupied 33,423,360 bytes (31.875 MiB) on a Radeon RX 9070 XT. The [control](control/warp-before.patch) adds an accounting tag to measure the old retention. The patched test gates the graphics queue and checks that the image stays alive through list completion. Both successful and failed outcomes returned to baseline when the list released its reference. This models the transitions with real D3D12 resources. A live NVIDIA Reflex 2 session still needs testing.

The new tag includes this image in `FrameGen`. A higher active `FrameGen` reading can therefore reflect better accounting. Check total usage too.

## [18 · Small copy buffers](0018-pack-copy-tails.patch)

On the existing packed-copy path, a request may leave 64 or 128 KiB unused when it starts a new 256 KiB heap. The patch lets a smaller request use that untouched space while the next heap fills. It keeps at most one extra open heap. The next successful maintenance sweep drops that extra reference. Every placed buffer keeps its own heap alive. The allocation path still advances monotonically and falls back to committed buffers on failure.

For the repeated sequence 192, 128, 64, 128 KiB, 256 live buffers occupied 192 heaps (48 MiB) in the [control](control/copy-before.patch) and 128 heaps (32 MiB) with the patch. This order deliberately exposes unused space. The regular tests also exercise all 19,683 nine-request sequences and check every prefix for overlapping ranges or increased allocation count.

### A broader D3D12 comparison

[The numeric results](packing.csv) cover 40 paired workloads. Each starts 512 live buffers, keeps 64 chosen by a deterministic shuffle, runs the normal shadow cleanup, then releases the last 64 and runs cleanup again. Each build used a fresh process per seed on the same RX 9070 XT. Tests force `LARP_PACK_COPIES=1` so they exercise the same existing feature regardless of the adapter's default. Figures are medians of eight seeds per distribution, in MiB of tagged copy heaps.

| Request mix, 64 / 128 / 192 KiB (%) | All live, before | All live, after | 64 live after cleanup, before | 64 live after cleanup, after |
|---|---:|---:|---:|---:|
| 100 / 0 / 0 | 32 | 32 | 13.25 | 13.125 |
| 90 / 8 / 2 | 37 | 36.125 | 14.125 | 13.625 |
| 65 / 20 / 15 | 53.125 | 49.75 | 14.625 | 14.75 |
| 34 / 33 / 33 | 79.625 | 73.75 | 15.75 | 15.125 |
| 0 / 0 / 100 | 128 | 128 | 16.25 | 16.25 |

**Trade-off.** The peak fell in 24 pairs and held steady in 16. Packing changes which copies share a lifetime. With 64 buffers left, 14 pairs held more memory before the sweep and six still held more after it, by up to 1.25 MiB. With all buffers released and cleanup complete, no pair retained more memory. A real streaming trace with the same allocation and release order on each build is the next useful check.

`kept_bytes` measures memory before the first cleanup, `swept_bytes` after that cleanup and `idle_bytes` after the final cleanup. `allocation_us` covers the allocation loop in an unoptimized test build. Other local build activity and driver scheduling affect that timing. These measurements do not establish an FPS change or a specific reduction in game VRAM.

## Verification

Applied independently, patch 17 passed 896 GPU and 49 overlay tests and patch 18 passed 898 GPU and 49 overlay tests. Each also passed its isolated D3D12 check. Their individual source trees are `7df07e715a2523df882038da26b04137db4d9935` and `af34bec5209d619a7f03ecda6d6c67ab7bfaf0e0`. Applying just these two patches to the upstream base produced tree `fe8e2f988efa0f4506fdbc906d24b24fd5030b44`.

Merging #64, #65 and #66 and applying 13–18 produced tree `428301ebc357c37e2583813ba22c89ad01edd23c`. All 1,877 enabled tests passed in `cargo test --locked --no-fail-fast --workspace --lib --bins`. The 49 opt-in tests are outside that count. A separate 24-case GPU run passed, including the two legacy cases with [their expected test settings](../streaming/README.md#integration). The debug-layer detiling check is excluded.

A second run using the instructions below reproduced every allocation, retention and payload value in all 80 rows. The timing column varies between runs.

## Reproduce

Use the project's Windows build prerequisites and clean worktrees beside this review repository. From the source checkout, run the following in PowerShell.

```powershell
$base = '5564fcdbd3b48e52b9ccdd1167502db2a4d4c854'
$patches = (Resolve-Path ..\rdna-input-vram\buffers).Path
git worktree add --detach ..\rdna-before $base
if ($LASTEXITCODE) { throw 'Control checkout failed' }
git worktree add --detach ..\rdna-after $base
if ($LASTEXITCODE) { throw 'Patched checkout failed' }
git -C ..\rdna-after am --whitespace=error "$patches\0017-frame-warp-output.patch" "$patches\0018-pack-copy-tails.patch"
if ($LASTEXITCODE) { throw 'Fixes failed to apply' }
git -C ..\rdna-before apply --whitespace=error "$patches\control\warp-before.patch" "$patches\control\copy-before.patch"
if ($LASTEXITCODE) { throw 'Controls failed to apply' }
```

For the focused tests, use a fresh process for each name. The two control tests intentionally assert the old behavior.

```powershell
function Test-BufferCase([string]$Folder, [string]$Name) {
    Push-Location $Folder
    try {
        $output = cargo test --locked -p larp-gpu --lib $Name --target-dir target -- --ignored --exact --nocapture --test-threads=1
        $code = $LASTEXITCODE
        $output
        if ($code -ne 0 -or -not ($output -match '^test result: ok\. 1 passed')) { throw "Failed or missing test $Name" }
    } finally { Pop-Location }
}
Test-BufferCase ..\rdna-before 'framewarp::control_framewarp_keeps_idle_output'
Test-BufferCase ..\rdna-after 'framewarp::inactive_output_lives_through_successful_and_failed_recordings'
$oldPacking = $env:LARP_PACK_COPIES
try {
    $env:LARP_PACK_COPIES = '1'
    Test-BufferCase ..\rdna-before 'copyheaps::control_mixed_copy_placements'
    Test-BufferCase ..\rdna-after 'copyheaps::packing_tests::mixed_copies_keep_only_the_heaps_they_own'
} finally { $env:LARP_PACK_COPIES = $oldPacking }
```

To repeat the 40 pairs, apply the same [sampling test](control/packing-sample.patch) to both worktrees. Build the two local test executables and pass their paths to the [Python 3 runner](compare_copy_heaps.py). The runner alternates execution order, checks the payload sizes and reports a CSV row per build and seed.

```powershell
function Build-CopySample([string]$Folder) {
    Push-Location $Folder
    try {
        git apply --whitespace=error "$patches\control\packing-sample.patch"
        if ($LASTEXITCODE) { throw 'Sampling patch failed' }
        $json = cargo test --locked -p larp-gpu --lib --target-dir target --no-run --message-format json
        if ($LASTEXITCODE) { throw 'Build failed' }
        $binaries = @($json | ForEach-Object { $_ | ConvertFrom-Json } |
            Where-Object { $_.reason -eq 'compiler-artifact' -and $_.target.name -eq 'larp_gpu' -and $_.executable } |
            ForEach-Object { $_.executable })
        if ($binaries.Count -ne 1) { throw 'Expected one test binary' }
        return $binaries[0]
    } finally { Pop-Location }
}
$before = Build-CopySample ..\rdna-before
$after = Build-CopySample ..\rdna-after
python "$patches\compare_copy_heaps.py" $before $after | Set-Content -Encoding ascii packing.csv
if ($LASTEXITCODE) { throw 'Sampling failed' }
```
