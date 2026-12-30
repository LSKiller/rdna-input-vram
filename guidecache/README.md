# Release idle Ray Reconstruction outputs under pressure

[Patch 26](0026-idle-rr-targets.patch) targets the optional hit distance and fallback reactive mask. It applies to [the upstream base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854) or to `FourReviews`. It works independently of [24](../raygrid/README.md) and [25](../livetables/README.md).

The host already checks memory before submissions at most once per second. An output becomes eligible after six samples strictly above budget with no intervening request for it. That spans at least five seconds of sampling. A request resets its own counter. A missing reading or usage at or below budget interrupts the count. The sweep skips a busy lock and drops resources outside the lock. A command list still holding a texture keeps it alive.

Recreating either output during the same pressure episode keeps it warm until usage falls below the existing lower target. This reduces repeated allocation when an input comes and goes. The three primary guides stay cached.

## What the comparison measures

The [probe](control/pressure.patch) creates real D3D12 resources on each device. It feeds identical requests to the same build with simulated readings of 1 GiB used (A) or 5 GiB used (B) against a 4 GiB budget. It advances the sample count directly without exhausting the device or waiting between samples. These are differences in bytes charged to the Ray Reconstruction pool. The integrated Radeon uses shared memory. Driver residency, game frame times and NGX behavior remain unmeasured.

| Resolution | Mask idle (MiB) | Hit distance idle (MiB) | Both idle (MiB) | All five idle, experimental policy only (MiB) |
|---|---:|---:|---:|---:|
| 1920 × 1080 | 2.5 | 4.5 | 7 | 54.8125 |
| 2560 × 1440 | 3.75 | 7.5 | 11.25 | 97.5 |
| 3840 × 2160 | 8.4375 | 15.9375 | 24.375 | 215.625 |

The [576 pairs](pressure.csv) cover two devices, two policies, three sizes and six cases. Each combination ran in two batches of four passes with balanced AB and BA order. In `mask`, `hit` and `both`, the named outputs go unused for six samples while other inputs stay active. In `all` there are no conversions for 16 samples. Neither policy freed anything in `active` (all requested for 16 samples) or `short` (five idle samples). A second period of high readings after a refill kept the cache intact.

### Why the primary guides stay warm

The [full-set experiment](control/full-set.patch) also drops the three primary guides after 16 idle samples. Compare the next request for all outputs in the 4K `all` case. These are host times for one cache lookup including recreation in a test build, across eight pairs per row.

| Device | Policy | Median (ms) | Maximum (ms) |
|---|---|---:|---:|
| Radeon RX 9070 XT | Optional only | 1.134 | 1.147 |
| Radeon RX 9070 XT | Full set | 6.635 | 6.817 |
| Integrated Radeon | Optional only | 1.548 | 1.846 |
| Integrated Radeon | Full set | 15.156 | 19.218 |

On the RX 9070 XT with the three primary guides in active use (`both`, 4K), the median was 1.123 ms and the slowest refill took 1.269 ms. The CSV separates the longest single sweep from the next lookup. Times are in nanoseconds. Compare like cases across runs. Repeated frame-time spikes when an input returns would be a reason to hold this change back.

## Reproduce

Start with a clean worktree on `5564fcd` and an independent Cargo target directory for each variant. Set `$review` to the absolute path of this repository or the fork's `scripts/rdna-review` directory. To choose a device, first apply [the test-only adapter selector](../tools/d3d12-test-adapter.patch) and set `RDNA_TEST_ADAPTER` to its exact DXGI description.

```powershell
git apply --whitespace=error "$review\guidecache\0026-idle-rr-targets.patch"
if ($LASTEXITCODE) { throw 'Patch 26 failed' }
cargo test --locked -p larp-gpu --lib -- rr::convert::tests::pressure_trims_only_optional_guides_and_honours_the_recorded_list --ignored --exact --nocapture
if ($LASTEXITCODE) { throw 'Guide lifetime check failed' }
```

The check records a conversion and holds the graphics queue behind a fence, then verifies that memory stays charged until the list is released. It runs without a game or the NVIDIA runtime. Patch 26 alone produced tree `935b04e5f31214e1cb9f99bb27b3b84a974562b3` and passed 1,864 enabled workspace tests and 14 separate GPU checks.

For timings continue in that worktree. Run again in a separate clean worktree from the start with `$full = $true` for the aggressive variant. The flag only tells the test which behavior to expect. Neither the [test branch](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/vram-next) nor the review combinations include the aggressive variant.

```powershell
$full = $false
$prior = $env:RDNA_TEST_FULL_TRIM
try {
    $env:RDNA_TEST_FULL_TRIM = $null
    if ($full) {
        git apply --whitespace=error "$review\guidecache\control\full-set.patch"
        if ($LASTEXITCODE) { throw 'Full-set variant failed to apply' }
        $env:RDNA_TEST_FULL_TRIM = '1'
    }
    git apply --whitespace=error "$review\guidecache\control\pressure.patch"
    if ($LASTEXITCODE) { throw 'Timing probe failed to apply' }
    foreach ($batch in 0,1) {
        cargo test --locked -p larp-gpu --lib -- rr::convert::tests::measure_idle_guide_pressure --ignored --exact --nocapture
        if ($LASTEXITCODE) { throw 'Timing comparison failed' }
    }
} finally {
    $env:RDNA_TEST_FULL_TRIM = $prior
}
```

Each batch should report one passing test and 144 `rdna_rr_idle` lines. Pair A and B by device, policy, batch, pass, resolution and case. The first two byte values are the full and remaining pool sizes. Subtract B's remaining bytes from A's to recover `saved_bytes`. The last two columns in each log line are the longest sweep and the next request time.
