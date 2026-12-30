# Avoid overlapping raw reflection grids on resize

[Patch 24](0024-idle-ray-grid.patch) is an optional follow-up to the four reviews. Apply it separately to [upstream 5564fcd](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854) or to `FourReviews`. It changes only the experimental raw Ray Reconstruction path (`LARP_RR_RAW`, off by default).

The cache holds an R32 texture of ray words plus one row for the frame number. On a size change it used to allocate the next grid while still holding the previous one. The patch drops the cache reference first. A recorded copy or resolve keeps its own reference until the list releases it. A cache hit reuses the texture. If allocation fails, the slot stays empty. An intervening resolve leaves the title output intact and the next copy can retry.

## Controlled comparison

The [comparison patch](control/compare.patch) runs the old allocation order and the patched helper with the same D3D12 texture factory. We tested eight cases four times in alternating order on each of an AMD Radeon RX 9070 XT and an integrated AMD Radeon. Each case had the same counts on every repetition and both devices. The [64 paired results](resize.csv) record bytes attributed to committed textures by the Ray Reconstruction pool.

| Grid change | Old grid still held by another owner | Original peak (MiB) | Patched peak (MiB) | Difference (MiB) |
|---|---|---:|---:|---:|
| 1920×1080 ↔ 3840×2160, both directions | No | 40.3125 | 31.875 | 8.4375 |
| 2560×1440 → 1280×720 | No | 18.75 | 15 | 3.75 |
| 1920×1080 → 1920×1081 | No | 16.875 | 8.4375 | 8.4375 |
| 1920×1080 → 2560×1080 | No | 19.6875 | 11.25 | 8.4375 |
| 1920×1080 unchanged | No | 8.4375 | 8.4375 | 0 |
| 1920×1080 ↔ 3840×2160, both directions | Yes | 40.3125 | 40.3125 | 0 |

For each case, the peak includes the initial allocation, the instant after creation inside the factory and the bytes still held after the call. A cache hit has zero creations, so its factory columns are zero. Both versions ended on the same number of bytes after the extra owner let go. The improvement is temporary. On unified memory the pool counts resource lifetimes in shared memory. These figures cannot predict total VRAM, driver residency, frame times or game performance.

A separate queue test held real D3D12 barriers behind a fence, replaced the cached grid and verified the old 15 MiB grid stayed alive until the list was released. This passed on both adapters. The regular tests also cover refusal and retry, same-size reuse, shader output and frame-number handling. No NGX runtime or game was used.

## Reproduce

From a clean source checkout, set `$review` to the absolute path of this patch repository or to `scripts/rdna-review` in the `test/input-vram` branch. Use the project's Windows build prerequisites and a dedicated target directory for this checkout.

```powershell
git apply --whitespace=error "$review\raygrid\0024-idle-ray-grid.patch"
if ($LASTEXITCODE) { throw 'Patch 24 failed' }
cargo test --locked -p larp-gpu --lib -- rr::raw::tests:: --test-threads=1
if ($LASTEXITCODE) { throw 'Raw grid tests failed' }
cargo test --locked -p larp-gpu --lib -- rr::raw::tests::a_recorded_list_keeps_its_ray_grid_across_a_resize --ignored --exact --nocapture
if ($LASTEXITCODE) { throw 'Queue check failed' }
git apply --whitespace=error "$review\raygrid\control\compare.patch"
if ($LASTEXITCODE) { throw 'Comparison patch failed' }
cargo test --locked -p larp-gpu --lib -- rr::raw::tests::compare_ray_grid_resizes --ignored --exact --nocapture
if ($LASTEXITCODE) { throw 'Grid comparison failed' }
```

The optional [adapter selector](../tools/d3d12-test-adapter.patch) accepts an exact DXGI description in `RDNA_TEST_ADAPTER`. The two test-only patches stay outside the measured source tree. With 24 alone the source tree is `3f699ce086a4cb2b96d9b3bce40bf700e4548885` and passed 1,864 enabled workspace tests, with 39 opt-in cases excluded and 14 GPU checks run separately. With 24 on `FourReviews`, the tree is `81f65e3b2e17ab9df76efb8fe9bcda22a30dc60f`. It passed 1,897 enabled workspace tests, with 55 opt-in cases excluded and 30 GPU checks run separately.
