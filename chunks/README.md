# Scratch storage and sparse tile mappings

Both changes are available on [test/vram-chunks](https://git.gtahub.st/LSKiller/vodka-rdna/src/branch/test/vram-chunks), starting at [5564fcd](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). For individual comparisons, apply just [28](0028-scratch.patch) or [29](0029-order.patch) to a clean upstream checkout. The patches also work in either order. The measurement patches under [control](control/) are only for tests.

## 28 · Pack constants and table words from opposite ends

[Commit 7ab9123](https://git.gtahub.st/LSKiller/vodka-rdna/commit/7ab91236063e18c5e2003aeee27d2d951cafb574) keeps 256-byte allocations growing forward. It puts 16-byte-aligned table lists at the back. A four-word table followed by a constant used to leave a 240-byte hole. With two allocation fronts, the unused range stays contiguous. Both ends reset when the list gives up its buffers. Requests larger than 4 MiB still use a separate buffer.

### What Windows counted

Each of 1, 8 or 24 simultaneously held graphics lists recorded 768 pairs of a four-word table and a 256-byte constant. DXGI local usage was sampled relative to the same process after creating its empty lists and readback. The first active sample was taken after recording, before submission. The test read 16 markers per list after a fence and repeated the workload after reset.

| Lists held | Alternating · original | Alternating · patch 28 | Grouped · both |
|---:|---:|---:|---:|
| 1 | 4.25 MiB | 0.25 MiB | 0.25 MiB |
| 8 | 34 MiB | 2 MiB | 2 MiB |
| 24 | 102 MiB | 6 MiB | 6 MiB |

All first active samples matched these values on both devices, including the [normal startup](lists.csv) and [allocator prewarm disabled](lists-no-prewarm.csv) controls. Each file has 96 pairs. Only the RX 9070 XT has separate dedicated memory in this comparison. The integrated Radeon uses unified memory.

Reset returns the buffers to the spare pool. This can keep the savings visible on later recordings. The test forces four idle sweeps at the end and checks that all test allocations left the bind pool. On the RX 9070 XT, the local usage delta also returned to zero. On the integrated Radeon with 24 lists, the final DXGI delta was 497.207 MiB with startup prewarm and 69.207 MiB with it disabled, identical for both versions. Background startup work overlaps the middle samples, so use the first active column for this comparison.

Each `pool` column records the size in bytes that moved between live lists and the spare pool. The other columns are DXGI local deltas at the first fill, reset, second fill, second reset and final sweep. The tests do not alter the regular sweep policy.

### Other allocation patterns

The [RX 9070 XT](scratch-rx.csv) and [integrated Radeon](scratch-uma.csv) runs used optimized test binaries, graphics and compute queues, eight alternating A/B and B/A repetitions per workload, and three waves per process. A is upstream. B is patch 28. Each wave used a shader to read the constant vector and both ends of selected table entries through independent GPU addresses. The first wave starts with an empty scratch pool.

| Workload per list | Original | Patch 28 |
|---|---:|---:|
| 128 alternating pairs | 0.25 MiB | 0.25 MiB |
| 768 alternating pairs, either order | 4.25 MiB | 0.25 MiB |
| 768 alternating pairs with 16 words per table | 4.25 MiB | 0.25 MiB |
| 768 tables first, then constants | 0.25 MiB | 0.25 MiB |
| 768 pairs, 256 bytes per allocation | 4.25 MiB | 4.25 MiB |
| 10,000 alternating pairs | 8.25 MiB | 4.25 MiB |
| 16,384 alternating pairs | 8.25 MiB | 8.25 MiB |

Across 256 process pairs, 384 of 768 wave comparisons saved 4 MiB and the rest tied. Each version handled 2,913,792 pairs of requests and 37,824 selected shader outputs. The warm median CPU fill time for 768 alternating pairs on the RX 9070 XT changed from 0.237 to 0.242 ms. For 10,000 pairs both medians were 3.091 ms. These timings exclude GPU execution.

A [forced fallback](scratch-upload.csv) used regular test builds and four repetitions for another 128 process pairs. Both versions kept the tested allocations in system upload memory. The `mapped` column describes device support, while `card` and `pc` identify the actual accounting. Fallback savings apply to system memory.

## 29 · Preserve tile order

[Commit 8ff6dea](https://git.gtahub.st/LSKiller/vodka-rdna/commit/8ff6deaa858b83aa95fa85ae67bd61015fbad464) consumes preallocated pieces from the front. Popping them from the back reversed the relationship between increasing virtual tiles and adjacent physical tiles. Matching order lets the existing merge code combine neighboring ranges. Existing mappings remain in place. Excess allocations are dropped after releasing the registry lock.

| Case | Original regions | New regions | Calls before and after |
|---|---:|---:|---:|
| One tile | 1 | 1 | 1 |
| Eight adjacent tiles | 8 | 1 | 1 |
| 96 tiles in one heap | 96 | 1 | 1 |
| 96 tiles across two heaps | 96 | 2 | 2 |
| 48 tiles with an existing middle span | 48 | 3 | 1 |
| Eight 1 MiB position chunks | 8 | 1 or 2 | 1 or 2 |
| Four geometry chunks on either queue | 4 | 1 | 1 |

The [default](order-default.csv) and [small heap](order-small.csv) runs cover 224 process pairs. Both versions mapped 25,376 tiles per side across the two files. Each test wrote and read the first and last four bytes of every 64 KiB tile, waited for the GPU, then checked unmaps and outstanding references. Region counts fell in 192 pairs and tied in 32. The number of API calls and the allocated bytes stayed the same in each pair.

For 96 tiles with default settings, median CPU time inside the mapping update fell from 1.1570 to 0.0657 ms on the RX 9070 XT and from 0.9867 to 0.3533 ms on the integrated Radeon. Small cases can cost slightly more. The eight-tile case on the RX 9070 XT went from 0.0568 to 0.0570 ms. These are isolated samples with measurement counters, without game workloads or FPS data.

A [separate contention check](control/race-control.patch) uses six threads to acquire overlapping spans while releasing old ones. In 64 rounds per run it verifies the live user count, pending mapping set, unique heap offsets and held bytes before any mappings are sent. Four runs passed on each device. It does not simulate concurrent GPU submission.

## Reproduce the checks

Use a Windows D3D12 test machine with the upstream Rust and DXC build prerequisites. The captures used one AMD Radeon RX 9070 XT and one AMD Radeon(TM) Graphics device. The adapter selector compares the requested name to the DXGI device report. Identical names select the first match.

### Regular source trees

From the directory containing [the review helper](../tools/New-RdnaReview.ps1), save `$review = (Get-Location).Path`. Point `$source` to an existing full source clone and `$dest` to an unused directory. The helper creates local commits and verifies the source tree at each step. Use a configured local Git identity. The GTA Hub helper needs the fork history for the combined set.

```powershell
& "$review\tools\New-RdnaReview.ps1" -Set VramChunks -Source $source -Destination $dest
if ($LASTEXITCODE) { throw 'Checkout failed' }
Push-Location $dest
try {
    cargo test --workspace --locked -- --test-threads=1
    if ($LASTEXITCODE) { throw 'Workspace tests failed' }
    python -B "$review\tools\gpu_checks.py" --expect 15
    if ($LASTEXITCODE) { throw 'GPU checks failed' }
} finally {
    Pop-Location
}
```

| Set | Tree | Regular tests passed | Ignored | Isolated GPU tests | Repeated per GPU |
|---|---|---:|---:|---:|---:|
| `VramChunks` | `a7c88f7a55bcf1c02a3665f042680c00664788e6` | 1,865 | 40 | 15 | 3 |
| `WithChunks` | `4f5c401a09b01d18b90ec66b2dcb6d306601ff3d` | 1,901 | 59 | 34 | 21 |

The repeated tests use [the adapter selector](../tools/d3d12-test-adapter.patch) and `gpu_checks.py --adapter "AMD Radeon RX 9070 XT" --expect 3` or `--expect 21`. Substitute your device name. The regular builds exclude all measurement patches. Across the four PR heads and experiments 24, 25, 26, 28 and 29, all 2,304 single additions to the 512 possible subsets produced one consistent tree per resulting subset. This checks source compatibility. Only the listed builds were run here.

### Paired runs

Use separate fresh A and B worktrees at `5564fcd` for each row below. Apply the runtime patch to B only. Apply [the adapter selector](../tools/d3d12-test-adapter.patch) and the listed controls to both checkouts with `git apply --whitespace=error`. Keep the controls separate, as some append tests at the same location.

| Runner | B only | On both sides after the selector | Cargo profile | Runner options |
|---|---|---|---|---|
| [scratch_compare.py](control/scratch_compare.py) | 28 | [scratch-control](control/scratch-control.patch) | Release | One adapter per output file |
| [scratch_compare.py](control/scratch_compare.py) | 28 | [scratch-control](control/scratch-control.patch) and [scratch-upload](control/scratch-upload.patch) | Test | `--force-upload --repeats 4` |
| [lists_compare.py](control/lists_compare.py) | 28 | [lists-control](control/lists-control.patch) | Test | First use the default. Repeat with `--no-prewarm` |
| [order_compare.py](control/order_compare.py) | 29 | [order-control](control/order-control.patch) | Release | First use the default. Repeat with `--small-heaps` |

For each side, build from its source root with a different Cargo target directory. The test binary path appears on the final line. Keep each binary in its build directory with its dependencies. Use this command for the release rows and omit `--release` for the regular test profile.

```powershell
cargo test --locked --release -p larp-gpu --lib --no-run
```

Set `$a` and `$b` to the two absolute test binary paths. From a source root, run the matching Python script. It requires a new output file, starts a fresh process for each side and alternates the order. The lists probe requires GPU upload support and DXGI memory reporting.

```powershell
$devices = @('--adapter', 'AMD Radeon RX 9070 XT', '--adapter', 'AMD Radeon(TM) Graphics')
python -B "$review\chunks\control\lists_compare.py" $a $b measured.csv @devices
python -B "$review\chunks\control\lists_compare.py" $a $b control.csv @devices --no-prewarm
```

For the contention check use patch 29, the adapter selector and [race-control](control/race-control.patch) on a fresh checkout. Set `$env:RDNA_TEST_ADAPTER` to the exact device name for that process. Run `cargo test --locked -p larp-gpu --lib sparse::overlapping_sparse_allocations -- --exact --ignored --nocapture --test-threads=1` and confirm one test passed on that device.

### Diagnostics and offline validation

The upstream `diagnostics` feature has a borrow conflict in the cached table path and an outdated call to `copyback::behind` in a hardware test. The [optional fix](../tools/diagnostics-build.patch) copies the integer pipeline ID before borrowing the table and closes the readback commands through the current submission tail. Apply it separately on a clean source tree.

```powershell
git apply --whitespace=error "$review\tools\diagnostics-build.patch"
cargo check --locked -p larp --features diagnostics
cargo test --locked -p larp-gpu --features diagnostics --lib -- --test-threads=1
cargo test --locked -p larp-gpu --features diagnostics --lib copyback::readbacks::tests::readback_write_ranges_on_hardware -- --exact --ignored --nocapture --test-threads=1
```

With this fix, the diagnostics application check passed on upstream. The GPU library passed 896 tests on upstream, 898 on `VramChunks` and 929 on `WithChunks`. The separate hardware test identified both a matching and a deliberately different readback on each tree.

Run `python -B "$review\tools\test_chunks.py"` to validate the seven recorded CSV files without a GPU. It verifies the cases, counts, memory columns and region counts. It does not impose timing thresholds. For a game comparison, keep the same route, graphics settings, shader cache state and device. Check frame times and the host memory logs near a busy transition with many simultaneously recorded lists.
