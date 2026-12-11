# SGAA workspace layout

Owner: `WORKSPACE.md` defines the policy; this file holds the path map and the
ownership/synchronization facts. The migration contract is
`docs/specs/OPS-WORKSPACE-01-permanent-workspace-consolidation.md`.

## Local layout

```text
D:\Projetos\SGAA\
├─ README.md
├─ WORKSPACE.md
├─ repo\                                # Git working tree
├─ ops\
│  ├─ backup\primary\                   # rolling generations
│  ├─ backup\offplatform\               # second copy
│  ├─ backup\preserved\                 # gf1-preserved; KEEP_UNTIL_C14
│  ├─ backup\baseline\                  # cutover baseline
│  ├─ backup\frozen\                    # frozen SQLite; KEEP_UNTIL_C14
│  ├─ backup\prepared\                  # prepared copy; KEEP_UNTIL_C14
│  ├─ ledger\
│  ├─ secrets\prod\                     # five DPAPI files
│  ├─ secrets\reference\                # credentials moved out of OneDrive
│  ├─ scripts\                          # active wrapper and probes
│  ├─ logs\
│  ├─ pg\pg17\                          # bin/lib/share only
│  ├─ venv\mp3_py312_b\                 # rebuilt, not moved
│  ├─ tmp\                              # task TEMP/TMP
│  ├─ worktrees\                        # gf1_v20, gf1_v20_rehearsal, a19, gp1_c04f163, gf1_4087eaf
│  └─ evidence\                         # cutover, review, qualification
└─ restricted\
   ├─ audit-2026-11-29\
   ├─ legacy-db-backups\
   ├─ incident-logs\
   └─ custody\
```

## OneDrive layout

```text
D:\OneDrive\Programação\Informações específicas - apps\SGAA\
├─ README.md
├─ reference\backlog\
├─ reference\institutional\
├─ reference\agent-memory\
├─ archive\review\
├─ archive\cutover\
├─ archive\legacy-repo-2026-08-23\
├─ archive\environments\
├─ archive\audit-2026-11-29\            # only after sensitivity clearance
├─ manifests\archive-manifest.csv
├─ manifests\SHA256SUMS.txt
└─ RESTRICTED-POINTER.md
```

## Path map

| Old | New | Class |
|---|---|---|
| `D:\Projetos\SGAA_clean_baseline` | `D:\Projetos\SGAA\repo` | Git |
| `D:\SGAA_wt\*` | `D:\Projetos\SGAA\ops\worktrees\*` | Git worktrees |
| `D:\SGAA_CUSTODY\mp3-cutover\rolling` | `ops\backup\primary` | Active backup |
| `D:\SGAA_CUTOVER\rolling-off` | `ops\backup\offplatform` | Active backup |
| `D:\SGAA_CUSTODY\mp3-cutover\gf1-preserved` | `ops\backup\preserved` | KEEP_UNTIL_C14 |
| `D:\SGAA_CUSTODY\mp3-cutover\baseline` | `ops\backup\baseline` | Custody |
| `D:\SGAA_CUSTODY\mp3-cutover\frozen` | `ops\backup\frozen` | KEEP_UNTIL_C14 |
| `D:\SGAA_CUSTODY\mp3-cutover\prepared` | `ops\backup\prepared` | KEEP_UNTIL_C14 |
| `D:\SGAA_CUTOVER\ledger` | `ops\ledger` | Ledger |
| `D:\SGAA_CUTOVER\secrets` | `ops\secrets\prod` | Restricted |
| `D:\SGAA_CUTOVER\daily_governed_backup.ps1` | `ops\scripts\daily_governed_backup.ps1` | Active wrapper |
| `D:\SGAA_CUTOVER\drive_read_key_probe.py` | `ops\scripts\drive_read_key_probe.py` | Active probe |
| `D:\SGAA_CUTOVER\gf1_4fc8222\storage_key_probe.py` | `ops\scripts\storage_key_probe.py` | Active probe |
| `D:\SGAA_PG\pg17_extract\pgsql` | `ops\pg\pg17` | Toolchain |
| `D:\SGAA_venv\mp3_py312_b` | `ops\venv\mp3_py312_b` | Reproducible; rebuild |
| `D:\SGAA_tmp` | `ops\tmp` | TEMP |
| `D:\SGAA_CUSTODY\mp3-cutover\c10`, `c12`, `historical_dates_20261020` | `ops\evidence\custody` | Evidence |
| `D:\SGAA_REVIEW` core zips/reports/candidate source | `ops\evidence\review` | Evidence |
| `D:\SGAA_REVIEW\...v2\.review\pgdata` | `ops\evidence\review\protected-pgdata` | KEEP_UNTIL_C14 |
| `D:\SGAA_CUTOVER\prec14-drill`, current GF1 records | `ops\evidence\cutover` | Evidence |
| `D:\SGAA_tmp` qualification evidence | `ops\evidence\qualification` | Evidence |
| Review expanded packets/A20 clones | OneDrive `archive\review` | Historical archive |
| Old cutover audited exports | OneDrive `archive\cutover` | Historical archive |
| `D:\SGAA_CUSTODY\workspace-reconciliation*` | `restricted\custody` | Restricted |
| `D:\SGAA_CUSTODY\onedrive-conflict-recovery` | `ops\evidence\custody` | Evidence |
| `D:\SGAA_tmp` incident logs | `restricted\incident-logs` | Restricted |
| `D:\AUDITORIA-STORAGE-20261129` | `restricted\audit-2026-11-29` | Restricted archive |
| OneDrive `Credenciais`, `PASSSB.txt`, `pgpass.conf` | `ops\secrets\reference` or password manager | Restricted |
| OneDrive `SGAA_database_backups` SQLite sets | `restricted\legacy-db-backups` | Restricted |
| OneDrive `SGAA_database_backups\d84a_runtime_venv` | OneDrive `archive\environments` or delete | Reproducible |
| OneDrive `SGAA_clean_baseline - Copia` | OneDrive `archive\legacy-repo-2026-08-23` | Historical archive |
| OneDrive `SGAA_venv_backup_20260823` | OneDrive `archive\environments` | Reproducible |
| OneDrive `SGAA_clean_baseline\Emails automáticos.txt` | OneDrive `reference\institutional` | Reference |
| `Gerenciamento de IAs\Memórias\SGAA` | OneDrive `reference\agent-memory` | Reference |

## Ownership and synchronization

- `repo\`: Git only; no runtime state. The historical rollback/custody files at
  the repository root are the approved exceptions in `WORKSPACE.md`.
- `ops\`: local-only. Backups, ledger, secrets, PG tools, venv, TEMP, worktrees
  and active evidence are never synchronized to OneDrive.
- `restricted\`: local-only ACL-controlled storage for sensitive databases,
  incident logs and custody material.
- OneDrive: reference and non-sensitive historical archives only; no secrets,
  live databases, dumps with personal data or raw incident logs.
- The historical custody destination `D:\programas\SGAA_Historical_Custody`
  named by `docs/refactor/HISTORICAL_DATABASE_SNAPSHOT_CUSTODY.md` is an
  approved exception to the local-root convention and is not modified by layout
  work.

## Migration controls (M1-M6)

- `check_workspace_layout.ps1` fails closed on a missing local, repository or
  OneDrive root.
- `verify_archive_contents.py` verifies SHA-256 manifests and nested ZIPs; an
  unverifiable or encrypted archive blocks containment.
- `verify_custody_acl.ps1` must pass before a sensitive source is removed; broad
  or inherited ACEs fail.
- The pre-move recovery snapshot covers the ledger, both registries and the
  latest complete generation; the moved ledger remains authoritative.
- `ops\migration.lock` is exclusive; the wrapper refuses while it exists, and the
  relocation window is bounded to 90 minutes with a rollback checkpoint.
- Worktrees move whole, including ignored/untracked material; `git worktree
  repair` failure aborts/rolls back rather than re-adding an incomplete worktree.
- `workspace_migration_plan.py` enforces non-overlapping rules and per-file
  SHA-256 verification before source cleanup.

## Migration status

`OPS-WORKSPACE-01` is the R3 migration contract. C14 remains open until
`2026-12-31T13:01:14Z`; disposal/retention of `preserved`, `frozen`, `prepared`,
`baseline`, `protected-pgdata`, `gf1_4087eaf` and C14/MP-4 evidence is deferred
and is not a prerequisite for this phase.
