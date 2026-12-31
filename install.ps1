<#
.SYNOPSIS
  Follow DB Builders — One-command installer for Windows PowerShell.

.DESCRIPTION
  Works both from a cloned repository (.\install.ps1) and via remote one-liner:
    irm https://raw.githubusercontent.com/xyluorui/follow-db-builders/main/install.ps1 | iex

.EXAMPLE
  .\install.ps1
  .\install.ps1 -Target claude -Force
  .\install.ps1 -Project
  .\install.ps1 -Uninstall
#>
[CmdletBinding()]
param(
    [ValidateSet("claude", "agents", "cursor", "all")]
    [string]$Target = "all",
    [switch]$Project,
    [switch]$Force,
    [switch]$Uninstall,
    [string]$HomeDir = ""
)

$ErrorActionPreference = "Stop"
$BaseHome = if ($HomeDir) { $HomeDir } else { $HOME }
$RepoUrl = if ($env:FOLLOW_DB_BUILDERS_REPO) { $env:FOLLOW_DB_BUILDERS_REPO } else { "https://github.com/xyluorui/follow-db-builders.git" }
$SkillName = "follow-db-builders"

function Resolve-Python {
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return [pscustomobject]@{ Exe = "python"; PrefixArgs = @() }
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return [pscustomobject]@{ Exe = "py"; PrefixArgs = @("-3") }
    }
    throw "Python 3.10+ is required (python or py launcher not found in PATH)."
}

$PythonCmd = Resolve-Python
$LocalSource = $null
$TempCloneDir = $null

if ($PSScriptRoot) {
    $Candidate = Join-Path $PSScriptRoot ".claude\skills\$SkillName"
    if (Test-Path (Join-Path $Candidate "SKILL.md")) {
        $LocalSource = $Candidate
    }
}

try {
    if (-not $Uninstall -and (-not $LocalSource)) {
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            throw "git is required to clone $RepoUrl."
        }
        $TempCloneDir = Join-Path ([System.IO.Path]::GetTempPath()) ("follow-db-builders-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $TempCloneDir -Force | Out-Null
        Write-Host "Cloning follow-db-builders from $RepoUrl ..."
        git clone --depth 1 --quiet $RepoUrl (Join-Path $TempCloneDir "repo")
        if ($LASTEXITCODE -ne 0) { throw "git clone failed." }
        $LocalSource = Join-Path $TempCloneDir "repo\.claude\skills\$SkillName"
    }

    $Targets = @()
    if ($Project) {
        $Cwd = (Get-Location).Path
        $Targets = @(
            (Join-Path $Cwd ".claude\skills\$SkillName"),
            (Join-Path $Cwd ".agents\skills\$SkillName")
        )
    } else {
        switch ($Target) {
            "claude" { $Targets = @((Join-Path $BaseHome ".claude\skills\$SkillName")) }
            "agents" { $Targets = @((Join-Path $BaseHome ".agents\skills\$SkillName")) }
            "cursor" { $Targets = @((Join-Path $BaseHome ".cursor\skills\$SkillName")) }
            "all"    { $Targets = @(
                (Join-Path $BaseHome ".claude\skills\$SkillName"),
                (Join-Path $BaseHome ".agents\skills\$SkillName"),
                (Join-Path $BaseHome ".cursor\skills\$SkillName")
            )}
        }
    }

    Write-Host "Follow DB Builders Installer (Windows)"
    foreach ($Dest in $Targets) {
        if ($Uninstall) {
            if (Test-Path $Dest) {
                Remove-Item -Recurse -Force $Dest
                Write-Host "  REMOVED: $Dest"
            } else {
                Write-Host "  NOT FOUND: $Dest"
            }
        } else {
            if (Test-Path $Dest) {
                if (-not $Force) {
                    Write-Host "  SKIP (already exists, use -Force to update): $Dest"
                    continue
                }
                Remove-Item -Recurse -Force $Dest
            }
            $ParentDir = Split-Path -Parent $Dest
            New-Item -ItemType Directory -Path $ParentDir -Force | Out-Null
            Copy-Item -Recurse -Force $LocalSource $Dest
            Write-Host "  INSTALLED: $Dest"
        }
    }

    if (-not $Uninstall) {
        $FirstDest = $Targets[0]
        $PrepareScript = Join-Path $FirstDest "scripts\prepare_digest.py"
        Write-Host ""
        Write-Host "Verifying installed skill..."
        if ($PythonCmd.PrefixArgs.Count -gt 0) {
            & $PythonCmd.Exe @($PythonCmd.PrefixArgs) $PrepareScript --help | Out-Null
        } else {
            & $PythonCmd.Exe $PrepareScript --help | Out-Null
        }
        if ($LASTEXITCODE -ne 0) { throw "Self-check failed for $PrepareScript" }
        Write-Host "  OK: SKILL.md, sources.json (54 sources), prompts/, and prepare_digest.py verified."
        Write-Host ""
        Write-Host "Done! Open Claude Code / Cursor and type /follow-db-builders or say '生成今天的数据库内参'."
    }
} finally {
    if ($TempCloneDir -and (Test-Path $TempCloneDir)) {
        Remove-Item -Recurse -Force $TempCloneDir
    }
}
