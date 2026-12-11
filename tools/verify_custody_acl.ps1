#Requires -Version 5.1
<#
  Read-only custody ACL verifier for OPS-WORKSPACE-01.

  It fails closed when the target:
    - does not exist;
    - still inherits ACEs;
    - grants Allow access to Everyone, Users, Authenticated Users, Interactive,
      Anonymous or Guests.

  The allowed local custody principals are the owner, SYSTEM, Administrators and
  narrowly scoped explicit users/groups. The verifier does not change an ACL.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Path
)

$ErrorActionPreference = 'Stop'
$failures = New-Object System.Collections.Generic.List[string]

if (-not (Test-Path -LiteralPath $Path)) {
    Write-Output "CUSTODY_ACL_FAIL: missing path: $Path"
    exit 1
}

$item = Get-Item -LiteralPath $Path -Force
$acl = Get-Acl -LiteralPath $Path

if (-not $acl.AreAccessRulesProtected) {
    $failures.Add("inheritance is enabled")
}

$broadSids = @(
    'S-1-1-0',        # Everyone
    'S-1-5-32-545',   # BUILTIN\Users
    'S-1-5-11',       # Authenticated Users
    'S-1-5-4',        # Interactive
    'S-1-5-7',        # Anonymous
    'S-1-5-32-546'    # Guests
)

foreach ($ace in $acl.Access) {
    if ($ace.AccessControlType -ne 'Allow') { continue }
    try {
        $sid = $ace.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value
    } catch {
        $failures.Add("unresolvable allow ACE: $($ace.IdentityReference)")
        continue
    }
    if ($broadSids -contains $sid) {
        $failures.Add("broad allow ACE: $($ace.IdentityReference) ($sid)")
    }
}

if ($failures.Count -gt 0) {
    $failures | ForEach-Object { Write-Output "CUSTODY_ACL_FAIL: $_" }
    Write-Output "CUSTODY_ACL_FAIL: $Path"
    exit 1
}

Write-Output "CUSTODY_ACL_OK: $Path"
exit 0
