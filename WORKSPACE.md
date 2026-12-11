# SGAA workspace status

Updated: 2026-12-11.

`OPS-WORKSPACE-01` is **suspended / abandoned** for the R3 operational
migration. The phase was disproportionate to directory consolidation, and no
revision 4 will be prepared. The historical SPEC remains in `docs/specs/`.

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
The canonical `tools/daily_governed_backup.ps1` is restored to its pre-OPS,
deployed-layout bytes.

## Non-operational consolidation only

- `D:\Projetos\SGAA\review\ops-workspace-01` holds the suspended OPS review
  packets and rehearsal artifacts. It is not an operational root.
- The OneDrive SGAA reference root is
  `D:\OneDrive\Programação\Informações específicas - apps\SGAA`.
  Only non-sensitive reference material belongs there.

## Sensitive containment

Credentials, `pgpass`, DPAPI files, live databases, dumps and raw incident logs
must not be added to ordinary OneDrive sync. The existing sensitive material in
OneDrive is pending a separate, minimal, owner-gated containment procedure. This
change does not authorize a purge, credential rotation or database move.

## Deferred

Relocation of the repository, worktrees, backups, ledger, secrets, PostgreSQL
tools, venv and TEMP is deferred until C14/MP-4 clarifies permanent retention.
No migration framework, guard, planner or test infrastructure is retained.
