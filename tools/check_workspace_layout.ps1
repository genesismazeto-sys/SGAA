#Requires -Version 5.1
<#
  Read-only workspace layout guard for OPS-WORKSPACE-01.

  It fails when:
    - a SGAA* directory exists directly under -Root;
    - a runtime directory (ops, secrets, evidence, worktrees, tmp, .venv, venv)
      exists inside -RepoRoot;
    - .env is tracked by Git in -RepoRoot;
    - a sensitive file exists under -OneDriveRoot.

  The historical database custody destination is intentionally outside the
  scanned roots and is an approved exception. No file is changed.
#>
[CmdletBinding()]
param(
    [string]$Root = 'D:\',
    [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$OneDriveRoot = ''
)

$ErrorActionPreference = 'Stop'
$violations = New-Object System.Collections.Generic.List[string]

# 1. No SGAA* directories directly under the local root.
Get-ChildItem -LiteralPath $Root -Directory -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -match '^SGAA' } |
    ForEach-Object { $violations.Add("scattered SGAA root: $($_.FullName)") }

# 2. Runtime directories must not live inside the Git repository.
foreach ($name in @('ops', 'secrets', 'evidence', 'worktrees', 'tmp', '.venv', 'venv')) {
    $path = Join-Path $RepoRoot $name
    if (Test-Path -LiteralPath $path) {
        $violations.Add("runtime directory in repo: $path")
    }
}

# 3. A local .env must never be tracked.
if (Test-Path -LiteralPath (Join-Path $RepoRoot '.git')) {
    $trackedEnv = & git -C $RepoRoot ls-files -- .env 2>$null
    if ($trackedEnv) {
        $violations.Add("tracked .env in repo: $RepoRoot\.env")
    }
}

# 4. OneDrive SGAA root: no secrets, databases, dumps or raw credentials.
if (-not $PSBoundParameters.ContainsKey('OneDriveRoot') -or [string]::IsNullOrWhiteSpace($OneDriveRoot)) {
    $base = if ($env:OneDrive) { $env:OneDrive } else { Join-Path $env:USERPROFILE 'OneDrive' }
    if (Test-Path -LiteralPath $base) {
        $programacao = Get-ChildItem -LiteralPath $base -Directory -Force -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -like 'Programa*' } | Select-Object -First 1
        if ($programacao) {
            $apps = Get-ChildItem -LiteralPath $programacao.FullName -Directory -Force -ErrorAction SilentlyContinue |
                Where-Object { $_.Name -like 'Informa*' } | Select-Object -First 1
            if ($apps) { $OneDriveRoot = Join-Path $apps.FullName 'SGAA' }
        }
    }
}
if (-not [string]::IsNullOrWhiteSpace($OneDriveRoot) -and (Test-Path -LiteralPath $OneDriveRoot)) {
    $forbidden = '(?i)(^\.env|\.db$|\.db-wal$|\.db-shm$|\.dump$|\.dpapi$|^pgpass|^PASSSB|client_secret)'
    Get-ChildItem -LiteralPath $OneDriveRoot -Recurse -Force -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match $forbidden } |
        ForEach-Object { $violations.Add("sensitive file in OneDrive: $($_.FullName)") }
}

if ($violations.Count -gt 0) {
    $violations | ForEach-Object { Write-Output "VIOLATION: $_" }
    exit 1
}

Write-Output 'WORKSPACE_LAYOUT_OK'
exit 0
