# Hardware checks for maintainers

These are proposed checks. The [automated results](REVIEW.md#automated-verification) cover input reports and budget logic. They do not measure driver behavior or performance.

## DualSense

Use the same settings on the base and patch 01. Start with native PlayStation HID enabled, no virtual controller remapper and no forced SDL routing. Use two different physical controllers. The reader can identify the same unit across transports.

| Setup | Action | Expected with patch 01 |
|---|---|---|
| USB pad A remains connected and idle | Connect Bluetooth pad B. Press Cross, hold R2 and move the right stick on B. | The player responds to B and automatic prompts recognize PlayStation activity. |
| Reverse the connection order | Repeat with A as the second pad, disconnect it while pressing a button, then reconnect. | Once the reader removes A its input stops. Both pads still work when reporting. |
| XInput and native DualSense together | Hold a strong left-stick movement on XInput and lightly nudge the Sony stick on the other axis. Use each pad's other controls. | The stronger stick supplies both coordinates. Buttons combine. Each trigger takes its higher value. |
| One pad only, then an SDL-owned PlayStation device | Repeat basic input, prompt switching and rumble checks in each configuration. | Existing single-pad behavior remains intact. When SDL claims a PlayStation device, the native path still stands down. |

Record device models, transport, connection order, input backend and the first action that fails. Report any mismatch between buttons, prompts, vibration and triggers separately. There is still one logical player.

## VRAM

Keep the GPU, driver, resolution, quality preset, warmed caches and camera route fixed. Record the effective budget, shared memory, frame-time spikes and display mode. Alternate base and patched runs and repeat each configuration at least three times. Use the same length and patch 04 on both sides when comparing F9 readings.

1. **XeSS frame generation.** Use a device with an effective budget below 10 GiB. Reproduce the [long-session report](https://git.gtahub.st/github/VGLALALA--vodka-rdna/issues/504) with XeSS FG 2× for 30 minutes. Confirm that the XeSS swap chain actually presents. Test patch 02 separately. Repeat with generation disabled and check a budget of at least 10 GiB as controls. Watch for higher shared-memory use or worse frame times.
2. **Quota pressure.** Compare patch 03 on a loading or streaming route. Include a machine without GPU upload heap support if available. Track the Copies pool, texture growth and stutter. A change to a short-lived budget sample can be invisible in coarse memory summaries. For a debug trace count admission calls, successful copies and quota refusals within one sample.
3. **Live FSR switching.** Keep frame generation off. Stay in one scene and switch Quality → Balanced → Quality in F10. Wait for at least two memory summaries per step. Repeat three cycles, then compare with a fresh session starting in Quality. Compare equivalent endpoints. An initial increase that plateaus is different from growth after every cycle.
4. **Object distance.** For [report 38](https://git.gtahub.st/VGLALALA/vodka-rdna/issues/38), reset Object distance to its default before comparing Draw distance 20% and 150%. Then hold Draw distance fixed and compare object settings 1 and 4. An explicit `lod_scale` overrides that component of the composite control in `crates/larp-hle/src/settings.rs:1104–1119,1864–1877`.

The full F9 display can show **Alias pool** among its six rows when large enough. This counts allocated heap bytes. Physical residency can differ. The existing threshold of about 0.1 GiB and grouping into Other still apply.

## Compare logs without sharing raw data

Use one UTF-8 session log per run with `card memory summary` records. The GPU code attempts a summary every 900 frames when the necessary samples are available. Intervals vary with frame rate. The optional `LARP_MEM_LOG=1` setting adds a separate, more frequent host memory breakdown for manual review.

Run these commands from this review repository with Python 3.10 or later. No third-party packages are needed.

```powershell
python tools/vram.py before.log after.log
python tools/vram.py --series before.log after.log > samples.csv
python -m unittest discover -s tools -v
```

Run numbers follow the input order. Columns ending in `_mb` and the named pools are in MiB, matching the source's byte shift. Headroom is the effective budget minus usage from the same observation. A negative value means usage exceeded that budget. An empty field means the counter was absent. The peak is the highest sampled value. The script skips records without both card usage and budget and reports an error for a log with no usable records.

For feedback, include the base revision, patch numbers, configuration, actions, expected and actual behavior, the CSV rows and any frame-time regressions. Keep full logs local and review any additional excerpts for private information.
