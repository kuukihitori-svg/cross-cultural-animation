#requires -Version 5.1
[CmdletBinding()]
param([string]$SourceRoot = "")

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0
$DestinationRoot = $null
$RegistrationSucceeded = $false

function Assert-JianyingClosed {
    $running = @(Get-Process -Name "JianyingPro" -ErrorAction SilentlyContinue)
    if ($running.Count -gt 0) {
        throw "检测到 JianyingPro 正在运行。请先正常关闭剪映，再重新运行。脚本不会终止任何进程。"
    }
}

function Read-JsonObject([string]$Path) {
    $raw = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
    $parsed = $script:Json.DeserializeObject($raw)
    # Preserve dictionaries and empty/root arrays instead of pipeline-unrolling.
    return ,$parsed
}

function Write-JsonObject([string]$Path, [object]$Value) {
    $serialized = $script:Json.Serialize($Value)
    [System.IO.File]::WriteAllText($Path, $serialized, $script:Utf8NoBom)
}

function Get-ByteHash([byte[]]$Bytes) {
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        return [System.BitConverter]::ToString($hasher.ComputeHash($Bytes))
    } finally {
        $hasher.Dispose()
    }
}

function Get-ProjectRoot([string]$Requested) {
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Requested)) {
        $candidates = @($Requested)
    } else {
        $candidates = @($PSScriptRoot, (Split-Path -Parent $PSScriptRoot))
    }
    foreach ($candidate in $candidates) {
        $full = [System.IO.Path]::GetFullPath($candidate).TrimEnd("\", "/")
        if ((Test-Path -LiteralPath (Join-Path $full "draft_content.json") -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $full "draft_meta_info.json") -PathType Leaf) -and
            (Test-Path -LiteralPath (Join-Path $full "Timelines\project.json") -PathType Leaf)) {
            return $full
        }
    }
    throw "找不到完整解压的草稿。请先完整解压 1008-v5-jianying-draft.zip，并保留 support、Timelines、subdraft 和 materials。"
}

function Resolve-PortableFile([string]$Value, [string]$OriginalRoot,
                              [string]$InstalledRoot, [string]$OriginalJsonDirectory) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
    # Absolute paths, drive paths and URI schemes are deliberately untouched.
    if ([System.IO.Path]::IsPathRooted($Value) -or
        $Value -match "^[A-Za-z][A-Za-z0-9+.-]*:" -or
        $Value.StartsWith("\\")) { return $null }
    $relative = $Value.Replace("/", "\")
    foreach ($base in @($OriginalRoot, $OriginalJsonDirectory)) {
        try {
            $original = [System.IO.Path]::GetFullPath((Join-Path $base $relative))
        } catch { continue }
        $prefix = $OriginalRoot.TrimEnd("\") + "\"
        if (-not $original.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            continue
        }
        if ([System.IO.File]::Exists($original)) {
            $suffix = $original.Substring($prefix.Length)
            $installed = [System.IO.Path]::GetFullPath((Join-Path $InstalledRoot $suffix))
            if ([System.IO.File]::Exists($installed)) { return $installed }
        }
    }
    return $null
}

function Resolve-LocalBuiltin([string]$Value, [hashtable]$Stats) {
    # The only supported absolute-path rewrite is an observed Jianying resource
    # location. Arbitrary absolute media/font paths remain untouched.
    if (-not [System.IO.Path]::IsPathRooted($Value)) { return $null }
    $normalized = $Value.Replace("\", "/")
    $resourceBase = $null
    $tail = $null
    if ($normalized -match "(?i)(?:^|/)JianyingPro/Apps/[^/]+/Resources(?:/(?<tail>.*))?$") {
        $tail = [string]$Matches["tail"]
        if ($null -ne $script:NewestAppDirectory) {
            $resourceBase = Join-Path $script:NewestAppDirectory "Resources"
        }
    } elseif ($normalized -match "(?i)(?:^|/)JianyingPro/User Data/Cache/effect(?:/(?<tail>.*))?$") {
        $tail = [string]$Matches["tail"]
        $resourceBase = Join-Path $env:LOCALAPPDATA "JianyingPro\User Data\Cache\effect"
    } else {
        return $null
    }
    if ($null -ne $resourceBase) {
        try {
            $baseFull = [System.IO.Path]::GetFullPath($resourceBase).TrimEnd("\")
            if ([string]::IsNullOrEmpty($tail)) {
                $candidate = $baseFull
            } else {
                $candidate = [System.IO.Path]::GetFullPath((Join-Path $resourceBase $tail.Replace("/", "\")))
            }
            $inside = $candidate.Equals($baseFull, [System.StringComparison]::OrdinalIgnoreCase) -or
                      $candidate.StartsWith($baseFull + "\", [System.StringComparison]::OrdinalIgnoreCase)
            if ($inside -and ([System.IO.File]::Exists($candidate) -or
                              [System.IO.Directory]::Exists($candidate))) {
                $Stats.BuiltinRebased = [int]$Stats.BuiltinRebased + 1
                return $candidate
            }
        } catch {
            # An invalid or missing local resource never causes a guessed rewrite.
        }
    }
    $Stats.BuiltinMissing = [int]$Stats.BuiltinMissing + 1
    if (-not $Stats.MissingBuiltinPaths.Contains($Value)) {
        [void]$Stats.MissingBuiltinPaths.Add($Value)
    }
    return $null
}

function Update-RelativeFiles([object]$Node, [string]$OriginalRoot,
                              [string]$InstalledRoot, [string]$OriginalJsonDirectory,
                              [hashtable]$Stats) {
    if ($null -eq $Node) { return }
    if ($Node -is [System.Collections.IDictionary]) {
        foreach ($key in @($Node.Keys)) {
            $value = $Node[$key]
            if ($value -is [string]) {
                # These names are actual file-path fields. A matching name alone
                # is insufficient: the relative file must exist in both copies.
                if (($key -eq "path") -or ($key -match "_path$") -or ($key -eq "draft_cover")) {
                    $resolved = Resolve-LocalBuiltin $value $Stats
                    if ($null -eq $resolved) {
                        $resolved = Resolve-PortableFile $value $OriginalRoot $InstalledRoot $OriginalJsonDirectory
                    }
                    if ($null -ne $resolved) {
                        $Node[$key] = $resolved
                        $Stats.Paths = [int]$Stats.Paths + 1
                    }
                } elseif (($key -eq "content") -or ($key -eq "base_content")) {
                    $trimmed = $value.TrimStart()
                    if ($trimmed.StartsWith("{") -or $trimmed.StartsWith("[")) {
                        try {
                            $embedded = $script:Json.DeserializeObject($value)
                        } catch {
                            continue
                        }
                        $before = [int]$Stats.Paths
                        Update-RelativeFiles $embedded $OriginalRoot $InstalledRoot $OriginalJsonDirectory $Stats
                        if ([int]$Stats.Paths -ne $before) {
                            # Text values are not searched/replaced; only actual
                            # nested file-path fields (e.g. styles[].font.path).
                            $Node[$key] = $script:Json.Serialize($embedded)
                            $Stats.Embedded = [int]$Stats.Embedded + 1
                        }
                    }
                }
            } else {
                Update-RelativeFiles $value $OriginalRoot $InstalledRoot $OriginalJsonDirectory $Stats
            }
        }
    } elseif ($Node -is [System.Collections.IList]) {
        foreach ($item in $Node) {
            Update-RelativeFiles $item $OriginalRoot $InstalledRoot $OriginalJsonDirectory $Stats
        }
    }
}

function Try-RegisterDraft([string]$ProjectsRoot, [object]$Meta) {
    $index = Join-Path $ProjectsRoot "root_meta_info.json"
    if (-not [System.IO.File]::Exists($index)) {
        Write-Warning "未发现现有 root_meta_info.json；不会新建或猜测列表格式。"
        return $false
    }
    try {
        $originalBytes = [System.IO.File]::ReadAllBytes($index)
        $originalHash = Get-ByteHash $originalBytes
        $registry = Read-JsonObject $index
    } catch {
        Write-Warning "root_meta_info.json 不是可识别的合法 JSON；保留原文件，不注册。"
        return $false
    }
    if (($registry -isnot [System.Collections.IDictionary]) -or
        (-not $registry.ContainsKey("all_draft_store")) -or
        ($registry["all_draft_store"] -isnot [System.Collections.IList])) {
        Write-Warning "未识别 all_draft_store 数组；保留原列表，不注册。"
        return $false
    }
    $store = $registry["all_draft_store"]
    $known = ($store.Count -eq 0)
    foreach ($entry in $store) {
        if (($entry -is [System.Collections.IDictionary]) -and
            $entry.ContainsKey("draft_id") -and $entry.ContainsKey("draft_fold_path") -and
            ($entry["draft_id"] -is [string]) -and ($entry["draft_fold_path"] -is [string])) {
            $known = $true
        }
    }
    if (-not $known) {
        Write-Warning "现有列表条目不含可识别的 draft_id/draft_fold_path；保留原列表，不注册。"
        return $false
    }
    Assert-JianyingClosed
    $backup = $index + ".backup_" + (Get-Date -Format "yyyyMMdd_HHmmss") + "_" +
              ([guid]::NewGuid().ToString("N").Substring(0, 8))
    $temporary = $index + ".install_" + [guid]::NewGuid().ToString("N") + ".tmp"
    try {
        # Copy exact original bytes before writing a new index.
        [System.IO.File]::Copy($index, $backup, $false)
        $newStore = New-Object System.Collections.ArrayList
        foreach ($entry in $store) { [void]$newStore.Add($entry) }
        [void]$newStore.Add($Meta)
        $registry["all_draft_store"] = [object[]]$newStore.ToArray()
        Write-JsonObject $temporary $registry
        $null = Read-JsonObject $temporary
        Assert-JianyingClosed
        if ((Get-ByteHash ([System.IO.File]::ReadAllBytes($index))) -ne $originalHash) {
            throw "本地草稿列表在操作期间已变化；本次不覆盖。"
        }
        # Atomic replacement; no unsafe overwrite fallback on unsupported filesystems.
        [System.IO.File]::Replace($temporary, $index, $null)
        Write-Host ("已备份本地草稿列表：" + $backup)
        return $true
    } catch {
        Write-Warning ("未完成列表注册，已有文件不强制覆盖：" + $_.Exception.Message)
        return $false
    } finally {
        if ([System.IO.File]::Exists($temporary)) {
            [System.IO.File]::Delete($temporary)
        }
    }
}

try {
    if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
        throw "未找到当前用户的 LOCALAPPDATA；不猜测安装位置。"
    }
    Assert-JianyingClosed
    Add-Type -AssemblyName System.Web.Extensions
    $script:Json = New-Object System.Web.Script.Serialization.JavaScriptSerializer
    $script:Json.MaxJsonLength = [int]::MaxValue
    $script:Json.RecursionLimit = 1024
    $script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [Console]::OutputEncoding = $script:Utf8NoBom
    $script:NewestAppDirectory = $null
    $appsRoot = Join-Path $env:LOCALAPPDATA "JianyingPro\Apps"
    if ([System.IO.Directory]::Exists($appsRoot)) {
        $versions = @(Get-ChildItem -LiteralPath $appsRoot -Directory |
                      Where-Object { $_.Name -match "^[0-9]+(\.[0-9]+){1,3}$" } |
                      Sort-Object -Property @{ Expression = { [version]$_.Name }; Descending = $true })
        if ($versions.Count -gt 0) { $script:NewestAppDirectory = $versions[0].FullName }
    }

    $SourceRoot = Get-ProjectRoot $SourceRoot
    $projects = Join-Path $env:LOCALAPPDATA "JianyingPro\User Data\Projects\com.lveditor.draft"
    $null = [System.IO.Directory]::CreateDirectory($projects)
    $baseName = "1008_双语字幕_v5_20261018"
    $folderName = $baseName
    $candidate = Join-Path $projects $folderName
    while (Test-Path -LiteralPath $candidate) {
        $folderName = $baseName + "_" + (Get-Date -Format "yyyyMMdd_HHmmss") + "_" +
                      ([guid]::NewGuid().ToString("N").Substring(0, 8))
        $candidate = Join-Path $projects $folderName
    }
    $DestinationRoot = [System.IO.Path]::GetFullPath($candidate)
    if ($DestinationRoot.StartsWith($SourceRoot.TrimEnd("\") + "\",
                                   [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "目标目录位于源目录内部；停止以避免递归复制。"
    }
    $links = @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -Force |
               Where-Object { $_.Attributes -band [System.IO.FileAttributes]::ReparsePoint })
    if ($links.Count -gt 0) { throw "源包含目录联接或符号链接；请使用完整解压的普通文件包。" }

    $sourceMeta = Read-JsonObject (Join-Path $SourceRoot "draft_meta_info.json")
    if (($sourceMeta -isnot [System.Collections.IDictionary]) -or
        (-not $sourceMeta.ContainsKey("draft_id")) -or
        (-not $sourceMeta.ContainsKey("draft_fold_path")) -or
        (-not $sourceMeta.ContainsKey("draft_root_path"))) {
        throw "源草稿元信息格式不符合此辅助脚本；未修改源文件。"
    }
    $sourceProject = Read-JsonObject (Join-Path $SourceRoot "Timelines\project.json")
    if (($sourceProject -isnot [System.Collections.IDictionary]) -or
        (-not $sourceProject.ContainsKey("id"))) { throw "无法识别 Timelines/project.json。" }
    # Require the root and all nested/timeline native drafts to be plaintext JSON.
    foreach ($file in @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -File -Filter "draft_content.json")) {
        $parsedDraft = Read-JsonObject $file.FullName
        if ($parsedDraft -isnot [System.Collections.IDictionary]) {
            throw ("草稿不是明文 JSON 对象：" + $file.FullName)
        }
    }

    Write-Host ("正在复制完整草稿与素材到新目录：" + $DestinationRoot)
    $null = New-Item -ItemType Directory -Path $DestinationRoot
    foreach ($entry in @(Get-ChildItem -LiteralPath $SourceRoot -Force)) {
        Copy-Item -LiteralPath $entry.FullName -Destination $DestinationRoot -Recurse
    }

    $stats = @{ Paths = 0; Embedded = 0; Json = 0; Unreadable = 0;
                BuiltinRebased = 0; BuiltinMissing = 0;
                MissingBuiltinPaths = (New-Object System.Collections.ArrayList) }
    foreach ($file in @(Get-ChildItem -LiteralPath $DestinationRoot -Recurse -File -Filter "*.json")) {
        try { $document = Read-JsonObject $file.FullName } catch {
            $stats.Unreadable = [int]$stats.Unreadable + 1
            Write-Warning ("非明文/无法解析的附属 JSON 未修改：" + $file.FullName)
            continue
        }
        $relativeJson = $file.FullName.Substring($DestinationRoot.Length).TrimStart("\")
        $sourceJsonDirectory = Split-Path -Parent (Join-Path $SourceRoot $relativeJson)
        $before = [int]$stats.Paths
        Update-RelativeFiles $document $SourceRoot $DestinationRoot $sourceJsonDirectory $stats
        if ([int]$stats.Paths -ne $before) { Write-JsonObject $file.FullName $document }
        $stats.Json = [int]$stats.Json + 1
    }

    $projectId = [guid]::NewGuid().ToString("D").ToUpperInvariant()
    $metaPath = Join-Path $DestinationRoot "draft_meta_info.json"
    $meta = Read-JsonObject $metaPath
    $meta["draft_id"] = $projectId
    $meta["draft_fold_path"] = $DestinationRoot
    $meta["draft_root_path"] = $projects
    if ($meta.ContainsKey("draft_name")) { $meta["draft_name"] = $folderName }
    $epoch = [DateTime]::SpecifyKind([DateTime]"1970-01-01 00:00:00", [DateTimeKind]::Utc)
    $nowUs = [long][Math]::Floor(([DateTime]::UtcNow.Ticks - $epoch.Ticks) / 10)
    if ($meta.ContainsKey("tm_draft_create")) { $meta["tm_draft_create"] = $nowUs }
    if ($meta.ContainsKey("tm_draft_modified")) { $meta["tm_draft_modified"] = $nowUs }
    Write-JsonObject $metaPath $meta
    $timelineProjectPath = Join-Path $DestinationRoot "Timelines\project.json"
    $timelineProject = Read-JsonObject $timelineProjectPath
    $timelineProject["id"] = $projectId
    # Preserve main_timeline_id, timelines[].id and every actual timeline/draft ID.
    Write-JsonObject $timelineProjectPath $timelineProject

    $RegistrationSucceeded = Try-RegisterDraft $projects $meta
    Write-Host ""
    Write-Host ("文件复制完成：" + $DestinationRoot)
    Write-Host ("新项目 GUID：" + $projectId)
    Write-Host ("已重定位项目文件/实际本机资源路径 " + $stats.Paths + " 处；内嵌 content/base_content JSON " +
                $stats.Embedded + " 处。源包和字幕文字未修改。")
    Write-Host ("其中本机内置资源匹配 " + $stats.BuiltinRebased + " 处。")
    if ($stats.BuiltinMissing -gt 0) {
        Write-Warning ("有 " + $stats.BuiltinMissing + " 处内置效果/动画路径未找到新本机资源（" +
                       $stats.MissingBuiltinPaths.Count + " 个不同路径），均保留原值。")
        foreach ($missing in @($stats.MissingBuiltinPaths | Select-Object -First 5)) {
            Write-Warning ("待客户端载入/下载或人工核对：" + $missing)
        }
        Write-Warning "项目素材已复制不代表所有剪映内置资源已就绪；本脚本不会联网下载。"
    }
    if ($stats.Unreadable -gt 0) {
        Write-Warning ("有 " + $stats.Unreadable + " 个附属 JSON 未处理，请人工检查。")
    }
    if ($RegistrationSucceeded) {
        Write-Host "已写入可识别的本地草稿列表。请自行打开剪映，检查画面、字体、字幕和音轨。"
    } else {
        Write-Warning "仅完成文件复制，未注册到首页列表。请优先在剪映客户端导入同批 .jypack；未知版本请按客户端提供的方法导入。"
    }
    Write-Host "此包不是剪映客户端另存或加密输出；剪映 11.5 GUI、精确字形与描边尚未实测。脚本不会启动剪映。"
    Write-Host "此辅助脚本只做过编码及文本静态审阅，未在 Windows/PowerShell 5.1 实际执行测试。"
    if ($RegistrationSucceeded) { exit 0 } else { exit 2 }
} catch {
    Write-Error ("操作未完成：" + $_.Exception.Message) -ErrorAction Continue
    if ($null -ne $DestinationRoot -and (Test-Path -LiteralPath $DestinationRoot)) {
        Write-Warning ("已产生的目录保留供检查，不会继续注册或假称成功：" + $DestinationRoot)
    }
    exit 1
}

