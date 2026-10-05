[CmdletBinding()]
param(
    [string]$Root = '',
    [string]$ExpectedOrigin = 'https://github.com/kuukihitori-svg/cross-cultural-animation.git',
    [string]$Branch = 'main',
    [string]$GitPath = 'C:\Users\24985\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\git\cmd\git.exe',
    [string[]]$Paths = @()
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$lockHandle = $null
$logPath = $null
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Write-SyncLog {
    param([string]$Message, [string]$Level = 'INFO')
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'), $Level, $Message
    if ($script:logPath) {
        [System.IO.File]::AppendAllText($script:logPath, $line + [Environment]::NewLine, $script:utf8)
    }
    Write-Host $line
}

function ConvertTo-NativeArgument {
    param([AllowEmptyString()][string]$Value)
    if ($Value.Length -gt 0 -and $Value -notmatch '[\s"]') { return $Value }
    $escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    $escaped = [regex]::Replace($escaped, '(\\+)$', '$1$1')
    return '"' + $escaped + '"'
}

function Invoke-Git {
    param([string[]]$Arguments, [AllowNull()][string]$InputText = $null)
    $allArguments = @('-C', $script:Root, '-c', 'core.quotepath=false') + $Arguments
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $script:GitPath
    $start.Arguments = (($allArguments | ForEach-Object { ConvertTo-NativeArgument $_ }) -join ' ')
    $start.WorkingDirectory = $script:Root
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.RedirectStandardInput = $null -ne $InputText
    $start.StandardOutputEncoding = $script:utf8
    $start.StandardErrorEncoding = $script:utf8
    $start.EnvironmentVariables['GIT_TERMINAL_PROMPT'] = '0'
    $start.EnvironmentVariables['GCM_INTERACTIVE'] = 'Never'
    $start.EnvironmentVariables['GIT_ASKPASS'] = ''
    $start.EnvironmentVariables['SSH_ASKPASS'] = ''
    $start.EnvironmentVariables['GIT_SSH_COMMAND'] = 'ssh -o BatchMode=yes'
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $start
    try {
        [void]$process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if ($null -ne $InputText) {
            $process.StandardInput.Write($InputText)
            $process.StandardInput.Close()
        }
        $process.WaitForExit()
        return [pscustomobject]@{
            ExitCode = $process.ExitCode
            Output = $stdout.GetAwaiter().GetResult().TrimEnd()
            ErrorOutput = $stderr.GetAwaiter().GetResult().TrimEnd()
        }
    } finally {
        $process.Dispose()
    }
}

function Assert-GitSuccess {
    param($Result, [string]$Operation)
    if ($Result.ExitCode -ne 0) {
        throw ('{0} failed (Git exit {1}). {2} {3}' -f $Operation, $Result.ExitCode, $Result.Output, $Result.ErrorOutput)
    }
}

function Get-SyncLiteralPaths {
    param([string[]]$TargetPaths, [string]$ProjectRoot)
    if (@($TargetPaths).Count -eq 0) { throw 'Paths must contain at least one project-relative file or directory.' }
    $projectPrefix = $ProjectRoot + [System.IO.Path]::DirectorySeparatorChar
    $seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $result = [System.Collections.Generic.List[string]]::new()
    foreach ($value in $TargetPaths) {
        if ([string]::IsNullOrWhiteSpace($value) -or [System.IO.Path]::IsPathRooted($value)) {
            throw 'Paths must be nonempty project-relative paths, not absolute or drive-relative paths.'
        }
        $full = [System.IO.Path]::GetFullPath((Join-Path $ProjectRoot $value)).TrimEnd('\', '/')
        if (-not $full.StartsWith($projectPrefix, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Paths must stay inside the project; omit Paths for the entire project: $value"
        }
        $relative = $full.Substring($projectPrefix.Length).Replace('\', '/')
        if ($relative.Split('/') -contains '.git') { throw 'Paths cannot select Git repository internals.' }

        # Reject junction/symlink traversal before Git sees the path. Deleted paths
        # are allowed, provided all existing ancestors remain ordinary directories.
        $ancestor = $full
        while (-not [string]::Equals($ancestor, $ProjectRoot, [StringComparison]::OrdinalIgnoreCase)) {
            if (Test-Path -LiteralPath $ancestor) {
                $item = Get-Item -LiteralPath $ancestor -Force
                if ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                    throw "Paths cannot traverse a junction or symbolic link: $relative"
                }
            }
            $ancestor = [System.IO.Path]::GetDirectoryName($ancestor)
        }
        if (Test-Path -LiteralPath $full -PathType Container) {
            $pending = [System.Collections.Generic.Stack[string]]::new()
            $pending.Push($full)
            while ($pending.Count -gt 0) {
                foreach ($child in @(Get-ChildItem -LiteralPath $pending.Pop() -Force)) {
                    if ($child.Attributes -band [System.IO.FileAttributes]::ReparsePoint) {
                        throw "Selected directory contains a junction or symbolic link: $relative"
                    }
                    if ($child.PSIsContainer) { $pending.Push($child.FullName) }
                }
            }
        }
        if ($seen.Add($relative)) { $result.Add($relative) }
    }
    return $result
}

function Test-SyncPathScope {
    param([string]$Candidate, [string[]]$Scopes)
    $candidatePath = $Candidate.Replace('\', '/')
    foreach ($scope in $Scopes) {
        if ([string]::Equals($candidatePath, $scope, [StringComparison]::OrdinalIgnoreCase) -or
            $candidatePath.StartsWith($scope + '/', [StringComparison]::OrdinalIgnoreCase)) { return $true }
    }
    return $false
}

try {
    if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
    $Root = (Resolve-Path -LiteralPath $Root).ProviderPath
    if (-not (Test-Path -LiteralPath $Root -PathType Container)) { throw 'Root must be an existing directory.' }
    $Root = [System.IO.Path]::GetFullPath($Root).TrimEnd('\', '/')
    if (-not (Test-Path -LiteralPath $GitPath -PathType Leaf)) {
        $gitCommand = Get-Command git.exe -ErrorAction SilentlyContinue
        if (-not $gitCommand) { throw 'Git was not found. Supply -GitPath with an installed git.exe path.' }
        $GitPath = $gitCommand.Source
    }
    if ([string]::IsNullOrWhiteSpace($ExpectedOrigin) -or [string]::IsNullOrWhiteSpace($Branch)) {
        throw 'ExpectedOrigin and Branch must not be empty.'
    }
    if ($ExpectedOrigin -match '^https?://[^/]*@') {
        throw 'Do not embed credentials in the remote URL. Use Windows Credential Manager instead.'
    }
    $repository = Invoke-Git @('rev-parse', '--show-toplevel')
    Assert-GitSuccess $repository 'Repository validation'
    $actualRoot = [System.IO.Path]::GetFullPath($repository.Output).TrimEnd('\', '/')
    if (-not [string]::Equals($Root, $actualRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Root must be the repository top-level directory. Refusing to sync a parent repository.'
    }

    $logDirectory = Join-Path $Root '.github-sync'
    [void][System.IO.Directory]::CreateDirectory($logDirectory)
    $logPath = Join-Path $logDirectory ((Get-Date -Format 'yyyy-MM-dd') + '.log')
    try {
        $lockHandle = [System.IO.File]::Open((Join-Path $logDirectory 'sync.lock'), [System.IO.FileMode]::OpenOrCreate, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
    } catch [System.IO.IOException] {
        Write-SyncLog 'Another sync is running; this run was skipped.'
        exit 0
    }

    # Check both fetch and push destinations, including any configured pushurl.
    foreach ($remoteArguments in @(@('remote', 'get-url', '--all', 'origin'), @('remote', 'get-url', '--push', '--all', 'origin'))) {
        $remote = Invoke-Git $remoteArguments
        Assert-GitSuccess $remote 'Remote validation'
        $urls = @($remote.Output -split '\r?\n' | Where-Object { $_ })
        if ($urls.Count -ne 1 -or -not [string]::Equals($urls[0], $ExpectedOrigin, [StringComparison]::Ordinal)) {
            throw 'origin does not match ExpectedOrigin, or has multiple destinations. No files were staged or pushed.'
        }
    }
    $head = Invoke-Git @('symbolic-ref', '--quiet', '--short', 'HEAD')
    Assert-GitSuccess $head 'Branch validation'
    if ($head.Output -ne $Branch) { throw "Current branch must be $Branch. No files were staged or pushed." }
    $gitDirectoryResult = Invoke-Git @('rev-parse', '--absolute-git-dir')
    Assert-GitSuccess $gitDirectoryResult 'Git directory validation'
    foreach ($marker in @('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer')) {
        if (Test-Path -LiteralPath (Join-Path $gitDirectoryResult.Output $marker)) {
            throw 'A merge, rebase, cherry-pick or revert is in progress. Finish it manually before syncing.'
        }
    }
    $conflicts = Invoke-Git @('diff', '--name-only', '--diff-filter=U')
    Assert-GitSuccess $conflicts 'Conflict validation'
    if ($conflicts.Output) { throw 'Unresolved conflicts exist. Resolve them manually before syncing.' }

    # A missing ignore rule would turn every log entry into another commit.
    $ignore = Invoke-Git @('check-ignore', '--quiet', '--no-index', '.github-sync/sync.lock')
    if ($ignore.ExitCode -ne 0) { throw '.gitignore must ignore .github-sync/ before enabling automatic sync.' }
    $trackedLog = Invoke-Git @('ls-files', '--', '.github-sync')
    Assert-GitSuccess $trackedLog 'Log exclusion validation'
    if ($trackedLog.Output) { throw '.github-sync/ contains tracked files. Untrack them manually before enabling sync.' }

    $addArguments = @('add', '-A')
    if ($PSBoundParameters.ContainsKey('Paths')) {
        $selectedPaths = @(Get-SyncLiteralPaths -TargetPaths $Paths -ProjectRoot $Root)
        foreach ($selectedPath in $selectedPaths) {
            $pathIgnore = Invoke-Git @('check-ignore', '--quiet', '--no-index', '--', $selectedPath)
            if ($pathIgnore.ExitCode -eq 0) { throw "Selected path is ignored; ignore protections were preserved: $selectedPath" }
            if ($pathIgnore.ExitCode -ne 1) { Assert-GitSuccess $pathIgnore 'Selected-path ignore validation' }
        }
        $previouslyStaged = Invoke-Git @('diff', '--cached', '--name-only', '-z')
        Assert-GitSuccess $previouslyStaged 'Existing staged-change inspection'
        foreach ($stagedPath in @($previouslyStaged.Output -split "`0" | Where-Object { $_ })) {
            if (-not (Test-SyncPathScope -Candidate $stagedPath -Scopes $selectedPaths)) {
                throw "Existing staged changes outside Paths were preserved; include them or use full sync: $stagedPath"
            }
        }
        # Literal pathspecs prevent wildcard, colon-magic and option interpretation.
        # No -f is used: all existing .gitignore exclusions still apply.
        $addArguments += @('--') + @($selectedPaths | ForEach-Object { ':(literal)' + $_ })
        Write-SyncLog ('Uploading selected paths: ' + ($selectedPaths -join ', '))
    }
    $add = Invoke-Git $addArguments
    Assert-GitSuccess $add 'Staging changes'
    $staged = Invoke-Git @('ls-files', '--stage')
    Assert-GitSuccess $staged 'Staged-file inspection'
    $objectPaths = @{}
    foreach ($entry in @($staged.Output -split '\r?\n')) {
        if ($entry -match '^\d+ ([0-9a-f]+) (\d)\t(.*)$') {
            if ($Matches[2] -ne '0') { throw 'The index contains unresolved conflicts.' }
            if (-not $objectPaths.ContainsKey($Matches[1])) { $objectPaths[$Matches[1]] = @() }
            $objectPaths[$Matches[1]] += $Matches[3]
        }
    }
    if ($objectPaths.Count -gt 0) {
        $sizes = Invoke-Git @('cat-file', '--batch-check=%(objectname) %(objecttype) %(objectsize)') (($objectPaths.Keys -join "`n") + "`n")
        Assert-GitSuccess $sizes 'Blob-size inspection'
        foreach ($entry in @($sizes.Output -split '\r?\n')) {
            if ($entry -match '^([0-9a-f]+) blob (\d+)$' -and [long]$Matches[2] -gt 100MB) {
                $oversizePaths = $objectPaths[$Matches[1]] -join ', '
                throw "File exceeds GitHub's 100 MiB regular-file limit: $oversizePaths ($($Matches[2]) bytes). Use Git LFS or exclude it; no automatic commit or push was made. Staged files were preserved."
            }
        }
    }

    $diff = Invoke-Git @('diff', '--cached', '--quiet', '--exit-code')
    if ($diff.ExitCode -eq 1) {
        $message = 'Sync project: ' + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')
        $commit = Invoke-Git @('commit', '--quiet', '-m', $message)
        Assert-GitSuccess $commit 'Committing changes'
        $commitSummary = Invoke-Git @('log', '-1', '--format=%h %s')
        Assert-GitSuccess $commitSummary 'Commit confirmation'
        Write-SyncLog ('Committed. ' + $commitSummary.Output)
    } elseif ($diff.ExitCode -eq 0) {
        Write-SyncLog 'No file changes. Checking for commits still awaiting upload.'
    } else {
        Assert-GitSuccess $diff 'Change inspection'
    }

    # Always push: an earlier offline run may have committed but failed to upload.
    $push = Invoke-Git @('-c', 'push.followTags=false', '-c', 'push.recurseSubmodules=no', '-c', 'http.lowSpeedLimit=1', '-c', 'http.lowSpeedTime=60', 'push', '--porcelain', 'origin', "refs/heads/${Branch}:refs/heads/${Branch}")
    Assert-GitSuccess $push 'Uploading commits (local commits are retained; network errors retry next run; remote divergence requires manual resolution)'
    Write-SyncLog ('Upload completed. ' + $push.Output + ' ' + $push.ErrorOutput)
    exit 0
} catch {
    Write-SyncLog $_.Exception.Message 'ERROR'
    exit 1
} finally {
    if ($null -ne $lockHandle) { $lockHandle.Dispose() }
}
