# Release a full 16 MiB heap with its last owner

[Patch 22](0022-full-owned-heap.patch) changes one file, `crates/larp-gpu/src/ownedslab.rs`. It applies directly to the [upstream base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854) or after the earlier experiments. The change is in [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67).

The allocator packs copies into 16 MiB D3D12 heaps in one direction, with 64 KiB alignment. When a reservation consumed the last byte, the pool kept the full heap until another eligible request arrived. No later request could use that heap.

On an exact fit the last placement now takes the pool's references. Other buffers keep their existing references. The pool releases no D3D12 object under its lock, reuses no occupied range, and keeps partially filled heaps available. Allocation limits and fallback behavior are unchanged. This affects the 16 MiB owned-copy allocator, separate from [patch 18's 256 KiB heaps](../buffers/README.md).

## Measured lifetime

In the [baseline control](control/retained-before.patch), sixteen 1 MiB buffers fill one heap. A command list keeps the first buffer after all the original references are gone. The heap remains live in both builds while the list owns that buffer. When the list releases it, the old pool retains 16 MiB and the patched pool retains zero.

The [same eight-case diagnostic](control/compare-endings.patch) also ran before and after the patch on an RX 9070 XT. The test holds the graphics queue, releases the original owners and lets the GPU copy a deterministic 4 KiB pattern through the first placed buffer. The readback matched in all 16 runs. Each build created 401 buffers across these cases.

[Recorded counters](endings.csv) are bytes of tagged copy heaps. The table uses MiB. The blocked column measures live memory while the command list is the remaining user of the first buffer. Idle means that the list has completed and released its references.

| Sequence in one fresh pool | Peak in both | Blocked before → after | Idle before → after |
|---|---:|---:|---:|
| 15 × 1 MiB | 16 | 16 → 16 | 16 → 16 |
| 16 × 1 MiB | 16 | 16 → 16 | 16 → 0 |
| 256 × 64 KiB | 16 | 16 → 16 | 16 → 0 |
| 16 requests one byte below 1 MiB, rounded up | 16 | 16 → 16 | 16 → 0 |
| 17 × 1 MiB | 32 | 32 → 32 | 16 → 16 |
| 32 × 1 MiB | 32 | 32 → 16 | 16 → 0 |
| 16 pairs of 64 KiB and 960 KiB | 16 | 16 → 16 | 16 → 0 |
| 960 KiB followed by 16 × 1 MiB | 32 | 32 → 32 | 16 → 16 |

Five cases ended on a full heap and released 16 MiB sooner. The three partial endings, the peak bytes and the number of heaps created stayed unchanged. **This is a lifetime improvement.** The benefit lasts until the next eligible request would have displaced the full heap anyway. The test deliberately includes exact fits. It does not estimate how often a game ends a burst there.

## Verification

The standalone tree is `b39b7bc357c095b2fa4d27f4c4537660b24f51e4`. Its 897 GPU and 49 overlay tests passed plus one isolated D3D12 lifetime test. The regression cases cover the final aligned request with growth disabled, a failed last placement, bounds under churn, and a tail still too small for the next request.

The [combined checkout](../README.md#reproduce-a-review) with #64, #65, #66 and experiments 13–22 produced tree `b94f06a4c34677219db39ba214dab85bb3b76c17`. All 1,895 enabled tests passed with `cargo test --locked --no-fail-fast --workspace`. The 53 opt-in tests are outside that count. Another 28 selected GPU checks passed in separate processes. A clean replay of the four checks below reproduced every before and after reading. The combined release build started with `--help` and `run --help` (local build ID `test-b94f06a4c3467721`). A [test-only adapter diagnostic](../TESTING.md#small-adapters-and-systems-with-two-gpus) also passed the 15 selected host checks on each of a dedicated and integrated Radeon.

## Reproduce

Use the project's Windows build prerequisites, local VRAM headroom, a D3D12 device with enhanced barriers, and PowerShell. Start from an upstream checkout next to this repository. The diagnostic uses an isolated pool for each case. The controls and implementation test use the normal placement path. The commands restore the packing setting and leave only patch 22 in the new worktree.

```powershell
$base = '5564fcdbd3b48e52b9ccdd1167502db2a4d4c854'
$root = (Resolve-Path ..\rdna-input-vram\slabs).Path
$control = "$root\control\retained-before.patch"
$probe = "$root\control\compare-endings.patch"
git worktree add --detach ..\rdna-owned $base
if ($LASTEXITCODE) { throw 'New checkout failed' }

function Test-OwnedCase([string]$Case) {
    $name = "ownedslab::tests::$Case"
    $output = cargo test --locked -p larp-gpu --lib $name --target-dir target -- --ignored --exact --test-threads=1 --nocapture
    $code = $LASTEXITCODE
    $output
    if ($code -ne 0 -or -not ($output -match '^test result: ok\. 1 passed')) {
        throw "Failed or missing test $name"
    }
}

$previous = $env:LARP_COPY_SLAB
Push-Location ..\rdna-owned
try {
    $env:LARP_COPY_SLAB = '1'
    git apply --whitespace=error $control $probe
    if ($LASTEXITCODE) { throw 'Baseline checks failed to apply' }
    Test-OwnedCase 'control_full_owned_slab_awaits_the_next_request'
    Test-OwnedCase 'measure_owned_slab_endings'
    git apply -R $probe $control
    if ($LASTEXITCODE -or (git status --porcelain --untracked-files=no)) { throw 'Unexpected changes' }
    git am --whitespace=error "$root\0022-full-owned-heap.patch"
    if ($LASTEXITCODE -or (git rev-parse 'HEAD^{tree}') -ne 'b39b7bc357c095b2fa4d27f4c4537660b24f51e4') { throw 'Unexpected source tree' }
    git apply --whitespace=error $probe
    if ($LASTEXITCODE) { throw 'Comparison did not apply' }
    Test-OwnedCase 'full_owned_slab_follows_the_last_buffer_held_by_a_list'
    Test-OwnedCase 'measure_owned_slab_endings'
    git apply -R $probe
    if ($LASTEXITCODE -or (git status --porcelain --untracked-files=no)) { throw 'Unexpected changes' }
} finally {
    $env:LARP_COPY_SLAB = $previous
    Pop-Location
}
```
