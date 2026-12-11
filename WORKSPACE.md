# SGAA workspace contract

This file is the single entry point for the permanent SGAA workspace. It is
versioned with the repository; the detailed old-to-new path map is
[`docs/WORKSPACE_LAYOUT.md`](docs/WORKSPACE_LAYOUT.md).

## Permanent roots

| Purpose | Root |
|---|---|
| Local operational workspace | `D:\Projetos\SGAA` |
| Git repository | `D:\Projetos\SGAA\repo` |
| Active operations (backups, ledger, secrets, PG, venv, TEMP, worktrees, evidence) | `D:\Projetos\SGAA\ops` |
| Local restricted archive | `D:\Projetos\SGAA\restricted` |
| Non-sensitive reference/archive | `D:\OneDrive\Programação\Informações específicas - apps\SGAA` |

No `D:\SGAA_*` directory is part of the permanent layout. The only approved
historical custody exception outside the workspace is the destination named by
`docs/refactor/HISTORICAL_DATABASE_SNAPSHOT_CUSTODY.md`
(`D:\programas\SGAA_Historical_Custody`), plus the approved exceptions listed
below.

## Rules

- The repository holds application source, tests, versioned operator tools and
  canonical documentation only. Runtime state does not belong in `repo\`.
- Active backups, the ledger, DPAPI secrets (`ops\secrets\prod`), PG tools, the
  venv, TEMP and worktrees live under `ops\` and stay local.
- `restricted\` holds legacy databases, incident logs and custody material. It
  is ACL-controlled and never synchronized to OneDrive.
- OneDrive holds non-sensitive reference and historical archives only. It must
  contain no credential, `pgpass`, `.env`, DPAPI file, live database, WAL/SHM,
  dump containing personal data or raw incident log.
- The ledger is append-only. No migration step restores an older ledger over
  newer committed entries.
- Backup rotation, retention, the C14 window and MP-4 disposition are unchanged
  by workspace work.
- No force-push, rebase or history rewrite.

## Approved exceptions

The following existing assets are approved local exceptions until their
governed disposition:

- `database.db`, `database.db-shm`, `database.db-wal` at the repository root:
  the frozen SQLite rollback asset until C14.
- `database.pre-*` at the repository root: the fourteen historical custody sets
  whose retention is indefinite under
  `docs/refactor/HISTORICAL_DATABASE_SNAPSHOT_CUSTODY.md`.
- `.env` at the repository root: local development configuration; it must stay
  untracked and must never be copied to OneDrive.
- `tests/visual/` and other retained evidence named by a closed SPEC.

These exceptions do not authorize new runtime files in `repo\`.

## Layout check

Run before landing a workspace-affecting change:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\check_workspace_layout.ps1
```

It fails closed on a missing local, repository or OneDrive root, a `D:\SGAA_*`
directory, a runtime directory inside `repo\`, or a sensitive file under the
OneDrive SGAA root. It treats the historical custody destination as an approved
exception.

Containment/archive verification:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools\verify_custody_acl.ps1 -Path <custody-path>
python tools\verify_archive_contents.py --root <archive-root> --manifest <SHA256SUMS> --require-complete
```

Non-overlapping migration plan and per-file custody proof:

```powershell
python tools\workspace_migration_plan.py plan --rules <rules.json> --output <manifest.csv> --coverage-root <source-root>
python tools\workspace_migration_plan.py verify --manifest <manifest.csv> --require-source
```

While `ops\migration.lock` exists, the daily wrapper refuses to start; the lock
is the exclusive operational-custody signal for a relocation window.

## Active phase

`OPS-WORKSPACE-01` is the R3 phase that establishes this layout. Its SPEC is
`docs/specs/OPS-WORKSPACE-01-permanent-workspace-consolidation.md`. The C14
window remains open until `2026-12-31T13:01:14Z`; C14/MP-4 disposal is outside
the phase.
