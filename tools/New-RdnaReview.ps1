# SPDX-License-Identifier: GPL-3.0-or-later
# Prepare one detached local test checkout. Run this from an upstream clone.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Destination,
    [ValidateSet('Upstream', 'DualSense', 'VramLifetime', 'VramCleanup', 'VramEleven', 'VramReviews', 'FourReviews', 'VramNext', 'WithNext', 'VramChunks', 'WithChunks', 'VramRtScratch', 'WithRtScratch', 'Reviews', 'Streaming', 'Buffers', 'Reconstruction', 'Detiling', 'OwnedSlabs', 'RayTracing')]
    [string]$Set = 'Reviews',
    [string]$Source = '.'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$base = '5564fcdbd3b48e52b9ccdd1167502db2a4d4c854'
# The preview sets add only the standalone runtime patches and their in-tree tests.
$requested = $Set
if ($Set -in 'VramNext', 'VramChunks', 'VramRtScratch') { $Set = 'Upstream' }
if ($Set -in 'WithNext', 'WithChunks', 'WithRtScratch') { $Set = 'FourReviews' }
$checkout = (Resolve-Path -LiteralPath $Source).Path
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
if (Test-Path -LiteralPath $out) { throw "Choose a new directory. Already exists at $out" }
if ($env:GIT_INDEX_FILE -or $env:GIT_DIR -or $env:GIT_WORK_TREE) {
    throw 'Run outside a Git hook with the normal index and working directory.'
}
git -C $checkout cat-file -e "$base^{commit}"
if ($LASTEXITCODE) { throw "The source checkout needs upstream commit $base" }

# Tree IDs refer to file contents. Local commit IDs vary with the committer.
$trees = @{
    Upstream = '1da492158c59f31829b135e7b9c50c2a4a5f06b4'
    VramEleven = 'eb9033e71ecb352ad79da33d5146345948d00757'
    VramReviews = 'e1721ee4bd5880329646626b9f529b936a07d561'
    FourReviews = '0bb0eee38a95cee294c7daef963a5f80a9fa660d'
    DualSense = '882b031f9389489ea75169962273da9d212a9b51'
    VramLifetime = '39df9d36a6a9941f785ed2dcb0b051585a4de524'
    VramCleanup = '940d80323acac3f9c6769d708f7011bd549888fe'
    Reviews = '40289a7a13d96ec41e07e40d82c0ed7e05609a74'
    Streaming = '474d1ec5c5c1e163a7fee96316fd1c0f77cff313'
    Buffers = '428301ebc357c37e2583813ba22c89ad01edd23c'
    Reconstruction = 'c813b14cdd3521c243ba252936b54c694c9d0952'
    Detiling = 'fdd90442138e7efa553b8d8f090ad6a65bb7e603'
    OwnedSlabs = 'b94f06a4c34677219db39ba214dab85bb3b76c17'
    RayTracing = '0bec5b24c71f764ea06a88ef7a095aeaa8802bd0'
}
$series = @{
    Upstream = @()
    VramEleven = @('standalone/0067-vram-eleven.patch')
    DualSense = @(
        'patches/0001-dualsense-input.patch'
        'patches/0005-motor-stop.patch'
    )
    VramLifetime = @(
        'patches/0002-xess-headroom.patch'
        'patches/0003-copy-quotas.patch'
        'patches/0004-alias-pool-overlay.patch'
        'patches/0006-frame-input-resize.patch'
        'patches/0007-stale-layout.patch'
        'patches/0008-alias-lifetime.patch'
    )
    VramCleanup = @(
        'standalone/0066-vram-cleanup.patch'
    )
    Streaming = @(
        'streaming/0013-streamline-tag-images.patch'
        'streaming/0014-tile-spare-budget.patch'
        'streaming/0015-cold-input-sizes.patch'
        'streaming/0016-streaming-copy-room.patch'
    )
    Buffers = @(
        'buffers/0017-frame-warp-output.patch'
        'buffers/0018-pack-copy-tails.patch'
    )
    Reconstruction = @(
        'reconstruction/0019-refused-rr-guides.patch'
        'reconstruction/0020-rr-reactive-mask.patch'
    )
    Detiling = @(
        'detiling/0021-cold-detile-spare.patch'
    )
    OwnedSlabs = @(
        'slabs/0022-full-owned-heap.patch'
    )
    RayTracing = @(
        'raytracing/0023-stale-ray-tracing-table.patch'
    )
}
$series.Reviews = @($series.DualSense + $series.VramLifetime | Sort-Object) + $series.VramCleanup
$series.FourReviews = $series.Reviews + $series.VramEleven
$series.VramReviews = $series.VramLifetime + $series.VramCleanup + $series.VramEleven
$order = @('Reviews', 'Streaming', 'Buffers', 'Reconstruction', 'Detiling', 'OwnedSlabs', 'RayTracing')
$stages = if ($Set -in $order) {
    foreach ($stage in $order) {
        $stage
        if ($stage -eq $Set) { break }
    }
} else { $Set }
foreach ($stage in $stages) {
    foreach ($file in $series[$stage]) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $file) -PathType Leaf)) { throw "Missing $file" }
    }
}

git -C $checkout worktree add --detach $out $base
if ($LASTEXITCODE) { throw 'Worktree creation failed' }
foreach ($stage in $stages) {
    $paths = @($series[$stage] | ForEach-Object { Join-Path $root $_ })
    if ($paths.Count -gt 0) {
        git -C $out am --3way --whitespace=error @paths
        if ($LASTEXITCODE) { throw "Could not apply $stage. Inspect git status in $out" }
    }
    $tree = git -C $out rev-parse 'HEAD^{tree}'
    if ($LASTEXITCODE -or $tree -ne $trees[$stage]) { throw "Unexpected source tree for $stage ($tree)" }
    Write-Output "Verified $stage ($tree)"
}
if ($requested -ne $Set) {
    $patches = @()
    $expected = @()
    if ($requested -notin 'VramChunks', 'VramRtScratch') {
        $patches += @(
            'raygrid/0024-idle-ray-grid.patch'
            'livetables/0025-live-slab-tail.patch'
            'guidecache/0026-idle-rr-targets.patch'
        )
        if ($requested -eq 'VramNext') {
            $expected += @('3f699ce086a4cb2b96d9b3bce40bf700e4548885', '06753255f558f4ea69d2af2b60ed438d0e698586', 'b6a82ca348476b01a3b99641142a5ccc9e440d28')
        } else {
            $expected += @('81f65e3b2e17ab9df76efb8fe9bcda22a30dc60f', '593771be0410957a4cb834c4647197da477d3856', 'd3a17923fccf0f97b43336349bd09a101f32a2ff')
        }
    }
    if ($requested -in 'VramChunks', 'WithChunks', 'WithRtScratch') {
        $patches += @('chunks/0028-scratch.patch', 'chunks/0029-order.patch')
        if ($requested -eq 'VramChunks') {
            $expected += @('8b494c681afbb5e0ab3a4d4d1229443180542af3', 'a7c88f7a55bcf1c02a3665f042680c00664788e6')
        } else {
            $expected += @('f7db49ffe0fdd931876f2267090ec730c3a2835a', '4f5c401a09b01d18b90ec66b2dcb6d306601ff3d')
        }
    }
    if ($requested -in 'VramRtScratch', 'WithRtScratch') {
        $patches += 'rt-scratch/0031-rt-scratch.patch'
        if ($requested -eq 'VramRtScratch') {
            $expected += 'c790bd2c6d5ac6ec0c18015046494b15f84eb57d'
        } else {
            $expected += 'c7b8ca8fe4a3af61940170ab6e94f85bac71d34b'
        }
    }
    for ($i = 0; $i -lt $patches.Length; $i++) {
        $patch = $patches[$i]
        $file = Join-Path $root $patch
        git -C $out apply --index --whitespace=error $file
        if ($LASTEXITCODE) { throw "Cannot apply $patch. Inspect the new checkout at $out" }
        $tree = git -C $out write-tree
        if ($LASTEXITCODE -or $tree -ne $expected[$i]) { throw "Unexpected source tree for $patch ($tree)" }
        git -C $out commit -q -m "Review $patch locally"
        if ($LASTEXITCODE) { throw "Cannot commit locally. Inspect the new checkout at $out" }
        $tree = git -C $out rev-parse 'HEAD^{tree}'
        if ($LASTEXITCODE -or $tree -ne $expected[$i]) { throw "Unexpected committed tree for $patch ($tree)" }
    }
    Write-Output "Verified $requested ($tree)"
}
$changes = git -C $out status --porcelain --untracked-files=no
if ($LASTEXITCODE -or $changes) { throw "Check the working files in $out" }
Write-Output "Ready at $out"
