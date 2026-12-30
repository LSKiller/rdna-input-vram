# An idle detiling buffer under VRAM pressure

[Patch 21](0021-cold-detile-spare.patch) applies independently to [v1.5.0-pre.4.1](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). The change is in [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67).

The texture uploader reserves up to two 8 MiB GPU buffers to rearrange compressed texture blocks. A busy period can create the second buffer, which then stays in the pool. Recreating these buffers is expensive. The first buffer should remain warm even when the card is over budget.

## What changes

The existing card-memory sweep tries the detiling pool lock without waiting. An over-budget reading or an urgent paging request starts the idle interval for the second buffer. A later pressure sweep may release it after five seconds if the pool is still the only owner. Any use of that buffer restarts aging. A normal reading cancels aging. A worker creating another buffer and all outstanding reservations are protected. The driver release happens outside the lock.

After one removal, the uploader can still allocate a spare immediately if it needs one. To avoid repeated driver work, the sweep must observe memory use below the layer's lower target before it may remove a spare again. Repeated crossings just below the budget do not rearm the sweep. The existing limit of two buffers and CPU fallback are unchanged.

## Measurements

The [same diagnostic](control/measure-cap.patch) ran on both versions in fresh D3D12 processes on a Radeon RX 9070 XT. It created two real buffers, released the reservations and called the production pressure sweep at real five-second intervals. It temporarily lowered the layer's budget to 1 MiB in that process to exercise the over-budget condition. The Windows budget and driver settings stayed unchanged.

| Live detiling buffers after each step | Original | With patch 21 |
|---|---:|---:|
| Normal budget, idle | 16 MiB | 16 MiB |
| First pressure episode, idle for over five seconds | 16 MiB | 8 MiB |
| Second burst, idle again in the same episode | 16 MiB | 16 MiB |
| Usage recovered below target, then pressure returned | 16 MiB | 8 MiB |

The maximum saving here is **8 MiB of committed scratch space**. A workload that uses one buffer, stays within budget, or keeps both buffers busy will see no saving. The experiment measures this specific pool. It makes no prediction about total memory or frame rate.

### Cost of the next burst

[320 samples](timing.csv) from five separate processes compare a warm reservation with forced retirement and recreation. The [timing probe](control/recreate-and-read.patch) simulates recovery before each sample, advances only the sweep timestamps and alternates the order of the warm reservation. Each process runs 64 samples. The figures below are CPU wall times from the test build, in milliseconds. The 95th percentile uses nearest rank.

| Operation | Median | 95th percentile | Maximum |
|---|---:|---:|---:|
| Reuse | 0.0007 | 0.0025 | 0.0069 |
| Release | 0.3933 | 0.5161 | 4.8663 |
| Recreate | 0.7313 | 1.0641 | 11.9506 |

A first prototype allowed repeated evictions in one pressure episode. A recreation took as long as 20.7 ms in that run, motivating the one-removal limit. Individual allocation latencies vary with driver and background load. The guard reduces the number of these operations. It cannot guarantee a fast first allocation. Check frame times and streaming stalls on a constrained card before considering a merge.

### Correctness

A [separate readback test](control/recreate-and-read.patch) fills the primary buffer, uses a nonzero offset in the spare, checks ownership before submission, waits for completion and forces a retirement between cases. All 2,588,672 bytes matched CPU detiling across eight BC1, BC3, BC4, BC5, BC6H and BC7 cases. This test runs without D3D12 debug messages. The original debug-layer test still requires that layer and remains separate.

The patch by itself produced tree `7ff8b8a261ab659798bda1b918867a47f4b0351a`. It passed 898 GPU and 49 overlay tests plus its isolated pool check. The [combined checkout](../README.md#reproduce-a-review) with #64–66 and 13–21 produced tree `fdd90442138e7efa553b8d8f090ad6a65bb7e603`. All 1,894 regular workspace tests passed with `cargo test --locked --no-fail-fast --workspace`, with 52 opt-in tests outside that count. Another 27 GPU checks passed in separate processes.

## Reproduce

Use the project's Windows build prerequisites and PowerShell from an upstream checkout beside this repository. A dedicated GPU with DXGI usage counters and normal headroom is required for the budget comparison. The cap applies only in the isolated test. Each cap test takes about 21 seconds. The following leaves only patch 21 in a new worktree.

```powershell
$base = '5564fcdbd3b48e52b9ccdd1167502db2a4d4c854'
$root = (Resolve-Path ..\rdna-input-vram\detiling).Path
$cap = "$root\control\measure-cap.patch"
$probe = "$root\control\recreate-and-read.patch"
git worktree add --detach ..\rdna-detile $base
if ($LASTEXITCODE) { throw 'New checkout failed' }

function Test-DetileCase([string]$Case) {
    $name = "detile_gpu::tests::$Case"
    $output = cargo test --locked -p larp-gpu --lib $name --target-dir target -- --ignored --exact --test-threads=1 --nocapture
    $code = $LASTEXITCODE
    $output
    if ($code -ne 0 -or -not ($output -match '^test result: ok\. 1 passed')) {
        throw "Failed or missing test $name"
    }
}

Push-Location ..\rdna-detile
try {
    git apply --whitespace=error $cap
    if ($LASTEXITCODE) { throw 'Baseline diagnostic did not apply' }
    Test-DetileCase 'measure_idle_detile_buffers_with_launch_cap'
    git apply -R $cap
    if ($LASTEXITCODE -or (git status --porcelain --untracked-files=no)) { throw 'Unexpected changes' }
    git am --whitespace=error "$root\0021-cold-detile-spare.patch"
    if ($LASTEXITCODE -or (git rev-parse 'HEAD^{tree}') -ne '7ff8b8a261ab659798bda1b918867a47f4b0351a') {
        throw 'Unexpected source tree'
    }
    git apply --whitespace=error $cap $probe
    if ($LASTEXITCODE) { throw 'Diagnostics did not apply' }
    Test-DetileCase 'measure_idle_detile_buffers_with_launch_cap'
    Test-DetileCase 'pressure_trim_keeps_one_warm_detile_buffer'
    Test-DetileCase 'detile_after_reclaim_matches_cpu_without_debug_layer'
    1..5 | ForEach-Object { Test-DetileCase 'measure_spare_reacquisition' }
    git apply -R $probe $cap
    if ($LASTEXITCODE -or (git status --porcelain --untracked-files=no)) { throw 'Unexpected changes' }
} finally { Pop-Location }
```
