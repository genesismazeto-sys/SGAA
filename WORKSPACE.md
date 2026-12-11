# SGAA workspace status

Updated: 2026-12-11.

`OPS-WORKSPACE-01` is **CLOSED**. The R3 operational migration was abandoned as
disproportionate to directory consolidation, and no revision 4 will be prepared.
The historical SPEC remains in `docs/specs/`. The separate SEC-1 containment
approved by the owner was completed on 2026-12-11.

## Current operational paths - do not relocate

The scheduled backup and its recovery chain remain in their existing paths:

- repository: `D:\Projetos\SGAA_clean_baseline`
- task wrapper and ledger: `D:\SGAA_CUTOVER`
- custody and rolling generations: `D:\SGAA_CUSTODY`
- off-platform copy: `D:\SGAA_CUTOVER\rolling-off`
- PostgreSQL tools: `D:\SGAA_PG\pg17_extract\pgsql`
- interpreter: `D:\SGAA_venv\mp3_py312_b`
- task TEMP: `D:\SGAA_tmp`
- worktrees: `D:\SGAA_wt`

Do not move, rename or reconfigure these while C14/MP-4 retention is unresolved.
The canonical `tools/daily_governed_backup.ps1` remains at its pre-OPS,
deployed-layout bytes. No governed run was started, rotated or restored by the
containment work.

## Non-operational consolidation

- `D:\Projetos\SGAA\review\ops-workspace-01` holds the closed OPS review packets,
  rehearsal artifacts and the value-free SEC-1 close-out summary. It is not an
  operational root.
- The OneDrive SGAA reference root is
  `D:\OneDrive\Programação\Informações específicas - apps\SGAA`.
  It now contains only non-sensitive reference and archive material. Its
  `RESTRICTED-POINTER.md` names the local restricted custody without exposing
  credential values.

## Sensitive containment

SEC-1 containment completed 2026-12-11. The misplaced OneDrive credentials and
legacy SQLite backup sets were copied to local ACL-restricted custody, verified
by SHA-256 and effective ACL, and only then removed from OneDrive. The detailed
per-file manifest and report are local-only:

`D:\Projetos\SGAA\restricted\containment-2026-12-11`

Residual cloud exposure remains possible in OneDrive version history, the
provider recycle bin, provider backups and other synchronized devices. No cloud
purge, permanent deletion, provider operation or credential rotation was
performed; those require a separate owner decision.

## Deferred

Relocation of the repository, worktrees, backups, ledger, secrets, PostgreSQL
tools, venv and TEMP remains deferred until C14/MP-4 clarifies permanent
retention. No migration framework, guard, planner or test infrastructure is
retained.
