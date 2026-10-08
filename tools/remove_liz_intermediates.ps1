param([switch]$Execute)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$taskProject = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath.TrimEnd('\')
$taskAuditDir = Join-Path $taskProject '任务归档\清理核对'
$taskPlanPath = Join-Path $taskAuditDir '工程清理计划.json'
$taskPlan = Get-Content -LiteralPath $taskPlanPath -Raw -Encoding UTF8 | ConvertFrom-Json
$taskAllowed = @(
    (Join-Path $taskProject '丽兹素材库'),
    (Join-Path $taskProject '任务拆分暂存'),
    'D:\丽兹校色任务\01_回旋与举指',
    'D:\丽兹校色任务\02_连转与折返',
    'D:\丽兹校色任务\03_提裙与持帽',
    'D:\丽兹校色任务\04_旋转与风裙',
    'D:\丽兹已完成素材_24段'
)
$taskStaging = Join-Path $taskProject '任务拆分暂存'
$taskPlanRootList = ($taskPlan.allowed_roots | Sort-Object) -join '|'
$taskFixedRootList = ($taskAllowed | Sort-Object) -join '|'
if ($taskPlanRootList -ne $taskFixedRootList) {
    throw 'Cleanup root whitelist differs from the reviewed plan.'
}
if ($taskPlan.status -ne 'prepared' -or $taskPlan.retained_unique_video_contents -ne 143) {
    throw 'Cleanup plan does not establish preservation of every transparent video version.'
}

$taskCheckedAncestors = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
function Get-CheckedCleanupPath([string]$Path, [switch]$FreshAncestors) {
    if (-not [IO.Path]::IsPathFullyQualified($Path)) { throw "Relative cleanup target: $Path" }
    $taskResolved = (Resolve-Path -LiteralPath $Path).ProviderPath.TrimEnd('\')
    $taskAbsolute = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    if (-not $taskResolved.Equals($taskAbsolute, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Cleanup target resolves elsewhere: $Path"
    }
    $taskWithin = $false
    foreach ($taskBoundary in $taskAllowed) {
        if ($taskResolved.StartsWith($taskBoundary + '\', [StringComparison]::OrdinalIgnoreCase)) { $taskWithin = $true }
        if ($taskResolved.Equals($taskStaging, [StringComparison]::OrdinalIgnoreCase)) { $taskWithin = $true }
    }
    if (-not $taskWithin) { throw "Cleanup target is outside the explicit task directories: $Path" }
    $taskItem = Get-Item -LiteralPath $taskResolved -Force
    if ($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Cleanup target is a reparse point: $Path" }
    $taskAncestor = [IO.Path]::GetDirectoryName($taskResolved)
    while ($taskAncestor) {
        if (-not $FreshAncestors -and $taskCheckedAncestors.Contains($taskAncestor)) { break }
        $taskAncestorItem = Get-Item -LiteralPath $taskAncestor -Force
        if ($taskAncestorItem.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Cleanup ancestor is a reparse point: $taskAncestor" }
        [void]$taskCheckedAncestors.Add($taskAncestor)
        $taskAncestor = [IO.Path]::GetDirectoryName($taskAncestor)
    }
    return $taskResolved
}

# Complete all path and preservation checks before the first deletion.
$taskOperations = @($taskPlan.operations)
foreach ($taskOperation in $taskOperations) {
    $taskOperation.path = Get-CheckedCleanupPath $taskOperation.path
    if ($taskOperation.kind -notin @('tree','file')) { throw 'Unknown cleanup operation' }
    $taskIsContainer = (Get-Item -LiteralPath $taskOperation.path -Force).PSIsContainer
    if (($taskOperation.kind -eq 'tree') -ne $taskIsContainer) { throw "Target type changed: $($taskOperation.path)" }
}
$taskTreePaths = @($taskOperations | Where-Object kind -eq 'tree' | ForEach-Object path)
$taskDeletedFiles = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($taskOperation in $taskOperations) {
    if ($taskOperation.kind -eq 'file') { [void]$taskDeletedFiles.Add($taskOperation.path) }
}
Write-Output "Checking $($taskPlan.protected_files.Count) retained videos, originals, references and index records..."
foreach ($taskProtected in $taskPlan.protected_files) {
    if ($taskDeletedFiles.Contains($taskProtected.path)) { throw "Protected file is selected for deletion: $($taskProtected.path)" }
    foreach ($taskTree in $taskTreePaths) {
        if ($taskProtected.path.StartsWith($taskTree + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Protected file lies in a selected directory: $($taskProtected.path)"
        }
    }
    $taskFile = Get-Item -LiteralPath $taskProtected.path -Force
    if ($taskFile.Length -ne $taskProtected.bytes) { throw "Protected file size changed: $($taskProtected.path)" }
    $taskHash = (Get-FileHash -LiteralPath $taskProtected.path -Algorithm SHA256).Hash
    if ($taskHash -ne $taskProtected.sha256) { throw "Protected file hash changed: $($taskProtected.path)" }
}
foreach ($taskRedirect in $taskPlan.redirect_updates) {
    [void](Get-CheckedCleanupPath $taskRedirect.path)
    $taskBackupPath = (Resolve-Path -LiteralPath $taskRedirect.archive_path).ProviderPath
    $taskBackupBoundary = Join-Path $taskProject '任务归档\索引历史源码'
    if (-not $taskBackupPath.StartsWith($taskBackupBoundary + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Legacy index backup is outside the archive.'
    }
    if ((Get-FileHash -LiteralPath $taskBackupPath -Algorithm SHA256).Hash -ne $taskRedirect.original_sha256) {
        throw 'Legacy index backup differs.'
    }
}
Write-Output "Reviewed cleanup: $($taskPlan.delete_file_count) intermediate files, $([math]::Round($taskPlan.delete_logical_bytes / 1GB, 2)) GiB logical file bytes; all 143 unique video versions preserved."
if (-not $Execute) { Write-Output 'Read-only validation passed. Use -Execute for the user-authorized cleanup.'; exit 0 }

$taskStarted = [DateTime]::UtcNow.ToString('o')
$taskFreeBefore = ([IO.DriveInfo]::new('D')).AvailableFreeSpace
$taskJournalPath = Join-Path $taskAuditDir '工程清理执行日志.jsonl'
$taskJournalWriter = [IO.StreamWriter]::new($taskJournalPath, $true, [Text.UTF8Encoding]::new($false))
$taskJournalWriter.AutoFlush = $true
$taskCompleted = 0
$taskCompletedFiles = 0
$taskCompletedBytes = [long]0
foreach ($taskOperation in $taskOperations) {
    # Re-resolve the exact absolute target immediately before each native deletion.
    $taskTarget = $taskOperation.path
    if ($taskOperation.kind -eq 'tree') {
        $taskTarget = Get-CheckedCleanupPath $taskOperation.path -FreshAncestors
        Write-Output "Removing intermediate directory: $taskTarget"
        Remove-Item -LiteralPath $taskTarget -Recurse -Force -ErrorAction Stop
    } else {
        Remove-Item -LiteralPath $taskTarget -Force -ErrorAction Stop
    }
    $taskCompleted++
    $taskCompletedFiles += $taskOperation.files
    $taskCompletedBytes += $taskOperation.bytes
    $taskJournalRow = @{path=$taskTarget;kind=$taskOperation.kind;files=$taskOperation.files;bytes=$taskOperation.bytes;removed_at=[DateTime]::UtcNow.ToString('o')} | ConvertTo-Json -Compress
    $taskJournalWriter.WriteLine($taskJournalRow)
    if (($taskCompleted % 1000) -eq 0) { Write-Output "Removed $taskCompleted/$($taskOperations.Count) selected paths." }
}
$taskJournalWriter.Dispose()

# Re-check the protected bytes after removal. This is file integrity, not a new video review.
Write-Output 'Cleanup deletion finished; verifying all preserved files...'
foreach ($taskProtected in $taskPlan.protected_files) {
    $taskFile = Get-Item -LiteralPath $taskProtected.path -Force
    if ($taskFile.Length -ne $taskProtected.bytes -or (Get-FileHash -LiteralPath $taskProtected.path -Algorithm SHA256).Hash -ne $taskProtected.sha256) {
        throw "Post-cleanup preservation check failed: $($taskProtected.path)"
    }
}
foreach ($taskOperation in $taskOperations) {
    if (Test-Path -LiteralPath $taskOperation.path) { throw "Cleanup target still exists: $($taskOperation.path)" }
}
$taskMainIndex = Join-Path $taskProject '丽兹素材库\index.html'
$taskMainUrl = ([Uri]::new($taskMainIndex)).AbsoluteUri
$taskRedirectHtml = '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=' + $taskMainUrl + '"><title>丽兹透明视频索引</title></head><body><p>中间工程已按用户要求清理，透明视频与索引已保留。</p><p><a href="' + $taskMainUrl + '">打开完整透明视频索引</a></p></body></html>'
$taskUpdatedIndexes = @()
foreach ($taskRedirect in $taskPlan.redirect_updates) {
    $taskIndexPath = Get-CheckedCleanupPath $taskRedirect.path
    Set-Content -LiteralPath $taskIndexPath -Value $taskRedirectHtml -Encoding UTF8
    $taskUpdatedIndexes += @{path=$taskIndexPath;original_archive=$taskRedirect.archive_path;sha256=(Get-FileHash -LiteralPath $taskIndexPath -Algorithm SHA256).Hash}
}
$taskFreeAfter = ([IO.DriveInfo]::new('D')).AvailableFreeSpace
$taskReport = @{
    status='passed'; started_at=$taskStarted; completed_at=[DateTime]::UtcNow.ToString('o');
    deleted_operations=$taskCompleted; deleted_files=$taskCompletedFiles; deleted_logical_bytes=$taskCompletedBytes;
    protected_file_count=$taskPlan.protected_files.Count; preserved_unique_video_contents=143;
    original_videos_and_reference_preserved=$true; other_project_directories_untouched=$true;
    legacy_indexes_redirected=$taskUpdatedIndexes;
    drive_free_bytes_before=$taskFreeBefore;drive_free_bytes_after=$taskFreeAfter; observed_free_space_increase_bytes=($taskFreeAfter-$taskFreeBefore);
    note='Volume free-space change is observational and can include concurrent system activity. All preserved-file SHA256 checks passed.'
}
$taskReport | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $taskAuditDir '工程清理完成核验.json') -Encoding UTF8
$taskReport | ConvertTo-Json -Depth 8 | Write-Output
