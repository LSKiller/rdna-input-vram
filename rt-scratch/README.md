# Reuse ray-tracing build scratch within one recording

[Runtime commit on GTA Hub](https://git.gtahub.st/LSKiller/vodka-rdna/commit/6405960eca49c299891c16935257438ef955568f) · [Standalone patch 31](0031-rt-scratch.patch) · [Full comparison runner](../tools/measure_vram.py)

This change targets consecutive acceleration-structure builds on the same D3D12 command list. It affects builds for which the layer must supply its own scratch space. A request still uses scratch supplied by the title whenever available.

## Lifetime and ordering

The existing final UAV barrier at the end of a build chunk already orders its scratch writes. The global path covers every resource. The scoped path includes the layer's scratch explicitly. Only after recording that barrier does the list make the buffer available to another chunk.

- The next chunk takes the available buffer if it is large enough. A smaller request preserves the actual capacity.
- A larger request allocates as before. If that fails, the previous buffer remains available for a smaller request. Every successful allocation stays alive through completion, including those replaced during growth.
- Each recording has its own slot. Reset and release clear it with the other recording holds. Dropping the list releases its references.
- The placement cursor, 32 MiB coalescing limit, build order and barriers within each chunk are unchanged. No extra GPU wait is issued. A larger cached allocation never changes the logical wrap point.

## What was measured

A and B started at [the same upstream commit](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). Only B applied patch 31. The probe creates bottom-level acceleration structures (BLAS) with generated triangles, feeds them through the production prepared-record path and builds a top-level structure for inline ray queries. The hardware test uses no title assets or builder hooks.

Each ray targets a known triangle or a known gap. For every hit, the test checks the instance ID, primitive index and exact distance. It clears the output before recording again. Failure to allocate or reuse the expected buffer, sharing scratch across lists, device removal, a wrong ray result or a scratch allocation surviving reset or release fails the run.

For each side, memory is sampled after allocating the input and result buffers, then after recording but before executing the lists. The **live scratch** column is the increase in the card-memory account for ray tracing, including placement rounding. **DXGI change** is the reduction in the process's local memory increase during that same interval, measured on the first recording. It is sensitive to available space in existing heaps. All values below are MiB.

| Adapter and case | Allocations A → B | Live scratch A → B | DXGI change |
|---|---:|---:|---:|
| RX 9070 XT · one build | 1 → 1 | 2.1875 → 2.1875 | 0 |
| RX 9070 XT · 16 matching builds | 16 → 1 | 69 → 4.3125 | 128 |
| RX 9070 XT · 32 matching builds | 32 → 1 | 138 → 4.3125 | 256 |
| RX 9070 XT · four lists, eight builds each | 32 → 4 | 70 → 8.75 | 128 |
| RX 9070 XT · seven strictly growing sizes | 7 → 7 | 15.9375 → 15.9375 | 0 |
| RX 9070 XT · two chunks that wrap internally | 2 → 1 | 64 → 32 | 0 |
| Integrated Radeon · 16 matching builds | 16 → 1 | 91 → 5.6875 | 64 |
| Integrated Radeon · 32 matching builds | 32 → 1 | 182 → 5.6875 | 192 |
| Integrated Radeon · four lists, eight builds each | 32 → 4 | 92 → 11.5 | 64 |

A heap reservation is larger than a single scratch allocation. In the 32-build RX case, A needed two extra 128 MiB heaps. B fit in the already allocated heaps. In the wrap case both versions needed a new heap, even though the live scratch bytes fell. The two savings columns describe the same workload and must not be added together. The integrated adapter uses unified memory.

The repeated-size cases use 32,768 triangles per build. The four-list case uses 16,384 per build. The single-build, strictly increasing and exclusively title-supplied cases are controls. The mixed and coalesced cases exercise changes in capacity, both barrier modes, direct and compute lists, and title-supplied buffers interleaved with layer allocations. The test ends with a forced spare-heap trim to distinguish released scratch from retained heap capacity.

### Captures

| Profile | Files | Process pairs | Rays checked per version |
|---|---|---:|---:|
| Test | [Both adapters](dxr-test.csv) | 56 | 47,254,856 |
| Release | [RX 9070 XT](dxr-rx.csv) · [Integrated Radeon](dxr-uma.csv) | 224 | 189,019,424 |

Release runs used eight pairs per case per adapter. The test profile used two. Every pair alternates A/B or B/A by repeat. Each side makes two recordings in one process, first ending with reset, then release. The release comparison checks 189,012,096 triangle hits and 7,328 misses per version. Each recording verifies every triangle in that scene.

Across the 224 first recordings in the release pairs, live scratch was lower in 176 and equal in 48. The local DXGI increase was lower in 112 and equal in 112.

The capture isolates a specific lifetime issue. It does not show how often a game's rehydrated builds share a list, a reduction in a whole game's peak memory, or a change in frame rate. A useful next capture would log build counts per recording, peak DXGI usage and frame times over the same streaming transition with matching cache state and settings.

## GPU timestamps

These optional probes use the test profile. The queue writes three timestamps per list, before the first BLAS, after the last BLAS barrier and after the top-level build and ray queries. The second interval includes both the top-level build and traversal. Each listed duration is a median in milliseconds. Convert ticks with `ticks * 1000 / hz` on the queue that produced them. For several lists the probe sums the intervals, so these numbers do not measure frame latency.

| BLAS work | Separate processes A → B | Same queue A → B |
|---|---:|---:|
| RX 9070 XT · 16 matching builds | 6.81 → 6.91 | 4.75 → 4.76 |
| RX 9070 XT · 32 matching builds | 13.49 → 13.65 | 9.96 → 9.75 |
| RX 9070 XT · four lists | 7.93 → 7.43 | 8.09 → 7.53 |
| Integrated Radeon · 16 matching builds | 98.75 → 97.91 | 100.56 → 101.54 |
| Integrated Radeon · 32 matching builds | 208.51 → 196.71 | 211.44 → 203.31 |
| Integrated Radeon · four lists | 92.01 → 91.62 | 96.03 → 96.53 |

- **Independent processes** use the first recording of eight pairs per case. [RX](time-rx.csv) and [integrated](time-uma.csv) contain all 224 pairs and both recordings.
- **Same queue** uses two sets of resources on the same device in the B executable. A drops the reusable slot after each group while retaining the backing buffers. B keeps its normal slot. This reproduces the address counts of both policies and avoids switching processes between submissions. The test records both sets, alternates submission order each round and waits for a fence before verifying every ray and reusing the outputs. A second process reverses allocation order. The [672 pairs](same-queue.csv) include all 12 rounds. The table excludes the first two in each process, leaving 20 pairs per case.

### Order effects

On the RX the first submission in the 32-build case was often much slower irrespective of policy. The integrated adapter also showed sensitivity to which recording allocated first. In the 16-build case, the second interval for B reached a median of 12.02 ms when allocated after A, against 5.77 ms for A. Reversing allocation order gave 5.82 ms for B and 5.61 ms for A. One of four [follow-up runs](uma-repeat.csv) reproduced the large difference. The underlying cause is unresolved. The isolated first recordings for this interval measured 5.99 ms for each policy.

To check the effect of placement, [another 192 pairs](uma-control.csv) ran the same workload with **the same policy on both recordings**. Each row still names recording slots A and B. `control` gives their policies. Each of four runs used both allocation orders, alternating AA and BB run order. With the same two warm-up exclusions, 80 pairs per policy remained.

| Policy on the integrated Radeon | BLAS allocated first | BLAS allocated second | Second interval, first | Second interval, second |
|---|---:|---:|---:|---:|
| AA · both allocate per group | 98.29 | 110.79 | 5.80 | 6.00 |
| BB · both reuse | 98.41 | 98.25 | 5.94 | 5.97 |

Both order and workload matter here. Use the memory reductions for sizing and repeat the timing comparison on a representative title workload before drawing performance conclusions.

## Reproduce the GPU comparison

Use Windows, Python 3.10 or later, Git, the project's Rust build dependencies, the SDK shader compiler and a DXR 1.1 adapter. Set `$review` to the directory containing `tools` and `rt-scratch`. Run from a local Vodka RDNA checkout with upstream commit `5564fcd`. Choose a fresh output directory outside that checkout and substitute your exact device name. If DXC is missing from PATH, supply `--dxc` with its path.

```powershell
python -B "$review\tools\measure_vram.py" dxr --output ..\dxr-run --adapter "AMD Radeon RX 9070 XT"
```

The runner uses two new local clones and verifies both runtime trees before adding the [test-only adapter selector](../tools/d3d12-test-adapter.patch) and [instrumentation](control/rt-control.patch). It compiles [the inline query shader](control/query.hlsl), builds both test binaries in separate target folders and runs the [paired comparison](control/dxr_compare.py). The starting checkout is untouched. The output folder holds the two clones, builds and `dxr.csv`. Supply `--adapter` again for a second device. Use `--profile test --repeats 2` for the shorter run.

The instrumented builds set `LARP_ALLOC_PREWARM=0` to isolate allocator growth and `LARP_RT_POSITIONS_MB=4` for the unused positions pool. The runtime patch sets neither option.

### Optional timing controls

```powershell
python -B "$review\tools\measure_vram.py" dxr --profile test --same-queue --output ..\dxr-times --adapter "AMD Radeon RX 9070 XT"
```

This first applies [timestamp queries](control/timestamps.patch) to both probes and writes the independent process results to `dxr.csv`. It then adds the [shared-device control](control/same-queue.patch) to B alone, rebuilds B and runs [same_queue.py](control/same_queue.py) to produce `same-queue.csv`. Use `--timestamps` in place of `--same-queue` for the independent measurements alone.

The independent and shared-queue measurements were captured in separate steps. The combined command above has an offline workflow test. Its full hardware rerun was stopped before the first measurement.

To reproduce the integrated follow-up, use the test executable in `dxr-times\target-b\debug\deps` from that command. Set `$b` to its full path. Each run uses a fresh output file.

```powershell
$probe = "$review\rt-scratch\control\same_queue.py"
$device = "AMD Radeon(TM) Graphics"
python -B $probe $b ..\repeat.csv --case same --adapter $device
python -B $probe $b ..\original.csv --case same --adapter $device --control AA
python -B $probe $b ..\reuse.csv --case same --adapter $device --control BB
```

The two follow-up files combine four runs with a leading `run` number. To group by allocation order, use the first character of `allocation` for the first recording and the second for the other. `submission` gives execution order independently.

### CSV columns

- `calls` counts chunks asking for layer scratch. `unique` counts distinct GPU base addresses. Each suffix `_a` or `_b` names a version.
- `requested` sums each chunk's logical size. `allocated` counts the size of each new allocation once. `rt` is the live increase after placement rounding. `card` includes heap free space. `local` and `shared` report the DXGI process deltas. Sizes are bytes.
- `done_` fields are after the fence and reset or release, relative to the beginning of that wave. `trim_local` is the final sample relative to the first wave's beginning, repeated on both rows. A warm heap can hide a later DXGI difference.
- `record_ns` includes test setup during recording. `submit_ns` includes CPU fence polling and scheduling. These are elapsed times, with no pass thresholds.
- `group` gives the coalesced batch width, zero for synchronous calls. `supplied` marks every nth build using external scratch, zero for none. `scoped` and `compute` select the barrier and queue paths.

Run `python -B "$review\tools\test_dxr.py"` to verify the published files without running GPU workloads.

## Check the runtime alone

Use [New-RdnaReview.ps1](../tools/New-RdnaReview.ps1) with either setting below. These builds exclude the comparison controls, [experiment 27](../ownedtail/README.md) and [experiment 30](../prewarm/README.md).

| Setting | Tree | Regular tests passed | Ignored | Isolated GPU tests | Repeated per GPU |
|---|---|---:|---:|---:|---:|
| VramRtScratch | `c790bd2c6d5ac6ec0c18015046494b15f84eb57d` | 1,863 | 39 | 14 | 2 |
| WithRtScratch | `c7b8ca8fe4a3af61940170ab6e94f85bac71d34b` | 1,901 | 60 | 35 | 22 |

```powershell
& "$review\tools\New-RdnaReview.ps1" -Set VramRtScratch -Destination ..\ray-check
Push-Location ..\ray-check
try {
    cargo test --workspace --locked -- --test-threads=1
    if ($LASTEXITCODE) { throw 'Workspace tests failed' }
    python -B "$review\tools\gpu_checks.py" --expect 14
    if ($LASTEXITCODE) { throw 'GPU checks failed' }
} finally {
    Pop-Location
}
```

Use `--expect 35` on `WithRtScratch` or `--skip-large-heap --expect 34` on a smaller adapter. The last column uses the test selector with `gpu_checks.py --adapter` and the matching count. The in-tree lifetime test also checks that a request too large for the available slot leaves the previous buffer reusable.

As a compatibility check, adding experiment 30 to `WithRtScratch` produced tree `e0c6b3b0eb79fc5a94e46108af13e94398ab4554`. Its 1,903 regular tests and 35 isolated GPU checks passed. Across the four PRs and experiments 24–26 and 28–31, all 11,264 single additions across 2,048 subsets gave the same tree for each resulting subset. This checks source compatibility only.
