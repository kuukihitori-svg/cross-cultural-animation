$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$planPath = Join-Path $projectRoot '丽兹素材库\统一校色\v1\审阅\交接\四组任务打包计划.json'
$plan = Get-Content -LiteralPath $planPath -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $plan.LZ040_frozen_in_source -or $plan.source_passed_clip_count -ne 24) {
    throw 'LZ040 must be accepted and the four package manifests finalized before delivery.'
}
$deliveryRoot = [IO.Path]::GetFullPath('D:\丽兹校色任务')
$stagingRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot '任务拆分暂存\丽兹校色四组_20261008'))
# This is an additive copy only. Never overwrite an existing user task folder.
foreach ($group in $plan.groups) {
    $sourcePath = [IO.Path]::GetFullPath([string]$group.staging_path)
    $targetPath = [IO.Path]::GetFullPath((Join-Path $deliveryRoot ([string]$group.name)))
    if ((Split-Path -Parent $sourcePath) -ne $stagingRoot -or (Split-Path -Parent $targetPath) -ne $deliveryRoot) {
        throw 'Unexpected task folder path.'
    }
    if (Test-Path -LiteralPath $targetPath) { throw "Destination already exists: $targetPath" }
    $manifestPath = Join-Path $sourcePath '任务包清单.json'
    if ((Get-FileHash -LiteralPath $manifestPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $group.package_manifest_sha256) {
        throw "Manifest mismatch: $sourcePath"
    }
}
New-Item -ItemType Directory -Path $deliveryRoot -Force | Out-Null
foreach ($group in $plan.groups) {
    Copy-Item -LiteralPath ([string]$group.staging_path) -Destination $deliveryRoot -Recurse
    Write-Output (Join-Path $deliveryRoot ([string]$group.name))
}
