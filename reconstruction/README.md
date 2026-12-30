# Avoid unused Ray Reconstruction work

Apply these two experimental patches in order to the [upstream base](https://git.gtahub.st/VGLALALA/vodka-rdna/commit/5564fcdbd3b48e52b9ccdd1167502db2a4d4c854). They can also follow [17 and 18](../buffers/README.md) in the combined build. Both changes are in [PR #67](https://git.gtahub.st/VGLALALA/vodka-rdna/pulls/67).

| Controlled 1920 × 1080 case | Before | After | Measurement point |
|---|---:|---:|---|
| [19 · Refused creation](0019-refused-rr-guides.patch) | 54.8125 MiB | 0 MiB | Cached guide textures after releasing the command list |
| [20 · Usable title mask](0020-rr-reactive-mask.patch) | 50.3125 MiB | 47.8125 MiB | New guide textures for a fresh size, without hit distance |

The figures come from the layer's Ray Reconstruction pool on an RX 9070 XT using real D3D12 resources and synthetic inputs. They exclude the input textures, the descriptor ring and memory internal to the driver. **The two cases overlap. Do not add them.** The first uses both optional guides, the second tests only the mask. Results depend on allocation granularity and which features a title uses. No NVIDIA runtime, game, frame rate or total VRAM measurement is implied.

## When creation fails

NGX feature creation already remembers a refusal for an exact request. The old path could still prepare inputs and dispatch the guide shader each frame before looking up that decision. The [control](control/rr-before.patch) measures the retained set after simulating this refusal.

Patch 19 checks the existing decision before gathering. The render limit, output size, automatic exposure and roughness packing must all match. A busy feature slot leaves the original decision in charge. A first refusal uncaches only the set that supplied the converted albedo. A newer set at a different size stays untouched. Failed evaluations keep their existing retry behavior.

A gated graphics queue checks that the full 57,475,072 bytes stay live while a recorded conversion is still in flight. Once the GPU fence signals and the list releases its references, the counter returns to baseline. The test models the creation result and actually runs the conversion on the GPU.

## When the title provides a mask

The title's mapped reactive mask already wins during evaluation. Previously the shader could read HDR colour and write an unused R8 fallback anyway. The [control](control/mask-before.patch) models that selection. Patch 20 decides after mapping, so an unavailable host copy still gets a fallback. Colour remains an input to DLSS itself.

If a frame needs a fallback later, the first one costs 2,621,440 bytes here. A subsequent frame with a valid title mask skips the work but keeps that allocation available for reuse. The test alternates availability twice. The saving in the table applies while no fallback has been needed at this size.

The [optional readback test](control/guide-readback.patch) runs the old conversion, the supplied-mask path and the fallback path with fresh targets on the same graphics queue. It compares all 419,328 bytes of diffuse albedo, specular albedo, normals with roughness, and hit distance across 256 × 63 pixels for each comparison. It also checks all 16,128 R8 fallback bytes and exercises bright, dark, negative and non-finite colour inputs. Both guide comparisons and the fallback comparison were byte-identical. This covers the conversion shader. Visual quality, driver refusal and recovery still need a live NVIDIA test.

## Verification

The source trees after 19 and 20 on the base revision are `501c701df387ca2d9ee85f61bc7a5b72de795b7d` and `099c7889df15753c2270adddb70dfade9a507fa9`. Each stage passed 897 GPU and 49 overlay tests.

The [PRs #64–66](../README.md) plus experiments 13–20 produced tree `c813b14cdd3521c243ba252936b54c694c9d0952`. All 1,878 enabled tests passed with `cargo test --locked --no-fail-fast --workspace --lib --bins`. It skipped 51 opt-in tests. Another 26 selected GPU tests passed separately with the [legacy test settings](../streaming/README.md#integration). The debug-layer detiling check remains excluded. The optional readback above is separate from those totals.

The release build passed `cargo build --locked --release -p larp --bin vodka` and started with `--help` and `run --help` (local build ID `test-c813b14cdd3521c2`). All seven checks in the clean-worktree procedure below passed again, with the same allocation and readback results.

## Reproduce

Use the project's Windows build prerequisites, a D3D12 adapter and PowerShell. Start from an upstream checkout beside this repository. The commands create one separate worktree, use a local Cargo target and run each check in its own process. The control tests intentionally expect the old behavior. Test-only diffs are removed after the checks, leaving the two implementation patches applied.

```powershell
$base = '5564fcdbd3b48e52b9ccdd1167502db2a4d4c854'
$patches = (Resolve-Path ..\rdna-input-vram\reconstruction).Path
git worktree add --detach ..\rdna-rr-check $base
if ($LASTEXITCODE) { throw 'New checkout failed' }

function Test-GuideCase([string]$Name, [bool]$Ignored = $true) {
    $options = @('--exact', '--test-threads=1', '--nocapture')
    if ($Ignored) { $options += '--ignored' }
    $output = cargo test --locked -p larp-gpu --lib $Name --target-dir target -- @options
    $code = $LASTEXITCODE
    $output
    if ($code -ne 0 -or -not ($output -match '^test result: ok\. 1 passed')) {
        throw "Failed or missing test $Name"
    }
}

Push-Location ..\rdna-rr-check
try {
    $control = @("$patches\control\rr-before.patch", "$patches\control\mask-before.patch")
    git apply --whitespace=error @control
    if ($LASTEXITCODE) { throw 'Control patches failed' }
    Test-GuideCase 'rr::convert::control_creation_refusal_keeps_converted_guides'
    Test-GuideCase 'rr::convert::tests::control_title_mask_is_preferred_after_allocating_a_fallback'
    git apply -R @control
    if ($LASTEXITCODE -or (git status --porcelain --untracked-files=no)) { throw 'Control reversal failed' }

    git am --whitespace=error "$patches\0019-refused-rr-guides.patch" "$patches\0020-rr-reactive-mask.patch"
    if ($LASTEXITCODE -or (git rev-parse 'HEAD^{tree}') -ne '099c7889df15753c2270adddb70dfade9a507fa9') {
        throw 'Unexpected source tree'
    }
    Test-GuideCase 'dlss::tests::skip_guide_work_only_for_the_exact_refused_creation' $false
    Test-GuideCase 'rr::convert::refused_guides_live_only_until_their_recorded_conversion_finishes'
    Test-GuideCase 'rr::convert::tests::title_mask_skips_fallback_until_the_input_is_unavailable'
    Test-GuideCase 'rr::convert::tests::conversions_on_one_list_share_the_ring_heap_until_the_list_is_released'
    git apply --whitespace=error "$patches\control\guide-readback.patch"
    if ($LASTEXITCODE) { throw 'Readback check failed to apply' }
    Test-GuideCase 'rr::convert::compare_converted_guide_bytes_with_and_without_mask'
    git apply -R "$patches\control\guide-readback.patch"
    if ($LASTEXITCODE -or (git status --porcelain --untracked-files=no)) { throw 'Readback reversal failed' }
} finally { Pop-Location }
```
