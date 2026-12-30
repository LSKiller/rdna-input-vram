# Release unusable ray tracing table slabs

[Patch 25](0025-live-slab-tail.patch) applies to the [upstream base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854) or to `FourReviews`. It can be tested independently of [24](../raygrid/README.md).

The ray tracing instance pass reads two arrays per snapshot from a CPU-visible GPU buffer. Even the empty snapshot needs two aligned regions of 256 bytes each. A full buffer or one with only 256 bytes left cannot supply another slice. The cache used to retain that buffer until a later allocation replaced it. The patch passes the last cursor reference to the final snapshot and skips caching an unusable tail on a fresh allocation.

The append-only allocation order stays the same. A larger request that cannot fit leaves the cursor intact until a replacement succeeds. Earlier snapshots, recorded lists and pending retirements keep their existing references. Patch 23 handles references to a stale snapshot. Patch 25 handles the separate upload cursor.

## Paired checks

The same [readback probe](control/readback.patch) ran on the base and patched builds with a graphics queue held behind a fence. It copies the first and last table and offset elements of every slice to a readback buffer. The list retains each source while the snapshot is dropped. After the fence, the test verifies the 24 bytes sampled per slice, checks the pool before and after releasing the list, then empties the remaining cache before the next case.

| Entries per snapshot | Tail on original (bytes) | Original after list release (MiB) | Patched after list release (MiB) |
|---|---:|---:|---:|
| 1 | 2,096,640 | 2 | 2 |
| 26,208 × 4 | 0 | 2 | 0 |
| 13,104 × 8 | 0 | 2 | 0 |
| 104,848 | 0 | 2 | 0 |
| 131,072 | 0 | 2.5 | 0 |
| 104,832 | 512 | 2 | 2 |
| 104,832 then 1 | 0 | 2 | 0 |
| 104,816 then 1 | 256 | 2 | 0 |
| 104,864 | 0 | 2.0625 | 0 |
| 1 then 131,072 | 0 | 2.5 | 0 |

The [160 paired measurements](retention.csv) cover ten cases, two run orders, two adapters, synchronous and worker retirement, and both GPU upload and the forced PC upload fallback. The held bytes during GPU work and all sampled data matched in every pair. In 128 pairs the patched cursor let go of 2–2.5 MiB earlier. Both versions kept the reusable tails in 32 pairs. A tail value of `-1` means the cursor was empty.

The RX 9070 XT used CPU-visible VRAM in the default path. The integrated Radeon uses unified memory. With forced fallback the difference was in the upload pool on the PC. The figures describe resource ownership and include allocation rounding. They cannot establish driver residency or expected FPS. Real scenes may end with a different mix of table sizes and owners.

## Reproduce

Choose two clean worktrees on `5564fcd` with separate target directories. Set `$review` to the absolute path of this repository or the fork's `scripts/rdna-review` folder. Apply 25 only to the second tree.

```powershell
git apply --whitespace=error "$review\livetables\0025-live-slab-tail.patch"
if ($LASTEXITCODE) { throw 'Patch 25 failed' }
cargo test --locked -p larp-gpu --lib -- rt::full_live_table_slab_follows_the_last_list_reference --ignored --exact --nocapture
if ($LASTEXITCODE) { throw 'Table slab check failed' }
```

In each worktree run the following. To select a device, also apply [the test-only adapter selector](../tools/d3d12-test-adapter.patch) and set `RDNA_TEST_ADAPTER` to the exact DXGI description.

```powershell
git apply --whitespace=error "$review\livetables\control\readback.patch"
if ($LASTEXITCODE) { throw 'Readback probe failed to apply' }
$oldForce = $env:RDNA_FORCE_UPLOAD
$oldRelease = $env:LARP_OPT_RELEASE_HELD
try {
    foreach ($release in '0','1') {
        $env:LARP_OPT_RELEASE_HELD = $release
        foreach ($force in $false,$true) {
            if ($force) { $env:RDNA_FORCE_UPLOAD = '1' } else { $env:RDNA_FORCE_UPLOAD = $null }
            cargo test --locked -p larp-gpu --lib -- rt::compare_live_slab_uploads --ignored --exact --nocapture
            if ($LASTEXITCODE) { throw 'Readback comparison failed' }
        }
    }
} finally {
    $env:RDNA_FORCE_UPLOAD = $oldForce
    $env:LARP_OPT_RELEASE_HELD = $oldRelease
}
```

Patch 25 alone produced tree `2bafc3d41cb26bbf0428005864c03c45a7dc6f91` and passed 1,864 enabled workspace tests, with 39 opt-in cases excluded and 14 GPU checks run separately. With 24 and 25 on `FourReviews`, the tree is `593771be0410957a4cb834c4647197da477d3856`. It passed 1,898 enabled workspace tests, with 56 opt-in cases excluded and 31 GPU checks run separately.
