[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$Root = '',
    [string]$TaskName = '',
    [string]$ExpectedOrigin = 'https://github.com/kuukihitori-svg/cross-cultural-animation.git',
    [string]$Branch = 'main',
    [string]$GitPath = 'C:\Users\24985\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\git\cmd\git.exe'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = (Resolve-Path -LiteralPath $Root).ProviderPath
$Root = [System.IO.Path]::GetFullPath($Root).TrimEnd('\', '/')
$syncScript = Join-Path $Root 'tools\sync-github.ps1'
if (-not (Test-Path -LiteralPath $syncScript -PathType Leaf)) { throw "Sync script is missing: $syncScript" }
if (-not (Test-Path -LiteralPath $GitPath -PathType Leaf)) {
    $gitCommand = Get-Command git.exe -ErrorAction SilentlyContinue
    if (-not $gitCommand) { throw 'Git was not found. Supply -GitPath with an installed git.exe path.' }
    $GitPath = $gitCommand.Source
}

if (-not $TaskName) {
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = $hasher.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Root.ToLowerInvariant()))
        $suffix = ([BitConverter]::ToString($hash) -replace '-', '').Substring(0, 8).ToLowerInvariant()
        $TaskName = 'GitHubSync-cross-cultural-animation-' + $suffix
    } finally { $hasher.Dispose() }
}

function Quote-TaskArgument {
    param([string]$Value)
    if ($Value.Contains('"') -or $Value.EndsWith('\')) { throw 'Task arguments must not contain double quotes or end in a backslash.' }
    return '"' + $Value + '"'
}

$powerShellPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File ' + (Quote-TaskArgument $syncScript) +
    ' -Root ' + (Quote-TaskArgument $Root) + ' -ExpectedOrigin ' + (Quote-TaskArgument $ExpectedOrigin) +
    ' -Branch ' + (Quote-TaskArgument $Branch) + ' -GitPath ' + (Quote-TaskArgument $GitPath)
$currentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
Write-Host "Task name: $TaskName"
Write-Host "Project: $Root"
Write-Host "Account: $currentUser (logged-on user, standard privileges)"
Write-Host 'Schedule: every minute, plus a run at user logon. No password is stored.'
Write-Host "Program: $powerShellPath"
Write-Host "Arguments: $arguments"
if ($PSCmdlet.ShouldProcess($TaskName, 'Register or replace the GitHub automatic sync task')) {
    $action = New-ScheduledTaskAction -Execute $powerShellPath -Argument $arguments -WorkingDirectory $Root
    # Omitting RepetitionDuration makes the minute trigger repeat indefinitely.
    $minuteTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
    $logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
    $principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -Hidden -MultipleInstances IgnoreNew -StartWhenAvailable `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    $definition = New-ScheduledTask -Action $action -Trigger @($minuteTrigger, $logonTrigger) -Principal $principal `
        -Settings $settings -Description ('Upload local changes in ' + $Root + ' to the private GitHub repository every minute while this user is logged on.')
    Register-ScheduledTask -TaskName $TaskName -InputObject $definition -Force | Out-Null
    Write-Host 'Automatic sync task registered.'
}
