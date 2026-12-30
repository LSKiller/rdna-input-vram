# A nearly spent 16 MiB copy heap

[Patch 27](0027-idle-tail.patch) is a separate experiment for the small-budget path. It applies to [the original base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854), each PR and [test/vram-next](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/vram-next). No PR or default test checkout includes it. I would leave it out of PR 67. The [recovery test](recovery.csv) shows that a later batch can leave a new heap allocated where PR 67 alone would have released the previous one.

## When it releases memory

Owned GPU copies occupy aligned ranges in a 16 MiB heap. The allocator advances in one direction. When earlier buffers die, their ranges cannot be reused. A single unused 64 KiB slot can therefore keep a whole 16 MiB heap alive. [PR 67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67) already handles the exact fit in patch 22. This experiment handles a small unused tail.

- The existing tight-budget classification must apply and usage must exceed the current budget on eleven observed sweeps. The host checks at most once per second. An observed reading at or below budget resets the count. Missing readings and busy locks skip that sweep.
- All reservations in that heap must have ended. A placement between sweeps restarts the count, even if its owner is already gone at the next check.
- With no successful packing or after a packing refusal, at most **64 KiB** can remain. After successful packing with no refusals the limit is **256 KiB**, the capacity of one existing small-copy heap. Reading the existing counters avoids selecting a packing policy on the sweep.
- The allocator releases its reference after unlocking. An already recorded buffer keeps its own reference to the D3D12 heap. The existing background release worker is used only when enabled.

## What the tests found

The [submission trace](submissions.csv) uses the real host sweep, one synchronous submission every 1.05 seconds. The process starts with a 4 GiB cap so it uses the small-budget policy, then lowers its own cap to 1 MiB. Windows and driver settings stay unchanged. Each original or patched run starts with exactly the eligible amount of space left in the heap.

Across 96 submissions the four patched sequences released the heap on step 11, **10.507 to 10.510 seconds** after the first over-budget observation. DXGI reported 16 MiB less process usage on the next sample in each case. The four original sequences kept the heap and their DXGI readings were unchanged between steps 11 and 12. This is a deliberately constrained process on an RX 9070 XT and integrated Radeon. Only the former has dedicated VRAM.

### Refill after an idle period

The tests use real D3D12 allocations with [small copies packed](packed.csv), [packing disabled](separate.csv) and [one forced refusal](refused.csv). In the last group the initial allocation callback returns no resource once after four successful placements. Later small copies can still pack. This exercises the response to a past refusal without making the driver fail.

Each file contains 320 pairs. The two versions ran in separate processes in both orders, original first (`AB`) and patch first (`BA`). Each order includes both GPUs, synchronous and worker release, four passes and five gap sizes. Each gap takes exactly 1, 2, 4, 5 or 16 copies of 64 KiB to fill. The test directly calls the sweep eleven times, then refills while still over budget (`recovered=0`) or after restoring headroom (`recovered=1`).

In **320 of 960** pairs the patch released 16 MiB before the next request. The other 640 kept the same reusable space as the original. The mix is deliberate and gives no estimate of the frequency in a game.

Times below are **median / maximum** host milliseconds to allocate the next group. Each row covers 80 released cases across modes and worker settings. Timings use a test build, include driver calls and exclude the preceding sweep. They do not measure frame time.

| Device | Budget during refill | Original | Patch |
|---|---|---:|---:|
| RX 9070 XT | Still over | 0.0491 / 0.0743 | 0.6663 / 1.4027 |
| RX 9070 XT | Recovered | 0.0512 / 0.0910 | 2.0350 / 2.4286 |
| Integrated Radeon | Still over | 0.0479 / 0.0726 | 0.6645 / 2.2290 |
| Integrated Radeon | Recovered | 0.0524 / 0.0677 | 2.6735 / 4.5598 |

With pressure still high, the original uses the remaining space and the patch takes the usual fallback. After recovery the patch can allocate another 16 MiB heap. The latter was typically more expensive. With a 1 MiB gap both versions kept the old heap. Across those 192 controls the median refill was 0.0706 ms in the original and 0.0714 ms with the patch.

The release itself also costs time. Across 160 synchronous releases the median sweep took 1.3872 ms. With the optional worker the median call returned in 0.0272 ms and the pool had settled after a median of 0.5566 ms including polling. The probe waits for that point before measuring the next group. A worker does not remove the subsequent allocation cost.

### What happens with one larger copy

A [second comparison](windows.csv) uses the actual `Shadow::owned_copy` path for 256 pairs. It starts after successful packing, exercises eight request patterns and uses synchronous release. Each device, recovery condition and pattern has eight pairs split evenly across the two orders.

While still over budget, four 64 KiB windows fit into the small-copy packing path. A single 256 KiB window is too large for that path. The limit per copy is 192 KiB. Even a 192 KiB request plus one byte rounds to 256 KiB and needs its own committed resource after a trim. With 320 KiB left the patch kept the large heap. When a 320 KiB request exceeded a 256 KiB gap, both versions used the same fallback under pressure.

Median allocation time under continuing pressure, in host milliseconds. Each cell compares the original with the patch. The 320 KiB row includes replacement of the old heap in the original. The patch already paid its release cost on the sweep.

| Requests | Space left | RX 9070 XT | Integrated Radeon |
|---|---:|---:|---:|
| 4 × 64 KiB | 256 KiB | 0.0423 → 0.7844 | 0.0644 → 0.7126 |
| 1 × 256 KiB | 256 KiB | 0.0504 → 0.6784 | 0.0488 → 0.6230 |
| 1 × 320 KiB | 256 KiB | 1.8977 → 0.6497 | 2.0774 → 0.6645 |
| 1 × 256 KiB | 320 KiB | 0.0592 → 0.0397 | 0.0489 → 0.0472 |

The next request matters. A request that still fits loses the cheap placement. A larger one can take less time if the old heap is already gone. Compare the whole sequence and check frame times before using this policy in a game.

### When the budget recovers on PR 67

This comparison starts on the exact eleven-commit PR head, with patch 22 already active. A uses [PR 67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67) alone. B adds patch 27. The [192 pairs](recovery.csv) use the actual window allocation path, synchronous release, both Radeon adapters and both packing settings. Each variant runs twice per order. The gap is 64 KiB with packing off and 256 KiB with successful packing.

The test calls the sweep eleven times, then restores the process cap from 1 MiB to 4 GiB **before** the next batch. It keeps all requests alive until the end of that batch. The table shows median host time for the allocation calls on the RX 9070 XT, in milliseconds across four pairs per row. The total is the median of each run's sweep, allocation and final drop times added together. The waits for the budget change are excluded.

| Requests | Packing | A batch | B batch | A total | B total |
|---|---|---:|---:|---:|---:|
| 1 × 64 KiB | On | 0.0670 | 1.9874 | 0.0861 | 3.2519 |
| 4 × 64 KiB | On | 0.0712 | 2.0585 | 1.3870 | 3.1172 |
| 5 × 64 KiB | On | 0.7874 | 1.9229 | 1.7333 | 3.0924 |
| 8 × 1 MiB | On | 2.7458 | 2.0516 | 2.7584 | 3.2535 |
| 16 × 64 KiB | Off | 8.9741 | 2.0133 | 12.6665 | 3.1656 |

Patch 27 released the old 16 MiB heap before the new requests in all 192 pairs. Once the new buffers were released, the extra patch left a **larger** copy pool in 128 pairs. These include the 40 exact fits and the 88 batches that started in the gap and then exceeded it. The difference was 16 MiB in 76 pairs and 15.75 MiB in 52. The small-copy path can retain a separate 256 KiB heap between cases. The CSV records each starting level. The remaining 64 pairs ended with equal usage or 256 KiB less in B.

A keeps the previous heap through the idle period. An exact fit transfers the last heap reference to the final buffer. A batch that starts in the gap and then outgrows it still holds its first buffers. On the small-budget path the growth limit prevents a second 16 MiB heap in those cases. The remaining requests take the usual fallback. When the buffers drop, A can release the original heap.

B releases the old heap earlier, then reserves a fresh one once headroom returns. None of these batches fills the new heap. **The idle saving can reverse after reuse.** The cases deliberately stress that boundary. Their frequency and effect on game frame times remain unknown.

The numbered cases use these request lengths in KiB before rounding to 64 KiB. Cases 0–5 are 4, 64, four copies of 64, two copies of 128, 256 and 320. Cases 6–11 are five copies of 64, sixteen copies of 64, 64 + 1024, 64 + 256, 64 + 192 + 1024 and eight copies of 1024.

### Pending GPU work

A separate queue test holds the GPU behind a fence, drops the placement guards and exercises the sweep. The list still owns the first buffer. The pool remains charged until the list is released and a 4 KiB copy through that buffer matches the original bytes. This check also ran with all four combinations of packing and worker release on and off.

## Reproduce

Use the project's Windows build prerequisites. Start with two clean checkouts of `5564fcd` using separate Cargo targets. Point `$review` at the absolute path of this repository or of `scripts/rdna-review` on the fork. Apply this block only to the second checkout.

```powershell
git apply --whitespace=error "$review\ownedtail\0027-idle-tail.patch"
if ($LASTEXITCODE) { throw 'Patch 27 failed' }
cargo test --locked -p larp-gpu --lib -- ownedslab::tests:: --test-threads=1
if ($LASTEXITCODE) { throw 'Allocator checks failed' }
python -B "$review\tools\gpu_checks.py" --expect 14
if ($LASTEXITCODE) { throw 'GPU checks failed' }
```

With only 27, tree `b28131439691a69b6422ad7fbfceee79a0ab1e4b` passed 1,864 enabled workspace tests, with 39 opt-in cases excluded and 14 GPU checks run separately. With 27 on `WithNext`, tree `3632b05d1666534eda0c7c4589630c1ffe783609` passed 1,900 enabled workspace tests, with 58 opt-in cases excluded and 33 GPU checks run separately. Use `--expect 33` for that combination or `--skip-large-heap --expect 32` on a smaller adapter. These totals overlap.

### Run the comparison

Apply the [same probe](control/measure.patch) to both checkouts. For a specific device also apply the [test-only adapter selector](../tools/d3d12-test-adapter.patch) once per checkout and set `RDNA_TEST_ADAPTER` to an exact DXGI name. Change `$patched` to match the checkout. This is a timed diagnostic with real allocations. Close other GPU-heavy workloads first.

```powershell
git apply --whitespace=error "$review\ownedtail\control\measure.patch"
if ($LASTEXITCODE) { throw 'Owned-copy probe failed to apply' }
$patched = $true  # Set to $false on the original checkout.
$mode = 'packed'  # Choose packed, separate or refused.
$worker = '0'     # Use '1' for background release.
$timed = $true    # Also exercise twelve real submissions.
if ($mode -notin 'packed','separate','refused') { throw 'Unknown packing mode' }
$settings = @{
    LARP_COPY_SLAB = '1'
    LARP_PACK_COPIES = $(if ($mode -eq 'separate') { '0' } else { '1' })
    LARP_OPT_RELEASE_HELD = $worker
    LARP_SWEEP = '1'
    LARP_BURY_LAG = '64'
    RDNA_EXPECT_TRIM = $(if ($patched) { '1' } else { '0' })
    RDNA_REJECT_PACK = $(if ($mode -eq 'refused') { '1' } else { $null })
    RDNA_TIMED_SWEEP = $(if ($timed) { '1' } else { $null })
}
$prior = @{}
try {
    foreach ($key in $settings.Keys) {
        $prior[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        Set-Item -LiteralPath "Env:$key" -Value $settings[$key]
    }
    $output = cargo test --locked -p larp-gpu --lib -- ownedslab::tests::measure_owned_tail_pressure --ignored --exact --nocapture 2>&1
    $code = $LASTEXITCODE
    $output
    if ($code -or -not ($output -match 'test result: ok\. 1 passed')) { throw 'Missing or failed diagnostic' }
    if (@($output -match 'rdna_tail_burst ').Count -ne 40) { throw 'Incomplete bursts' }
    if ($timed -and @($output -match 'rdna_tail_submit ').Count -ne 12) { throw 'Incomplete submissions' }
} finally {
    foreach ($key in $prior.Keys) {
        Set-Item -LiteralPath "Env:$key" -Value $prior[$key]
    }
}
```

The timing probe prints the pass, recovery flag, copy count, bytes per copy, successful owned placements, initial pool size, idle heap bytes, total pool bytes with the new copies and after dropping them, sweep call time, time until the pool settles, refill time and drop time. The paired CSV files retain both placement counts, idle heap sizes and the four timing values in nanoseconds. The real submission log uses elapsed milliseconds and submission microseconds. The worker setting is independent of the packing mode in the burst tests. For the real-time traces we paired packing with synchronous release and separate allocations with worker release. Those traces alone cannot isolate the effect of the worker.

### Test the real window allocator

Use a fresh pair of checkouts with the same original and patched revisions as above. Apply [the window probe](control/window.patch) on each. It calls `Shadow::owned_copy` for GPU-owned windows with synthetic offsets. This path skips aliasing and creates real D3D12 buffers without loading game data. Each run uses synchronous release and successful packing. The earlier adapter selector works with this probe too.

```powershell
git apply --whitespace=error "$review\ownedtail\control\window.patch"
if ($LASTEXITCODE) { throw 'Window probe failed to apply' }
$patched = $true  # Set to $false on the original checkout.
$settings = @{
    LARP_COPY_SLAB = '1'
    LARP_PACK_COPIES = '1'
    LARP_OPT_RELEASE_HELD = '0'
    LARP_SWEEP = '1'
    LARP_BURY_LAG = '64'
    RDNA_EXPECT_TRIM = $(if ($patched) { '1' } else { '0' })
}
$prior = @{}
try {
    foreach ($key in $settings.Keys) {
        $prior[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        Set-Item -LiteralPath "Env:$key" -Value $settings[$key]
    }
    $output = cargo test --locked -p larp-gpu --lib -- ownedslab::tests::measure_window_refill --ignored --exact --nocapture 2>&1
    $code = $LASTEXITCODE
    $output
    if ($code -or -not ($output -match 'test result: ok\. 1 passed')) { throw 'Missing or failed window test' }
    if (@($output -match 'rdna_window ').Count -ne 64) { throw 'Expected 64 window cases' }
} finally {
    foreach ($key in $prior.Keys) {
        Set-Item -LiteralPath "Env:$key" -Value $prior[$key]
    }
}
```

The window probe prints pass, recovery flag, case, gap size, idle heap bytes, live owned placement bytes, small packed count, remaining committed count inferred from the fallback, initial pool size, pool size with all copies, pool size after dropping them and host allocation time in nanoseconds. The CSV adds the unrounded requests in bytes, joined by `+`. The three pool sizes include any small heap already open when that case began.

### Repeat the recovery test

Use the same [PR 67](https://git.gtahub.st/LSKiller/vodka-rdna/commit/49355fa2e12f9d4478bdd301bee08c6c4298572a) head in two clean checkouts. Add patch 27 to B only. Apply [the recovery probe](control/recovery.patch) in both, with no other timing probes. To select a device, also apply the adapter selector once and set `RDNA_TEST_ADAPTER`. Keep Cargo target directories separate. Use `original` for PR 67 alone and `idle` for the extra patch. Each invocation prints 24 `rdna_review_restart` lines.

```powershell
$patched = $false  # Set to $true only on checkout B.
if ($patched) {
    git apply --whitespace=error "$review\ownedtail\0027-idle-tail.patch"
    if ($LASTEXITCODE) { throw 'Patch 27 failed' }
}
git apply --whitespace=error "$review\ownedtail\control\recovery.patch"
if ($LASTEXITCODE) { throw 'Recovery probe failed' }

function Test-RdnaCopyRecovery([bool]$WithPatch, [bool]$Packing) {
    $settings = @{
        RDNA_RESTART = $(if ($WithPatch) { 'idle' } else { 'original' })
        LARP_COPY_SLAB = '1'
        LARP_PACK_COPIES = $(if ($Packing) { '1' } else { '0' })
        LARP_OPT_RELEASE_HELD = '0'
        LARP_SWEEP = '1'
        LARP_BURY_LAG = '64'
    }
    $prior = @{}
    try {
        foreach ($key in $settings.Keys) {
            $prior[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
            Set-Item -LiteralPath "Env:$key" -Value $settings[$key]
        }
        $output = cargo test --locked -p larp-gpu --lib -- ownedslab::tests::measure_review_restart --ignored --exact --nocapture 2>&1
        $code = $LASTEXITCODE
        $output
        if ($code -or -not ($output -match 'test result: ok\. 1 passed')) { throw 'Missing or failed recovery test' }
        if (@($output -match 'rdna_review_restart ').Count -ne 24) { throw 'Incomplete recovery test' }
    } finally {
        foreach ($key in $prior.Keys) {
            Set-Item -LiteralPath "Env:$key" -Value $prior[$key]
        }
    }
}
Test-RdnaCopyRecovery $patched $true
```

Run the function again with `$false` as its last argument for separate copies. Run each configuration in both AB and BA order. Each process runs all cases twice. The CSV prefixes the probe output with device (`card` for RX 9070 XT, `uma` for integrated Radeon), packing flag, order, repeat, case and source. The remaining fields describe gap size, idle heap bytes, aligned request bytes, owned slab bytes, number of small packed copies, total pool bytes before setup, with live requests and after release, and times for the sweep, first request, whole batch and final drop. Timing values use nanoseconds.
