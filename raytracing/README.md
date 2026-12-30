# Let an invalid ray tracing table release its buffers

[Patch 23](0023-stale-ray-tracing-table.patch) applies to [the upstream base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). It is also the [last source change in the GTA Hub test series](https://git.gtahub.st/LSKiller/vodka-rdna/commit/fb4334231dddfe1b9df3cbe3ef1ca83e1d7021c4). It changes `rt.rs` and the existing once-per-second host sweep in `host.rs`.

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
