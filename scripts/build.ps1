<#
.SYNOPSIS
    Builds the standalone Windows 11 executable for GitHub Follower Tracker.

.DESCRIPTION
    Generates deterministic build metadata (_build_info.py), packages the
    application with PyInstaller using the Windows 11 PerMonitorV2 manifest,
    and smoke-tests the produced executable outside the virtual environment.

.PARAMETER Version
    Optional explicit application version override. Defaults to pyproject.toml.

.PARAMETER BuildNumber
    Optional explicit build number override. Defaults to CI env vars or UTC local build tag.

.PARAMETER Clean
    Removes previous build/ and dist/ directories safely before building.

.PARAMETER SkipSmokeTest
    Skips running the post-build metadata verification on the generated executable.

.EXAMPLE
    .\scripts\build.ps1 -Clean
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter()]
    [string]$Version,

    [Parameter()]
    [string]$BuildNumber,

    [Parameter()]
    [switch]$Clean,

    [Parameter()]
    [switch]$SkipSmokeTest
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Invoke-NativeCommand {
    <#
    .SYNOPSIS
        Executes a native CLI command and throws on non-zero exit code.
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,

        [Parameter()]
        [string[]]$ArgumentList = @()
    )

    Write-Verbose ("Running: {0} {1}" -f $FilePath, ($ArgumentList -join ' '))
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) {
        throw ("Command '{0}' failed with exit code {1}." -f $FilePath, $LASTEXITCODE)
    }
}

function Test-ReparsePoint {
    <#
    .SYNOPSIS
        Returns $true when a filesystem path is a junction or symbolic link.
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$LiteralPath
    )

    if (-not (Test-Path -LiteralPath $LiteralPath)) {
        return $false
    }
    $item = Get-Item -LiteralPath $LiteralPath -Force
    return (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0)
}

function Remove-PathSafely {
    <#
    .SYNOPSIS
        Safely deletes a file or directory without traversing reparse points.
    #>
    [CmdletBinding(SupportsShouldProcess = $true)]
    param(
        [Parameter(Mandatory = $true)]
        [string]$LiteralPath
    )

    if (-not (Test-Path -LiteralPath $LiteralPath)) {
        return
    }
    if (Test-ReparsePoint -LiteralPath $LiteralPath) {
        throw ("Refusing to recursively remove reparse point: {0}" -f $LiteralPath)
    }
    if ($PSCmdlet.ShouldProcess($LiteralPath, 'Remove directory')) {
        Remove-Item -LiteralPath $LiteralPath -Recurse -Force
    }
}

$repoRoot = (Resolve-Path -LiteralPath (Join-Path -Path $PSScriptRoot -ChildPath '..')).Path
$buildDir = Join-Path -Path $repoRoot -ChildPath 'build'
$distDir = Join-Path -Path $repoRoot -ChildPath 'dist'
$specPath = Join-Path -Path $repoRoot -ChildPath 'GitHubFollowerTracker.spec'
$generatorScript = Join-Path -Path $PSScriptRoot -ChildPath 'generate_build_info.py'
$buildInfoPath = Join-Path -Path $repoRoot -ChildPath 'src\github_follower_tracker\_build_info.py'
$artifactPath = Join-Path -Path $distDir -ChildPath 'GitHubFollowerTracker.exe'

if (-not (Test-Path -LiteralPath $specPath)) {
    throw ("PyInstaller spec not found: {0}" -f $specPath)
}
if (-not (Test-Path -LiteralPath $generatorScript)) {
    throw ("Build metadata generator not found: {0}" -f $generatorScript)
}

Push-Location -LiteralPath $repoRoot
try {
    if ($Clean) {
        Remove-PathSafely -LiteralPath $buildDir
        Remove-PathSafely -LiteralPath $distDir
    }

    # 1. Generate deterministic _build_info.py
    $genArgs = @('run', $generatorScript, '--output', $buildInfoPath, '--repo-root', $repoRoot)
    if (-not [string]::IsNullOrWhiteSpace($Version)) {
        $genArgs += @('--version', $Version)
    }
    if (-not [string]::IsNullOrWhiteSpace($BuildNumber)) {
        $genArgs += @('--build-number', $BuildNumber)
    }

    if ($PSCmdlet.ShouldProcess($buildInfoPath, 'Generate build metadata')) {
        Write-Information 'Generating build metadata...' -InformationAction Continue
        Invoke-NativeCommand -FilePath 'uv' -ArgumentList $genArgs
    }

    # 2. Build Windows executable via PyInstaller
    $pyInstallerArgs = @(
        'run',
        '--group', 'build',
        'pyinstaller',
        '--noconfirm',
        '--clean',
        $specPath
    )

    if ($PSCmdlet.ShouldProcess($artifactPath, 'Build Windows executable')) {
        Write-Information 'Building GitHubFollowerTracker.exe with PyInstaller...' -InformationAction Continue
        Invoke-NativeCommand -FilePath 'uv' -ArgumentList $pyInstallerArgs
    }

    # 3. Verify executable outside .venv
    $smokePassed = $false
    $embeddedInfo = ''
    if (-not $SkipSmokeTest -and $PSCmdlet.ShouldProcess($artifactPath, 'Smoke-test built executable')) {
        if (-not (Test-Path -LiteralPath $artifactPath)) {
            throw ("Expected build artifact not found: {0}" -f $artifactPath)
        }

        $tempRoot = Join-Path -Path ([System.IO.Path]::GetTempPath()) -ChildPath ("gft_smoke_{0}" -f [guid]::NewGuid().ToString('N'))
        $tempProbeFile = Join-Path -Path $tempRoot -ChildPath 'build_probe.txt'
        $tempLocalAppData = Join-Path -Path $tempRoot -ChildPath 'localappdata'
        $previousLocalAppData = $env:LOCALAPPDATA
        try {
            New-Item -ItemType Directory -Path $tempLocalAppData -Force | Out-Null
            $env:LOCALAPPDATA = $tempLocalAppData

            Write-Information 'Verifying built executable outside .venv...' -InformationAction Continue
            $proc = Start-Process -FilePath $artifactPath -ArgumentList @('--build-info-out', $tempProbeFile) -WorkingDirectory $tempRoot -Wait -PassThru
            if ($proc.ExitCode -ne 0) {
                throw ("Built executable exited with code {0} during smoke test." -f $proc.ExitCode)
            }
            if (-not (Test-Path -LiteralPath $tempProbeFile)) {
                throw 'Built executable did not write build metadata probe output.'
            }
            $embeddedInfo = Get-Content -LiteralPath $tempProbeFile -Raw -Encoding UTF8
            if ($embeddedInfo -notmatch 'Version:\s+\S+' -or $embeddedInfo -notmatch 'Commit:\s+\S+' -or $embeddedInfo -notmatch 'Built \(UTC\):\s+\S+') {
                throw ("Unexpected build metadata output:`n{0}" -f $embeddedInfo)
            }
            $smokePassed = $true
        }
        finally {
            $env:LOCALAPPDATA = $previousLocalAppData
            Remove-PathSafely -LiteralPath $tempRoot
        }
    }

    [PSCustomObject]@{
        ArtifactPath    = $artifactPath
        ArtifactExists  = (Test-Path -LiteralPath $artifactPath)
        SmokeTestPassed = $smokePassed
        BuildInfo       = $embeddedInfo.Trim()
    }
}
finally {
    Pop-Location
}
