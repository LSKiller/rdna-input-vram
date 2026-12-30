# Hardware checks for maintainers

These are proposed checks. The [automated results](REVIEW.md#automated-verification) cover input reports and budget logic. They do not measure driver behavior or performance.

## Isolated GPU checks

The [local runner](tools/gpu_checks.py) builds the GPU unit test executable once and matches its ignored checks against an explicit list. It runs each selected check in a new process. It leaves out benchmarks, vendor runtime calls and the optional D3D12 debug-layer check by default. Some checks use a real graphics queue. Close any running game before comparing memory figures.

From a [prepared source checkout](README.md#reproduce-a-review) with Windows build prerequisites and Python 3, run the following for PRs #64, #65 and #66 together (`Reviews`).

```powershell
python ..\rdna-input-vram\tools\gpu_checks.py --expect 18
```

For [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67) alone (`VramEleven`), use `--expect 24`. For `VramReviews` or `FourReviews`, use `--expect 29`. For the [additional candidates](README.md#additional-vram-candidates) use `--expect 16` with `VramNext` or `--expect 32` with `WithNext`. With the cumulative `Detiling` set use `--expect 27`. With `OwnedSlabs` use `--expect 28`. With `RayTracing` use `--expect 29`. For any individual PR or a different checkout, use `--list` to see which tests are present. The list operation builds the executable and enumerates its checks without starting a GPU test. Each requested count includes the debug check if enabled. A missing test or mismatched count makes the command fail before that suite runs.

The two legacy ordering checks use `LARP_DEFER_LISTS=0` and `LARP_TILES_AFTER_COPIES=0` respectively. The small-copy check uses `LARP_PACK_COPIES=1` and the owned-slab lifetime check uses `LARP_COPY_SLAB=1`. Each setting applies only to its own test. The runner clears these overrides for the other child processes and leaves the parent environment intact.

Use `--debug-layer` to add `detile_gpu::tests::gpu_matches_cpu_detile_byte_for_byte` when the D3D12 debug layer is available. The [functional comparison for patch 21](detiling/README.md#correctness) compares CPU and GPU data without debugging messages. It cannot detect all API usage errors the debug layer might report.

The runner does not launch a title, install anything, collect controller identifiers or upload logs. Cargo uses the project's locked dependencies. The regular tests remain separate and run with `cargo test --locked --no-fail-fast --workspace`.

### Small adapters and systems with two GPUs

The optional large tile heap check from patch 14 requires at least 10 GiB of dedicated VRAM, over 1 GiB of local budget headroom and the normal large tile path. On a smaller card use `--skip-large-heap`. This omits only that check and reports its name. For example, `--skip-large-heap --expect 27` selects 27 checks on the cumulative `OwnedSlabs` checkout. Use `--skip-large-heap --expect 28` for `RayTracing`, `VramReviews` or `FourReviews`. For `VramEleven` use `--skip-large-heap --expect 23`. For `WithNext` the reduced count is 31. The original `Reviews` set still has 18 checks. Other checks still require D3D12 support, enhanced barriers and sufficient local headroom.

To test a named GPU, use the [optional adapter diagnostic](tools/d3d12-test-adapter.patch) in a clean test worktree. Its code compiles only for tests. The runner requests a hardware adapter by exact DXGI description and checks the device returned by D3D12 after creation. If two adapters share a name this selects the first match. No Windows graphics preference is changed.

The adapter subset includes only checks that use the layer's host device and can report which adapter ran them. The separate debug-layer check creates its own device. The example uses an integrated Radeon. Substitute the exact name on the test PC and use `--expect 6` for `Reviews` or `--expect 15` for `OwnedSlabs`. Use `--expect 16` for `RayTracing` or `FourReviews`, `--expect 11` for `VramEleven`, `--expect 4` for `VramNext` or `--expect 19` for `WithNext`.

```powershell
$tools = (Resolve-Path ..\rdna-input-vram\tools).Path
$patch = "$tools\d3d12-test-adapter.patch"
git apply --whitespace=error $patch
if ($LASTEXITCODE) { throw 'Adapter diagnostic did not apply' }
try {
    python "$tools\gpu_checks.py" --adapter 'AMD Radeon(TM) Graphics' --expect 6
    if ($LASTEXITCODE) { throw 'Device validation failed' }
} finally {
    git apply -R $patch
    if ($LASTEXITCODE) { throw 'Check the adapter diagnostic diff in host.rs' }
}
```

With the same test-only selection code, six cases from `Reviews` and 16 from `RayTracing` passed on **each** of an RX 9070 XT and an integrated AMD Radeon. These are repeat runs of existing checks. On the integrated device D3D12 reported unified memory. Pool readings track resource lifetime there and do not imply an equal reduction in dedicated VRAM.

### Optional idle heap check

The [patch 27 guide](ownedtail/README.md) covers the nearly full copy heap and the effect on the next allocation. It includes a test with a gated command queue and a separate comparison using GPU-owned windows. Use `--expect 14` with that patch alone or `--expect 33` on top of `WithNext`. No named checkout includes it by default.

## Existing shader cache test directory

On Windows the process ID can be reused while a previous writer test's pack directory is still present. If `pipeline::blobs::tests::flush_waits_for_writes_on_every_shard` fails with OS error 183 (`AlreadyExists`), use a fresh temporary directory for the tests or apply the [optional test fix](tools/blob-test-directories.patch) in a disposable checkout.

```powershell
$review = (Resolve-Path ..\rdna-input-vram).Path
git apply --whitespace=error "$review\tools\blob-test-directories.patch"
if ($LASTEXITCODE) { throw 'Directory test patch failed' }
cargo test --locked -p larp-gpu --lib -- pipeline::blobs::tests:: --test-threads=4
if ($LASTEXITCODE) { throw 'Blob tests failed' }
```

The patch claims a new directory atomically and retries only a name collision. It leaves existing files alone. On `5564fcd` all 11 tests in this group passed, and 100 forced collisions preserved the existing marker. This test-only change is separate from the runtime patches and test counts.

## Intermittent DXIL counter test

If `pipeline::shed_tests::store_dxil_moves_host_dxil_into_sheddable_slot` fails on `after[2]` or `after[3]`, rerun the four shader tests in isolation.

```powershell
cargo test --locked -p larp-gpu --lib -- pipeline::shed_tests:: --test-threads=1
```

Three fixtures can update the same process-wide counters between the store test's two reads. In 160 runs of the four tests with four threads, the check failed 11 times on unmodified upstream `5564fcd` and 17 times on the test branch. Both passed 40 of 40 runs using one thread. The two revisions have identical `pipeline.rs` files.

The [optional test patch](tools/dxil-test-counters.patch) uses one lock for those three fixtures and preserves both assertions. It only changes a `#[cfg(test)]` module. All 924 enabled GPU library tests and 500 four-thread repetitions of the group passed with it on the combined source. The patch is separate from the runtime changes and the reported workspace test counts. Investigate any remaining failures.

In a clean source checkout, use the following to try the patch and remove it again.

```powershell
$counterPatch = (Resolve-Path ..\rdna-input-vram\tools\dxil-test-counters.patch).Path
git apply --whitespace=error $counterPatch
if ($LASTEXITCODE) { throw 'Test patch failed to apply' }
try {
    cargo test --locked -p larp-gpu --lib -- pipeline::shed_tests:: --test-threads=4
    if ($LASTEXITCODE) { throw 'Shader test failed' }
} finally {
    git apply -R $counterPatch
    if ($LASTEXITCODE) { throw 'Could not remove the test patch' }
}
```

## DualSense

Use the same settings on the base and patch 01. Start with native PlayStation HID enabled, no virtual controller remapper and no forced SDL routing. Use two different physical controllers. The reader can identify the same unit across transports.

| Setup | Action | Expected with patch 01 |
|---|---|---|
| USB pad A remains connected and idle | Connect Bluetooth pad B. Press Cross, hold R2 and move the right stick on B. | The player responds to B and automatic prompts recognize PlayStation activity. |
| Reverse the connection order | Repeat with A as the second pad, disconnect it while pressing a button, then reconnect. | Once the reader removes A its input stops. Both pads still work when reporting. |
| XInput and native DualSense together | Hold a strong left-stick movement on XInput and lightly nudge the Sony stick on the other axis. Use each pad's other controls. | The stronger stick supplies both coordinates. Buttons combine. Each trigger takes its higher value. |
| One pad only, then an SDL-owned PlayStation device | Repeat basic input, prompt switching and rumble checks in each configuration. | Existing single-pad behavior remains intact. When SDL claims a PlayStation device, the native path still stands down. |

Record device models, transport, connection order, input backend and the first action that fails. Report any mismatch between buttons, prompts, vibration and triggers separately. There is still one logical player.

For patch 05, use a test transport that can fail one output write. Start both motors, stop either one and fail that report. Check for one retry on the next read cycle. Repeat while changing the other motor speed and releasing a trigger. The newest speed should win and a repeated failure at unchanged speeds should stay bounded.

## VRAM

Keep the GPU, driver, resolution, quality preset, warmed caches and camera route fixed. Record the effective budget, shared memory, frame-time spikes and display mode. Alternate base and patched runs and repeat each configuration at least three times. Use the same length and patch 04 on both sides when comparing F9 readings.

1. **XeSS frame generation.** Use a device with an effective budget below 10 GiB. Reproduce the [long-session report](https://git.gtahub.st/github/VGLALALA--vodka-rdna/issues/504) with XeSS FG 2× for 30 minutes. Confirm that the XeSS swap chain actually presents. Test patch 02 separately. Repeat with generation disabled and check a budget of at least 10 GiB as controls. Watch for higher shared-memory use or worse frame times.
2. **Quota pressure.** Compare patch 03 on a loading or streaming route. Include a machine without GPU upload heap support if available. Track the Copies pool, texture growth and stutter. A change to a short-lived budget sample can be invisible in coarse memory summaries. For a debug trace count admission calls, successful copies and quota refusals within one sample.
3. **Live FSR switching.** Keep frame generation off. Stay in one scene and switch Quality → Balanced → Quality in F10. Wait for at least two memory summaries per step. Repeat three cycles, then compare with a fresh session starting in Quality. Compare equivalent endpoints. An initial increase that plateaus is different from growth after every cycle.
4. **Object distance.** For [report 38](https://git.gtahub.st/VGLALALA/vodka-rdna/issues/38), reset Object distance to its default before comparing Draw distance 20% and 150%. Then hold Draw distance fixed and compare object settings 1 and 4. An explicit `lod_scale` overrides that component of the composite control in `crates/larp-hle/src/settings.rs:1104–1119,1864–1877`.

The full F9 display can show **Alias pool** among its six rows when large enough. This counts allocated heap bytes. Physical residency can differ. The existing threshold of about 0.1 GiB and grouping into Other still apply.

For patch 06 compare the same change in render dimensions with frame generation active. For patch 07 repeat a scene reset where reservations can reuse addresses. Include patch 08 on both sides. Compare layout counts and outside bytes at matching points after settling.

### Isolated heap test

Run this test alone in a fresh process with a D3D12 hardware adapter. It allocates one small heap and two placed resources. It needs no game data.

```powershell
cargo test --locked -p larp-gpu --lib poolheap::alias_policy_tests::alias_heap_stays_counted_until_the_last_placed_resource_drops -- --ignored --exact --nocapture
```

## Compare two test-route batches

[The route comparison](tools/routes.py) reads two result directories produced by the project's `scripts/test-route.ps1`. It never launches a title. Use the same save, settings, driver, route and logging settings in both builds. Set `$env:LARP_MEM_LOG = '1'` for both runs to collect the frequent memory records. For each pass, leave the original batch directory intact so `summary.csv`, `route.txt` and `log.txt` stay together.

Point the tool at two different batch directories, each containing its own `summary.csv`. The paths below are examples.

```powershell
python ..\rdna-input-vram\tools\routes.py .\results\before .\results\after |
    Set-Content -Encoding ascii .\comparison.csv
if ($LASTEXITCODE -eq 1) { Write-Warning 'Some pairs need attention. Check the status column.' }
if ($LASTEXITCODE -eq 2) { throw 'Input or CSV error. Discard any partial output.' }
```

Runs match by scene name and run number. Each pair must have a successful `done` result, identical route bytes, and the same sequence of segment names. A crash log, timeout, invalid timing, missing run or changed route produces a status row without deltas. The tool cannot verify save data, game settings or drivers. A status of `missing_memory` preserves valid timing comparisons and leaves unavailable memory values blank.

| Output | Meaning |
|---|---|
| `scene`, `run` | Numeric scene ID in first-seen order and the run number. Scene and segment names stay local. |
| Blank `segment` | Whole-run memory summary. Peaks refer to observations and can miss brief changes. Check sample counts and minimum headroom too. |
| Numbered `segment` | Timing rows from the project's summary in route order, including repeated markers. These cover frame count, average FPS, both low-FPS metrics and the longest frame in milliseconds. |
| `delta` | After minus before. Lower memory use and shorter longest frames have negative deltas. Higher FPS has a positive delta. A missing measurement has no delta. |

Compare upstream to `VramEleven` to isolate #67, or `Reviews` to `FourReviews` for its effect alongside #64–66. Avoid attributing a whole-run memory peak to a particular segment. Inspect multiple paired runs, especially when an optimization saves memory by dropping a reusable allocation.

The comparison outputs fixed labels and numeric values. It omits file paths, raw log text, settings and route commands. The tests use synthetic timing rows and representative memory records. There are no gameplay benchmark results in this repository.

## Compare logs without sharing raw data

Use one UTF-8 or BOM-marked UTF-16 session log per run with `card memory summary` records. The GPU code attempts a summary every 900 frames when the necessary samples are available. Intervals vary with frame rate. For a more frequent breakdown, set `$env:LARP_MEM_LOG = '1'` in the PowerShell session that launches the game. With this setting the host emits a separate line about every ten seconds and when it first detects that local usage has crossed the DXGI budget. Leave the logging option and all game settings the same in both runs.

Run these commands from this review repository with Python 3.10 or later. No third-party packages are needed.

```powershell
python tools/vram.py before.log after.log
python tools/vram.py --series before.log after.log > samples.csv
python tools/vram.py --host before.log after.log
python tools/vram.py --host --series before.log after.log > host-samples.csv
python -m unittest discover -s tools -v
```

Run numbers follow the input order. Columns ending in `_mb` and the named pools are in MiB, matching the source's byte shift. Headroom is the effective budget minus usage from the same observation. A negative value means usage exceeded that budget. An empty field means the counter was absent. The peak is the highest sampled value. In the default mode the script skips records without both card usage and budget. It reports an error for a log with no usable records. Both modes process one line at a time and emit only fixed headers, run numbers and numeric values. Run them separately because their sampling times differ.

Patch 08 adds three optional fields to each summary. `alias_layouts_made` counts completed layouts since startup, `alias_cached_mb` covers the layouts still cached and `alias_outside_mb` covers tagged heap bytes outside that cache. If outside bytes spike then fall, check how long retirement takes. If they keep increasing after repeated identical cycles, investigate which placed resources or queued work still hold those heaps. A rise in cached bytes with a stable outside value points to a different question about layout size or count.

The script preserves missing samples as blanks. `layout_samples` counts valid outside measurements. The `placed_evicted_held` column is another queue's object count and must not be added to byte values. The pool list and layout sample are taken separately. Rounding and a concurrent release can produce small discrepancies.

### Reading host samples

`--host` reads the host device report. Add `--series` for the individual observations. The script keeps a row when the layer has counters but Windows explicitly reports no figures. Check `dxgi_samples` and `target_samples` before comparing peaks or counts. A blank pool may mean it had no allocations when the log was written. An explicit 0 can also be a nonzero allocation below 1 MiB.

| Fields | Interpretation |
|---|---|
| `dxgi_local_mb`, `dxgi_budget_mb`, `dxgi_headroom_mb` | Local use and budget from the same DXGI observation. Negative headroom indicates an overrun. |
| `shared_mb`, `shared_budget_mb` | Windows accounting for memory shared with the GPU. Use these alongside local usage to check for a shift to system memory. |
| `layer_card_mb`, `layer_pc_mb` | The layer's own accounting on each side. These totals overlap the corresponding system figures. |
| `unpooled_mb` | Signed residual from the log. It can reflect driver allocations or a timing difference between counters. |
| `effective_budget_mb`, `launch_limited` | The budget used by the layer. The flag is 1 when the launch limit reduced it. |
| `target_mb`, `target_headroom_mb`, `over_target` | The policy's own target and signed distance. Its sample can be older than DXGI's. The flag preserves overruns smaller than 1 MiB. |
| `FrameGen`, `Sharpen`, `RayTracing`, `Streamed`, `Copies` | Local pools. A `pc_` prefix identifies the corresponding PC allocation, for example `pc_Copies`. |

For a resize test, start with a steady interval at 1080p, switch to 720p, then return to 1080p. Hold each setting for at least 30 seconds. Repeat the same sequence on the other build. Compare the last few samples of each interval. Watch for repeated allocation spikes or frame-time regressions on the return to 1080p. The logs can miss short spikes and pool totals can differ from the sum of individually rounded values.

For feedback, include the base revision, patch numbers, configuration, actions, expected and actual behavior, the CSV rows and any frame-time regressions. Keep full logs local and review any additional excerpts for private information.
