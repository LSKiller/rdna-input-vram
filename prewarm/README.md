# Optional experiment 30 · Startup allocator budget

The [patch](0030-budget.patch) limits speculative D3D12 command allocators when the process has little memory left. Leave it out of the default comparison. It helped the integrated Radeon under deliberately low launch budgets and delayed some first-use work at the lowest settings. We saw no dedicated VRAM savings on the RX 9070 XT.

## What changes

The startup worker normally fills three free lists with 240 direct, 20 copy and 144 bulk direct allocators. Those 404 allocators accounted for 428 MiB in the local DXGI segment on the integrated Radeon and 404 MiB in the shared segment on the discrete card. They retain their backing store after reset.

- On unified memory, check the current DXGI local usage against the existing target. Apply the smaller of the system and launch budgets, then leave the larger of 160 MiB and one thirty-second of that budget as headroom.
- On a discrete device, check the shared segment against three quarters of its budget. A low local launch cap alone does not cut this pool.
- The worker checks before starting and every eight successful allocations. This is a soft stop. The last group and other work can cross the target. An unknown architecture or unavailable budget keeps the original behavior.
- Demand, submission, reset and the existing `LARP_ALLOC_PREWARM=0` override stay unchanged. A missing allocator can still be created on demand. No extra memory query runs on the recording path.

The patch reads the launch limit directly so that startup does not refresh the frame's cached memory sample. If #67 has landed, maintainers can also use its `cardmem::capped` helper to apply the limit.

## Measured effects

The [raw capture](startup.csv) contains 256 paired runs on two adapters. Each scenario ran eight times per adapter, alternating the order. The table shows medians on the integrated AMD Radeon. Each row uses the real background worker, then opens 32 more direct lists. The first pair of columns measures the local usage increase during prewarm. The last pair measures the CPU time to open those 32 lists **after** the worker finished.

| Launch budget | Original | Patch 30 | Original opening time | Patch 30 opening time |
|---|---:|---:|---:|---:|
| System default | 428 MiB | 428 MiB | 1.578 ms | 1.516 ms |
| 4,096 MiB | 428 MiB | 428 MiB | 1.649 ms | 1.522 ms |
| 512 MiB | 428 MiB | 287.75 MiB | 1.582 ms | 1.559 ms |
| 256 MiB | 428 MiB | 25.5 MiB | 1.564 ms | 1.939 ms |
| 128 MiB | 428 MiB | 0 MiB | 1.569 ms | 3.068 ms |
| Prewarm off | 0 MiB | 0 MiB | 3.265 ms | 3.216 ms |

At 512 MiB, the worker took 19.278 ms on the original and 13.613 ms with the patch. After submission, the local usage increase was 429.125 vs 288.875 MiB, including the test queue. With 24 lists already held in the controlled `target` scenario, prewarm added 428 vs 255 MiB. The two measurements use different starting points.

The RX 9070 XT had ample shared memory throughout. With prewarm enabled, both versions added 404 MiB of shared memory and zero local bytes during this step. With default settings its median worker time was 22.269 vs 22.659 ms. The high shared usage branch has boundary tests only.

These are isolated test-profile measurements. The low budgets were set with the same API as `--card-budget`. They do not model a normally configured integrated GPU or a full game launch. On a constrained device, compare first-load frame times before adopting this policy.

## Reproduce

Use the [review helper](../tools/New-RdnaReview.ps1) to prepare a fresh `Upstream` checkout at `5564fcd` or `WithChunks` for the combined comparison. Set `$review` to the absolute directory containing `prewarm` and `tools`. Apply only the runtime patch for the regular checks.

```powershell
git apply --whitespace=error "$review\prewarm\0030-budget.patch"
cargo test --locked --workspace -- --test-threads=1
python -B "$review\tools\gpu_checks.py" --expect 13
```

| Starting checkout | Tree after applying 30 | Regular tests passed | Ignored | Isolated GPU tests | Repeated per GPU |
|---|---|---:|---:|---:|---:|
| Upstream | `55b5bd9d9bc32ad95b1c71c31e9ff54a3101607c` | 1,865 | 38 | 13 | 1 |
| WithChunks | `50a52faf149229f30299a499bd18c56b691e5e95` | 1,903 | 59 | 34 | 21 |

Use `--expect 34` for the latter checkout or `--skip-large-heap --expect 33` on a smaller adapter. To repeat the adapter-specific subset, apply [the selector](../tools/d3d12-test-adapter.patch) and use `--adapter` with the exact device name and the matching count in the last column.

### Build and run both sides automatically

Use [the comparison helper](../tools/measure_vram.py) with Python 3.10 or later from a local checkout of the original project. Choose a new output directory outside that checkout. Give the exact DXGI adapter name and, if necessary, the location of the SDK shader compiler with `--dxc`.

```powershell
python -B "$review\tools\measure_vram.py" startup --output ..\startup-run --adapter "AMD Radeon(TM) Graphics"
```

The two local clones, builds and `startup.csv` stay under the output directory. To use the second adapter in the same run, add another `--adapter` argument. For a shorter test, add `--repeats 2`.

### Capture a new pair manually

Make two fresh upstream checkouts. Apply 30 only to B. On each, apply the selector and [test control](control/warm-control.patch) with `git apply --whitespace=error`. Set distinct absolute `$env:CARGO_TARGET_DIR` paths and run `cargo test --locked -p larp-gpu --lib --no-run` from each checkout. Keep the two binaries in their respective build folders and assign their absolute paths to `$a` and `$b`. From a source root, run the [comparison](control/warm_compare.py) with the actual DXGI adapter name.

```powershell
python -B "$review\prewarm\control\warm_compare.py" $a $b measured.csv --adapter "AMD Radeon(TM) Graphics"
python -B "$review\tools\test_prewarm.py"
```

The runner accepts multiple `--adapter` arguments and requires a fresh output path. Each side runs in a separate process. The six `worker_` scenarios observe the normal worker. The other ten call the original prewarm entry point synchronously after opening the specified number of lists. Each run closes the lists, submits any recorded lists on a private queue, waits for completion and checks that all four allocator kinds remain available. No game files are used.

Columns ending in `_a` and `_b` refer to the original and patched binaries. Memory deltas are in bytes from the prewarm starting point. The `end_` columns include the queue and later demand. Times are in nanoseconds. The last command checks the published capture offline, including pool sizes and release counts. It places no requirements on timings on another PC.
