# Let an invalid ray tracing table release its buffers

[Patch 23](0023-stale-ray-tracing-table.patch) applies to [the upstream base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). It is the final commit of [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67) and the [last source change in the GTA Hub test series](https://git.gtahub.st/LSKiller/vodka-rdna/commit/fb4334231dddfe1b9df3cbe3ef1ca83e1d7021c4). It changes `rt.rs` and the existing once-per-second host sweep in `host.rs`.

When a scene removes a bottom-level acceleration structure, the layer advances the version of the table used for top-level builds. A later build would replace the old table. If those builds stop, its cache entry could keep the old buffers and their allocations for the rest of the session.

The sweep tries the cache lock once. It checks the current version under the lock, keeps a current table and skips a busy cache. It drops a displaced reference after unlocking. Recorded lists and existing top levels keep their references to the buffers, slab allocations and sparse spans. The change neither starts a new worker nor rebuilds a table. It leaves the reusable upload slab alone.

## Controlled comparison

The [D3D12 probe](control/snapshot-endings.patch) inserts synthetic bottom-level records backed by real GPU buffers and removes them through the normal map path. It then submits work without requesting another table. These [measurements](endings.csv) are allocations tagged to the ray tracing pool on a Radeon RX 9070 XT, in MiB above a warm baseline. The test uses 4 MiB shared slabs and runs each build in a fresh process.

| Workload | Tagged at removal | After the first sweep with delayed retirement | Final control | Final patch |
|---|---:|---:|---:|---:|
| One committed 40 MiB buffer | 40 | 40 | 40 | 0 |
| Twelve 1 MiB leases | 12 | 12 | 12 | 0 |
| Three 1 MiB leases with a recorded list | 4 | 4 | 4 | 0 |
| One committed 40 MiB buffer with a recorded list | 40 | 40 | 40 | 0 |
| Four 1 MiB leases with another owner | 4 | 4 | 4 | 0 |

With `LARP_SWEEP=1` and `LARP_BURY_LAG=64`, the first two patched cases returned their leases on the first sweep. The buffers remained tagged until the normal delay elapsed. With `LARP_SWEEP=0` the same cases reached zero at the first sweep. The final readings follow release of the last outside owner and 68 synchronous submissions. A later request for an empty table also cleared the control.

The two list cases copied a total of 64 bytes of table entries through a gated graphics queue in each run. Both readbacks matched the expected names and addresses. A separate owner held all four of its leases through 68 submissions. An unchanged version also kept the original table.

These are lifetime tests. Returning a placed resource to a shared heap can free space for reuse without lowering the driver’s resident memory. Peak usage was unchanged in these cases. No ray tracing dispatch, real scene transition or frame-rate measurement was performed. Large tables can move release work to the sweep. Check frame times in a game before merging.

## Sweep cost

A stale table can take time to release on the submitting thread. In this [release build sample](sweep-cost.csv), each case held 32 MiB in eight 4 MiB D3D12 slabs. Splitting the same payload into many small allocations increased the cost when the table held the last reference to each allocation.

| Leases | Other owners at sweep | Median (µs) | Maximum (µs) |
|---:|---|---:|---:|
| 8 | None | 12.55 | 33.4 |
| 512 | None | 63.2 | 72.4 |
| 4,096 | None | 393.9 | 439.4 |
| 32,768 | None | 2,870.8 | 3,098.0 |
| 32,768 | Each lease retained separately | 230.7 | 265.9 |
| 32,768 | One shared hold retained | 1.85 | 2.7 |

The [test-only probe](control/sweep-cost.patch) times the cache check and drop inside the ordinary sweep. It excludes the wait, queue submission and later deferred retirement. It uses a synthetic stale table, real GPU buffers and empty ranges and sparse spans. The two retained cases model individual references (`map`) and a shared reference (`top`). Both kept all 32 MiB until the additional owner went away. Each case ran six times in alternating order. No rays were dispatched. The largest sample took about 3.10 ms. Check frame times around large scene changes before adopting patch 23.

Start in a clean source checkout containing patch 23 beside this repository. Use a fresh PowerShell session and a D3D12 device with ray tracing support.

```powershell
$probe = (Resolve-Path ..\rdna-input-vram\raytracing\control\sweep-cost.patch).Path
git apply --whitespace=error $probe
if ($LASTEXITCODE) { throw 'Probe failed to apply' }
try {
    $env:LARP_SWEEP = '1'
    $env:LARP_BURY_LAG = '64'
    $env:LARP_RT_SLAB_MB = '4'
    cargo test --locked --release -p larp-gpu --lib --target-dir target -- rt::stale_table_sweep_cost --ignored --exact --nocapture --test-threads=1
    if ($LASTEXITCODE) { throw 'Timing check failed' }
} finally {
    git apply -R $probe
    if ($LASTEXITCODE) { throw 'Could not remove the probe' }
}
```

Expect 36 lines beginning with `trim_cost,`. The remaining fields match the CSV, with timings in nanoseconds.

### Optional comparison for large tables

The [free-range patch](coalesce-free-runs.patch) reduces work inside the ray tracing allocator. When a returned range touches a free run on its left, the allocator can extend that entry in place. It still folds in any right neighbor. The rules for first-fit placement, buffer ownership and deferred retirement stay the same. The patch is available separately. It is absent from the three PRs and from the test branch's runtime code.

A [paired comparison](coalescing.csv) used the same six cases as the sweep test above. Build A was `fb4334231d` with the timing probe. Build B added the allocator change. The three pairs ran in AB, BA, AB order, with six passes per process. All 108 matched rows had the same byte counts after the sweep. The table shows CPU time inside the sweep for the cases where it dropped the last reference. Each median covers 18 observations per variant.

| Leases | A median (µs) | B median (µs) | A maximum (µs) | B maximum (µs) |
|---:|---:|---:|---:|---:|
| 8 | 12.6 | 12.1 | 36.9 | 34.2 |
| 512 | 62.7 | 56.05 | 69.6 | 63.4 |
| 4,096 | 383.45 | 332.2 | 455.5 | 381.4 |
| 32,768 | 2,471.1 | 2,225 | 2,643.7 | 2,403 |

For 32,768 leases, B finished sooner in 17 of 18 paired observations. When each lease still had another owner, the median changed from 213.50 to 215.05 µs. Timing varies between runs. Compare A and B within this series. The earlier six-pass sample is separate. This experiment provides no evidence of extra VRAM savings or improved frame rates.

The new unit test covers all 1,793 valid contiguous returns across every free-slot pattern in an eight-slot model. A separate comparison of the two free lists matched all first-fit results and free ranges across 524,288 mixed operations with 64 seeds.

On upstream `5564fcd` with this patch alone, all 897 enabled GPU library tests and 13 isolated GPU checks passed. The source tree was `4c683d21c3ae5750af67550e0587df9d1b296e2a`. The same patch on the combined source (`fb4334231d`) produced tree `48ea5c9c35e8d01b31c1cedcb00bd95d7297789d` and passed 1,897 enabled workspace tests plus 29 isolated GPU checks.

To reproduce, run the [sweep check](#sweep-cost) on a clean source checkout first. In that checkout, apply the optional patch and run its test. Use a separate target directory for each worktree.

```powershell
$extra = (Resolve-Path ..\rdna-input-vram\raytracing\coalesce-free-runs.patch).Path
git apply --whitespace=error $extra
if ($LASTEXITCODE) { throw 'Allocator patch failed to apply' }
cargo test --locked -p larp-gpu --lib --target-dir target -- rt::slab_tests::returning_any_allocated_range_preserves_the_other_free_runs --exact
if ($LASTEXITCODE) { throw 'Allocator test failed' }
```

Repeat the sweep check with the optional patch in place, then use `git apply -R $extra` to remove it. Only compare timings when both builds report one passing timing test and 36 measurements. The timing probe needs patch 23. The allocator patch also applies to upstream on its own.

## Verification

The standalone tree `86f0910cf6417196d70fd952cb5e952614da70e1` passed 897 GPU and 49 overlay library tests, plus the isolated list ownership check. The [combined checkout](../README.md#reproduce-a-review) with `-Set RayTracing` produced `0bec5b24c71f764ea06a88ef7a095aeaa8802bd0`. All 1,896 enabled workspace tests passed. The 54 opt-in tests are outside that count. Another 29 selected GPU tests passed in separate processes.

After fetching the same tree from GTA Hub, the [test-only adapter selector](../TESTING.md#small-adapters-and-systems-with-two-gpus) confirmed all 16 selected host checks on each of an RX 9070 XT and an integrated Radeon. These are repeat runs of a subset.

## Reproduce the comparison

Use the project's Windows build prerequisites and a D3D12 device with hardware ray tracing. From an upstream checkout beside this repository, start a fresh PowerShell session and choose a new worktree directory. The diagnostic only adds a test. It runs on both source revisions. The final reverse application removes that test, leaving patch 23 in the new worktree.

```powershell
$review = (Resolve-Path ..\rdna-input-vram\raytracing).Path
$probe = Join-Path $review 'control\snapshot-endings.patch'
git worktree add --detach ..\check-rt-cache 5564fcdbd3b48e52b9ccdd1167502db2a4d4c854
if ($LASTEXITCODE) { throw 'Worktree failed' }
Push-Location ..\check-rt-cache
try {
    git apply --whitespace=error $probe
    if ($LASTEXITCODE) { throw 'Probe failed to apply' }
    $env:LARP_RT_SLAB_MB = '4'
    $env:LARP_BURY_LAG = '64'
    foreach ($patched in '0','1') {
        if ($patched -eq '1') {
            git apply --whitespace=error "$review\0023-stale-ray-tracing-table.patch"
            if ($LASTEXITCODE) { throw 'Source patch failed to apply' }
        }
        $env:RDNA_EXPECT_TRIM = $patched
        foreach ($mode in '1','0') {
            $env:LARP_SWEEP = $mode
            cargo test --locked -p larp-gpu --lib --target-dir target -- rt::snapshot_endings --exact --ignored --nocapture --test-threads=1
            if ($LASTEXITCODE) { throw 'Comparison failed' }
        }
    }
    git apply -R $probe
    if ($LASTEXITCODE) { throw 'Could not remove the diagnostic' }
} finally {
    Pop-Location
}
```

Expect one passing test and five `snapshot,` lines per invocation. Each line contains the case and the last seven columns of the CSV. Use a fresh session for normal tests so the diagnostic environment settings stay local to this comparison.
