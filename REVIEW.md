# Engineering review

Base revision `5564fcdbd3b48e52b9ccdd1167502db2a4d4c854` · 30 December 2026

All line references below describe the unmodified checkout. Paths are relative to `crates/`.

## 1. A second native DualSense can vibrate but contribute no input

`larp-hle/src/modules/gameinput/playstation.rs:1313–1345` collects the latest reports in connection order. In `larp-hle/src/modules/gameinput.rs:858–898`, the poller keeps every connection ID for rumble, then takes only the first state for input and activity detection. An idle controller still reporting at the head of the list can therefore mask an active one.

There is a second problem in the same path. The poller treats Sony axes as keyboard overrides. A tiny nonzero X reading can replace a full X movement on a different pad, and combining X and Y from two sticks can create a direction neither player requested.

[Patch 01](patches/0001-dualsense-input.patch) feeds the full native list into the existing single-player merge. Buttons combine, each trigger takes its highest value and each stick comes from the pad with the largest squared displacement. Existing ordering breaks exact ties. The poller reuses its native state and ID buffers. The SDL and disabled-mode guards, actual keyboard overrides, trigger effects and rumble routing are unchanged.

Three tests cover ordering and removal, short and full Bluetooth reports alongside idle USB input, and arbitration between a host pad and a native device. These tests exercise decoded input and merging. Radio behavior, physical HID discovery and hardware output still require devices. A single-pad failure with no competing device deserves a separate trace.

## 2. XeSS was missing from the copy budget

`larp-gpu/src/dlssfg.rs:782–795` collects depth and motion vectors when the XeSS swap chain presents. The presentation path exits early for XeSS at line 1871. The ordinary generated-frame counter can therefore stay at zero. The test in `larp-gpu/src/cardmem.rs:573–622` used that counter, ray reconstruction and neural rendering to decide whether to hold back room for temporary resources.

[Patch 02](patches/0002-xess-headroom.patch) also reads `xefg::presents()`, an atomic flag set after successful swap-chain setup in `larp-gpu/src/xefg.rs:186–188,587`. A request that failed to initialize does not trigger the allowance. A temporary interpolation pause retains it because the input path remains active.

| Effective budget | Usage at sample | Optional copy room before | With XeSS patch |
|---|---|---|---|
| 7 GiB | 4 GiB | ~1,638 MiB | ~1,126 MiB |
| 10 GiB | 4 GiB | ~4,096 MiB | ~4,096 MiB |

These are calculated examples with no additional copies admitted since the sample and no other feature already claiming the allowance. The controller uses 80% of the effective budget, rounded down in bytes, then subtracts 512 MiB once below the threshold when applicable. It saturates at zero. The lower limit can shift copies into system memory and increase bus traffic. Check frame times and shared memory as well as dedicated usage.

## 3. Rejected copies could consume the current budget sample

`larp-gpu/src/cardmem.rs:166–191,573–582` charges successful placement requests immediately. The charge lasts until the next sample, normally the next frame or a refresh after 50 ms during loading. In `larp-gpu/src/shadow.rs:323–346,433–450`, a later quota check could reject the copy. A mapped window could also reach an unsupported GPU upload heap in `larp-gpu/src/host.rs:17245–17247`. Neither case created the GPU buffer that the budget had counted.

[Patch 03](patches/0003-copy-quotas.patch) checks mapped-heap support first. An atomic, overflow-checked reservation then enforces the relevant pool limit. If the shared budget refuses the request, only this caller's reservation is returned. Two tests cover both caps and a second successful request between the first reservation and its rollback.

The change addresses temporary overcounting. A later driver allocation failure can still leave a conservative charge until the sample refreshes. Reversing such a charge safely across a sample boundary would require tracking which sample admitted it.

## 4. Separate the alias pool from other VRAM use

The [historical FSR report](https://git.gtahub.st/github/VGLALALA--vodka-rdna/issues/417) describes rising memory after live mode changes. In `larp-gpu/src/overlay/perf.rs:155–190`, the full F9 view grouped alias heaps into **Other** even when they were among the largest pools. [Patch 04](patches/0004-alias-pool-overlay.patch) exposes **Alias pool** in English and Simplified Chinese. Existing row limits and size thresholds still apply. The test grows a synthetic pool from 1 to 4 GiB and back while checking the residual and total.

`larp-gpu/src/poolheap.rs:227–242,265–290` gives placed resources a reference to their heap and prunes superseded layouts during placement. One remaining reference can keep a heap alive. A growing total alone cannot identify its owner. No patch forces a release or changes GPU synchronization. If the count keeps growing on repeated identical cycles, trace layout generations, remaining resource owners and completed fences before changing lifetime rules.

## 5. A lost stop command can leave a motor running

The native reader in `larp-hle/src/modules/gameinput/playstation.rs:1797–1824` recorded the requested speeds even on a failed write. A subsequent idle report needed no further output, so a failed stop could persist until the next effect. [Patch 05](patches/0005-motor-stop.patch) arms one retry only for a nonzero-to-zero transition in either transmitted high byte. It uses the newest speeds on the next reader cycle and shares a retry with a pending trigger release. A second failure at the same speeds cannot spin. A disconnected device still cannot receive a report.

## 6. Avoid overlapping idle and replacement texture pairs

`larp-gpu/src/dlssfg.rs:650–673,741–776` chooses an idle slot with a mismatched shape, then allocates both replacement textures while the old pair is still held by the pool. On failure it keeps the obsolete pair through the next attempt.

[Patch 06](patches/0006-frame-input-resize.patch) drops the selected sole-owner entry first. If either allocation fails, the vacancy is available for retry. The pool still reuses matching objects, leaves busy entries alone and limits capacity to 12. Other COM references and driver behavior determine when physical memory becomes available. This path applies when frame inputs are being captured. It cannot explain every FSR-only report.

## 7. A delayed request can prune a newer layout

In `larp-gpu/src/poolheap.rs:265–285`, a request can read placement A, wait for the state lock while another request builds placement B at the same address, then discard B while handling its own miss. [Patch 07](patches/0007-stale-layout.patch) rechecks the observed generation, exact range and owner under a short reservation read lock before pruning. Stale misses take the existing fallback. The guard drops before heap creation. Cache hits retain their original path.

The tests simulate address reuse, a missing range and a split reservation. They establish the guard's decision for those states. The frequency and cost of the race in a live workload are unknown.

## 8. Count shared heaps outside the layout cache

[Patch 08](patches/0008-alias-lifetime.patch) records each layout's allocated heap size at creation. During a card memory summary it tries the layout lock without waiting, adds the cached sizes and compares them with the live heap counter. The counter falls when D3D12 releases the accounting tag. A busy lock or a counter smaller than the cached sum omits the sample. Missing tags can still undercount memory.

The hardware test created one 2 MiB default heap with two 1 MiB placed buffers on an AMD Radeon RX 9070 XT. After dropping the direct heap reference, both buffers kept the heap counted. Releasing the first left the same 2 MiB counted. Releasing the second returned the counter to its baseline. This checks the actual accounting and ownership mechanism without submitting draws. It does not identify a live game's remaining owners.

## Automated verification

Windows x64, MSVC target, Rust 1.98.1, locked dependencies. Tests used the debug test profile with debug symbols disabled. The baseline ran the overlay suite separately.

| Library | Base passed | Patches 01–04 | Patches 01–08 | Ignored by default with 01–08 |
|---|---:|---:|---:|---:|
| larp-hle | 283 | 286 | 288 | 2 |
| larp-gpu | 896 | 900 | 905 | 25 |
| larp-overlay | 49 | 49 | 49 | 0 |
| **Total** | **1,228** | **1,235** | **1,242** | **27** |

- Each patch passed an independent `git apply --check --whitespace=error` on the base. Applying both batches with `git am` reproduced the tested tree `0a16d4dfc89db2feb8953f7288fe64781acce52d`.
- One existing test, `heapfeed::tests::writers_done_wakes_immediately_without_1ms_sleep`, took 11.46 ms against a 10 ms limit on the first run with all eight patches. It passed 25 isolated repetitions and the full rerun. The test and threshold are unchanged.
- Seven of the 27 opt-in tests passed in separate processes. Six used D3D12 and one checked an empty release queue. The rest were left out.
- Clippy passed its correctness gate. Warning titles and counts matched the baseline. The command below uses the project's FFI lint exception.
- Six Python tests cover changing budgets, missing fields, terminal formatting, alias snapshots and numeric-only output. Inputs were synthetic.

```powershell
cargo clippy --locked -p larp-gpu -p larp-hle -p larp-overlay --lib --tests -- -D clippy::correctness -A clippy::not_unsafe_ptr_arg_deref
```

See the [hardware test plan](TESTING.md) for what remains to be measured.
