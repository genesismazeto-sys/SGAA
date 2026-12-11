# SPEC OPS-WORKSPACE-01 - Permanent SGAA workspace consolidation

Status: ABANDONED 2026-12-11.
Reason: owner suspended the R3 operational migration; the phase became disproportionate to directory consolidation.
Disposition: no revision 4; operational paths remain unchanged; only non-sensitive reference/archive organization continues.
Charter: "PHASE CHARTER - SGAA Permanent Workspace Consolidation. Consolidate all SGAA-related local
infrastructure under `D:\Projetos\SGAA`, with the Git repository at `repo\`, and organize non-sensitive
reference/archive material under `D:\OneDrive\Programação\Informações específicas - apps\SGAA`. Includes
security containment of misplaced sensitive files, reference/archive consolidation, relocation of
operational dependencies, repository and worktrees, and permanent workspace conventions. No unnecessary
SGAA directories remain scattered across `D:\`; canonical versioned tools stay in the repository; runtime
dependencies and operational artifacts stay outside it; cloud archives require verified non-sensitive
content; relocation preserves ledger identity, backup cadence, custody, historical evidence, Git history
and recovery capabilities; one authoritative ledger and backup registry survive the migration; old
operational dependencies remain until the relocated environment proves a complete governed backup cycle;
the permanent layout is documented and fragile dependencies on historical release directories are
eliminated. Excludes application feature changes, production deployment, backup retention changes,
credential rotation without owner authorization, and C14/MP-4 asset disposal. Risk floor R3. Publication:
FF push of applicable versioned tools and canonical documentation to the development branch; PROD
deployment HOLD."
Risk tier: R3 (operational migration, security-sensitive containment, credential relocation, scheduled-task
cutover). Independently bounded reference organization may use R1/R2 review; the phase tier remains R3.

## 1. Outcome

- One local SGAA root, `D:\Projetos\SGAA`, contains the Git repository, active operational dependencies,
  active evidence and restricted local archives; no `D:\SGAA_*` directory remains.
- One non-sensitive OneDrive root, `...\Informações específicas - apps\SGAA`, contains organized reference
  material, manifests and historical archives; it contains no credentials, live databases, dumps, DPAPI
  files, `.env`, `pgpass` or raw incident logs.
- The scheduled governed backup runs from the consolidated root with the same cadence, the same ledger
  identity and the same three-primary/three-off-platform generation posture.
- The Git repository retains its history, branches, remotes and six expected worktrees; no commit is lost
  and no force/rebase is used.
- Misplaced credentials and legacy SQLite databases leave ordinary OneDrive synchronization; restricted
  material is local ACL-controlled or encrypted external media.
- `WORKSPACE.md`, `docs/WORKSPACE_LAYOUT.md` and `tools/check_workspace_layout.ps1` make the layout and its
  boundaries explicit and detectable.
- The operator can resume after the migration from the new paths using the same governed runbook; the old
  layout is not required.

## 2. Current facts

Inventory reused from the completed 2026-12-11 audit and execution report; no re-audit is performed here.
The eight local roots now total 2,143.76 MB.

- Repository: `D:\Projetos\SGAA_clean_baseline`, 67.78 MB, branch `refactor/design-system-foundation`,
  HEAD `0b9c8ff`, four untracked review dirs, six worktrees.
- Active backups: `rolling` 138.37 MB, `rolling-off` 117.54 MB, `gf1-preserved` 84.36 MB,
  baseline/frozen/prepared 2.60 MB; three primary + three off-platform generations.
- Ledger/secrets/wrapper: `D:\SGAA_CUTOVER\ledger` (324 entries, C13, chain OK), five DPAPI files,
  and a wrapper with 13 hardcoded `D:\` paths.
- PG17 runtime: 134.63 MB, `pg_dump`/`pg_restore` 17.11. `pg15` 197.61 MB is ACL-blocked.
- Active venv: 289.60 MB, Python 3.12.10, path-sensitive. TEMP root: 351.77 MB.
- Review: 566.98 MB (core 79.75, archive 415.62, protected `pgdata` 71.62).
- Worktrees: 118.83 MB: `gf1_v20`, `gf1_v20_rehearsal`, `a19`, `gp1_c04f163`, `gf1_4087eaf`.
- Restricted: `AUDITORIA-STORAGE-20261129` 3,496.62 MB, 189,182 files, 285 DB-like files.
- OneDrive: the SGAA target contains a Google OAuth client secret JSON, `PASSSB.txt`, `pgpass.conf`;
  `SGAA_database_backups` has five SQLite sets plus a 109.86 MB venv; `SGAA_clean_baseline - Copia`
  is 147.62 MB and not a valid Git repository; `SGAA_venv_backup_20260823` is 4.06 MB; two memory
  notes live under `Gerenciamento de IAs\Memórias\SGAA`.

Active task facts (read-only, 2026-12-11):

- Task `\SGAA daily governed backup`, daily 20:00, last result 0; next run 2026-12-11 20:00.
- Action: `D:\SGAA_CUTOVER\daily_governed_backup.ps1`; working directory `D:\SGAA_wt\gf1_v20`.
- Interpreter: `D:\SGAA_venv\mp3_py312_b\Scripts\python.exe`.
- PG bin: `D:\SGAA_PG\pg17_extract\pgsql\bin`; ledger: `D:\SGAA_CUTOVER\ledger`; secrets:
  `D:\SGAA_CUTOVER\secrets`; TEMP: `D:\SGAA_tmp`.
- Ledger: C13, 324 entries, chain OK, four historical breaches with none open, `clean_since`
  `2026-12-01T13:01:14Z`; C14 window ends `2026-12-31T13:01:14Z`; MP-4 blocked.
- Backup ledger entries and manifests contain no absolute path values; `cutover_ledger.py` and
  `ops_backup.py` contain no hardcoded `D:\` paths. `daily_governed_backup.ps1` is the only hardcoded
  path layer.
- The active wrapper depends on `D:\SGAA_CUTOVER\gf1_4fc8222\storage_key_probe.py`, a historical
  promotion directory. That probe must be extracted before the directory is archived.
- OneDrive currently holds live credentials and live-format SQLite databases in ordinary synchronization;
  this is a security contradiction with the charter and is resolved first.

## 3. Target design

### 3.1 Local workspace

```text
D:\Projetos\SGAA\
├─ README.md
├─ WORKSPACE.md
├─ repo\                                # Git only: app, services, static, templates, tests, tools, docs
├─ ops\                                 # local-only; never OneDrive
│  ├─ backup\primary\                   # rolling generations
│  ├─ backup\offplatform\               # second copy
│  ├─ backup\preserved\                 # gf1-preserved; KEEP_UNTIL_C14
│  ├─ backup\baseline\                  # cutover baseline
│  ├─ backup\frozen\                    # frozen SQLite source; KEEP_UNTIL_C14
│  ├─ backup\prepared\                  # prepared copy; KEEP_UNTIL_C14
│  ├─ ledger\
│  ├─ secrets\prod\                     # five DPAPI files
│  ├─ secrets\reference\                # credentials moved out of OneDrive
│  ├─ scripts\                          # active wrapper and probes
│  ├─ logs\
│  ├─ pg\pg17\                          # bin/lib/share only
│  ├─ venv\mp3_py312_b\                 # rebuilt, not moved
│  ├─ tmp\                              # task TEMP/TMP
│  ├─ worktrees\                        # five expected worktrees
│  └─ evidence\                         # cutover, review, qualification
└─ restricted\                          # ACL-restricted, local-only
   ├─ audit-2026-11-29\
   ├─ legacy-db-backups\
   ├─ incident-logs\
   └─ custody\
```

`repo\` is the only Git working tree. `ops\` and `restricted\` are not versioned, not synchronized to
OneDrive, and not part of any deployment export.

### 3.2 OneDrive reference/archive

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
├─ archive\audit-2026-11-29\            # only after sensitivity clearance; otherwise pointer
├─ manifests\archive-manifest.csv
├─ manifests\SHA256SUMS.txt
└─ RESTRICTED-POINTER.md
```

`RESTRICTED-POINTER.md` names the local restricted archive location without naming credentials. The
OneDrive root must pass a leak audit before any archive is copied there.

### 3.3 Path mapping

| Current | Final | Class | Timing |
|---|---|---|---|
| `D:\Projetos\SGAA_clean_baseline` | `D:\Projetos\SGAA\repo` | Git repository | Migration window |
| `D:\SGAA_wt\gf1_v20` | `ops\worktrees\gf1_v20` | Active task worktree | Migration window |
| `D:\SGAA_wt\gf1_v20_rehearsal` | `ops\worktrees\gf1_v20_rehearsal` | Rehearsal | Migration window |
| `D:\SGAA_wt\a19` | `ops\worktrees\a19` | Local branch | Migration window |
| `D:\SGAA_wt\gp1_c04f163` | `ops\worktrees\gp1_c04f163` | Local branch | Migration window |
| `D:\SGAA_wt\gf1_4087eaf` | `ops\worktrees\gf1_4087eaf` | KEEP_UNTIL_C14 | Migration window |
| `D:\SGAA_CUSTODY\mp3-cutover\rolling` | `ops\backup\primary` | Active backup | Migration window |
| `D:\SGAA_CUTOVER\rolling-off` | `ops\backup\offplatform` | Active backup | Migration window |
| `D:\SGAA_CUSTODY\mp3-cutover\gf1-preserved` | `ops\backup\preserved` | KEEP_UNTIL_C14 | Migration window; dispose after C14 |
| `D:\SGAA_CUSTODY\mp3-cutover\baseline` | `ops\backup\baseline` | Custody | Migration window |
| `D:\SGAA_CUSTODY\mp3-cutover\frozen` | `ops\backup\frozen` | KEEP_UNTIL_C14 | Migration window |
| `D:\SGAA_CUSTODY\mp3-cutover\prepared` | `ops\backup\prepared` | KEEP_UNTIL_C14 | Migration window |
| `D:\SGAA_CUTOVER\ledger` | `ops\ledger` | Ledger | Migration window |
| `D:\SGAA_CUTOVER\secrets` | `ops\secrets\prod` | Restricted | Migration window |
| `D:\SGAA_CUTOVER\daily_governed_backup.ps1` | `ops\scripts\daily_governed_backup.ps1` | Active wrapper | Migration window |
| `D:\SGAA_CUTOVER\drive_read_key_probe.py` | `ops\scripts\drive_read_key_probe.py` | Active probe | Migration window |
| `D:\SGAA_CUTOVER\gf1_4fc8222\storage_key_probe.py` | `ops\scripts\storage_key_probe.py` | Active probe | Migration window; extract before archive |
| `D:\SGAA_PG\pg17_extract\pgsql` | `ops\pg\pg17` | Toolchain | Migration window |
| `D:\SGAA_venv\mp3_py312_b` | `ops\venv\mp3_py312_b` | Reproducible | Rebuild in migration window; do not move |
| `D:\SGAA_tmp` | `ops\tmp` | TEMP | Migration window |
| `D:\SGAA_CUSTODY\mp3-cutover\c10`, `c12`, `historical_dates_20261020` | `ops\evidence\custody` | Evidence | Migration window |
| `D:\SGAA_REVIEW` core zips/reports/candidate source | `ops\evidence\review` | Evidence | Migration window |
| `D:\SGAA_REVIEW\...v2\.review\pgdata` | `ops\evidence\review\protected-pgdata` | KEEP_UNTIL_C14 | Migration window; decide after C14 |
| `D:\SGAA_CUTOVER\prec14-drill`, current GF1 records | `ops\evidence\cutover` | Evidence | Migration window |
| `D:\SGAA_tmp\gf1q_e314a24`, `admin_files01`, `admin_files_feedback`, `review_af01`, `ui_b50` screenshots, `hotfix_upload` evidence | `ops\evidence\qualification` | Evidence | Migration window |
| `D:\SGAA_REVIEW` expanded packets/A20 clones | `...\SGAA\archive\review` | Historical archive | Now |
| `D:\SGAA_CUTOVER` old audited exports | `...\SGAA\archive\cutover` | Historical archive | Now |
| `D:\SGAA_CUSTODY\workspace-reconciliation*` | `restricted\custody` | Restricted | Now |
| `D:\SGAA_tmp\hotfix_upload_followup` logs, `prod_*.jsonl`, `gf1_console.txt` | `restricted\incident-logs` | Restricted | Now |
| `D:\AUDITORIA-STORAGE-20261129` | `restricted\audit-2026-11-29` | Restricted archive | Now; external only if encrypted |
| `...\SGAA\Credenciais`, `PASSSB.txt`, `pgpass.conf` | `ops\secrets\reference` or password manager | Restricted | Now |
| `...\SGAA_database_backups` SQLite sets | `restricted\legacy-db-backups` | Restricted | Now |
| `...\SGAA_database_backups\d84a_runtime_venv` | `...\SGAA\archive\environments` or delete | Reproducible | Now |
| `...\SGAA_clean_baseline - Copia` | `...\SGAA\archive\legacy-repo-2026-08-23` | Historical archive | Now, code-only verification |
| `...\SGAA_venv_backup_20260823` | `...\SGAA\archive\environments` | Reproducible | Now |
| `...\SGAA_clean_baseline\Emails automáticos.txt` | `...\SGAA\reference\institutional` | Reference | Now |
| `...\Gerenciamento de IAs\Memórias\SGAA` | `...\SGAA\reference\agent-memory` | Reference | Now |
| `D:\SGAA_PG\pg15` | delete after ACL correction | Obsolete duplicate | Owner gate G3 |
| `D:\SGAA_PG\data15` | delete | Empty | Migration window |

### 3.4 Runtime path resolution

`tools/daily_governed_backup.ps1` becomes location-relative. The installed copy lives at
`ops\scripts\daily_governed_backup.ps1`; its root is two levels above `$PSScriptRoot`:

```powershell
$Root     = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Wt       = Join-Path $Root 'ops\worktrees\gf1_v20'
$Py       = Join-Path $Root 'ops\venv\mp3_py312_b\Scripts\python.exe'
$Ledger   = Join-Path $Root 'ops\ledger'
$Log      = Join-Path $Root 'ops\logs\daily_governed_backup.log'
$RollRoot = Join-Path $Root 'ops\backup\primary'
$RollOff  = Join-Path $Root 'ops\backup\offplatform'
$PgBin    = Join-Path $Root 'ops\pg\pg17\bin'
$Secrets  = Join-Path $Root 'ops\secrets\prod'
$Tmp      = Join-Path $Root 'ops\tmp'
```

The task action and working directory are updated once, after the new tree is verified. No scheduled task
runs during the move.

### 3.5 Virtual environment

The active venv is not moved. Entry-point scripts embed absolute paths, and the environment is
reproducible. A new venv is created at `ops\venv\mp3_py312_b` from the existing pinned requirements and
`pip freeze`; the package set is compared before the task switch. The old venv remains until the first
complete governed generation succeeds.

### 3.6 Worktrees and Git

The repository and worktrees are moved on the same volume. `git worktree repair` runs from the new repo;
if repair is insufficient, each worktree is re-added at its recorded HEAD/branch. `git worktree list`
must show baseline plus the five expected worktrees. `git fsck --full` must exit 0; branches, remotes and
tags are unchanged. No force, rebase or history rewrite.

### 3.7 Ledger and backup registry

The ledger and backup registries are moved, not recreated. A read-only migration manifest records old/new
paths, sizes and SHA-256. The moved ledger remains the single authoritative ledger. A rollback copy, if
kept, is read-only and must never be restored over a ledger that has advanced; the charter's stale-ledger
prohibition is absolute. The backup registries move with their roots; no generation is regenerated or
rotated during migration.

## 4. Decisions

- D1 - One local root `D:\Projetos\SGAA`; no SGAA directories under `D:\`. Rejected: junctions/symlinks
  from old names (they preserve the scattered layout and hide dependencies).
- D2 - `repo\` is Git-only; `ops\` and `restricted\` are local operational/security areas. Rejected:
  versioning runtime backups, secrets, venvs or evidence in the repository.
- D3 - OneDrive holds non-sensitive reference/archive only. Rejected: cloud sync of live DBs, DPAPI,
  `pgpass`, `.env`, incident logs or a live venv.
- D4 - Active operational migration happens now, in a controlled window, not after C14. The ledger and
  manifests are path-agnostic and the only hardcoded layer is the wrapper. Rejected: deferring all
  consolidation to C14 (the charter forbids unnecessary deferral).
- D5 - One authoritative ledger and registry; no stale restore. Rejected: keeping a second writable
  ledger or restoring an older copy after new generations.
- D6 - Rebuild the venv; do not move it. Rejected: moving path-sensitive console scripts.
- D7 - Repair worktrees first; fallback to re-adding at recorded commits. Rejected: copying `.git`
  directories or force-removing worktrees with changes.
- D8 - The wrapper derives paths from `$PSScriptRoot`; no absolute `D:\` paths. Rejected: a machine-local
  config that can drift or be copied.
- D9 - Security containment precedes archive organization. Rejected: archiving a OneDrive tree that still
  contains credentials and live-format databases.
- D10 - `AUDITORIA-STORAGE-20261129` is a restricted local archive by default; OneDrive receives only a
  manifest/pointer unless the owner clears sensitivity. Rejected: treating 285 DB-like files as
  automatically non-sensitive.
- D11 - `pg15` is deleted only through the elevated owner gate G3; it is not moved into the new tree.
  Rejected: carrying an obsolete duplicate into the permanent layout.

Open decisions (product or architecture): none. The R3 reviewer identity is selected by IAsup; owner gates
are execution gates, not open design decisions.

## 5. Phase invariants

- I1 - One authoritative ledger. No migration step restores an older ledger over newer committed entries.
- I2 - The 24 h target / 36 h hard backup cadence is preserved; no migration overlaps a scheduled run.
- I3 - The three-primary/three-off-platform registry and all generations remain intact; no retention or
  rotation change.
- I4 - Custody, historical evidence and restricted material are byte-identical after relocation.
- I5 - Secrets, live databases, dumps, DPAPI, `.env`, `pgpass` and raw incident logs remain outside
  ordinary OneDrive synchronization.
- I6 - Git history, branches, remotes and worktrees are preserved; no force, rebase or history rewrite.
- I7 - The old operational dependencies remain available until the relocated environment proves one
  complete governed backup cycle.
- I8 - No application route, RBAC, schema, data, deployment or runtime behavior changes.
- I9 - The permanent layout is documented and detectable; no new `D:\SGAA_*` directory is introduced.

Global invariants: `docs/ENGINEERING_STANDARDS.md` and its guards (section 11).

## 6. Scope

- Allowed paths:
  - `docs/specs/OPS-WORKSPACE-01-permanent-workspace-consolidation.md`
  - `docs/specs/README.md`
  - `PROJECT_STATE.md` at close only
  - `WORKSPACE.md` (new)
  - `docs/WORKSPACE_LAYOUT.md` (new)
  - `tools/daily_governed_backup.ps1`
  - `tools/check_workspace_layout.ps1` (new)
  - `tools/verify_archive_contents.py` (new)
  - `tools/verify_custody_acl.ps1` (new)
  - `tools/workspace_migration_plan.py` (new)
  - `tests/test_ops_workspace_01_layout.py` (new)
  - `tests/test_ops_workspace_01_migration_controls.py` (new)
  - `docs/ENGINEERING_STANDARDS.md` owner rows for the new operator tools
  - active operator docs that name old paths, at the points the migration changes them
  - local/OneDrive paths in the mapping above.
- Protected:
  - ledger contents and all committed entries;
  - backup generations, registries and C14-bound assets;
  - DPAPI values;
  - `D:\SGAA_CUSTODY` baseline/frozen/prepared/preserved assets;
  - `D:\SGAA_REVIEW\...v2\.review\pgdata`;
  - application code, schema and deployment descriptors;
  - `D:\AUDITORIA-STORAGE-20261129` contents;
  - all PROD resources and protected branches;
  - historical documents and closed SPECs.
- Planned local refactors: wrapper path resolution; no application refactor.
- Out of scope / deferred:
  - C14/MP-4 asset disposal, retention changes, SQLite retirement;
  - credential rotation;
  - application feature changes;
  - production deployment or promotion;
  - final archive of C14 evidence;
  - deleting `AUDITORIA` or legacy DBs;
  - deleting `pg15` without the elevated gate.

## 7. Data & schema

No application schema change and no data migration. The migration moves filesystem objects only. The
ledger, backup manifests and registries contain no absolute paths; their bytes are preserved. Custody
copies are byte-identical and hash-verified. No SQLite or PostgreSQL database is opened, upgraded or
rewritten. The historical database snapshots in the repository remain untouched.

## 8. Security & RBAC

No route, RBAC or CSRF change. The security-sensitive work is containment:

- Move the OneDrive Google OAuth client secret, `PASSSB.txt` and `pgpass.conf` to
  `ops\secrets\reference` with restrictive ACL, or to the owner's password manager; remove them from
  OneDrive. No rotation is performed. Removing a file from the synced folder does not establish its
  removal from cloud version history, recycle bins or provider backups; the migration report records
  that residual exposure and the owner decision it requires.
- Move the OneDrive SQLite sets to `restricted\legacy-db-backups`; hash before removing the cloud copy.
- Move incident logs to `restricted\incident-logs`; do not print, commit or cloud-sync them.
- Apply ACLs to `ops\secrets`, `ops\backup`, `restricted` and `ops\evidence` so they do not inherit broad
  user access. DPAPI files remain user/machine-bound and local.
- Run a OneDrive leak audit for `.env`, `.db`, `.db-wal`, `.db-shm`, `.dump`, `.dpapi`, `pgpass`, token
  and credential patterns before declaring the archive non-sensitive.
- Inspect nested archives before upload: a packet ZIP, source ZIP or environment ZIP is opened and
  scanned for the same forbidden names; an archive is never cleared merely because its outer extension
  is `.zip`.
- A repository copy or Git bundle is allowed only after its history/objects are scanned for `.env`, DBs,
  dumps and secrets; if the history cannot be cleared, archive a source-only snapshot with no `.git`.
- No student or personal data enters the SPEC, a review packet, a commit, a fixture or a report.

## 9. Compatibility / rollout

### 9.1 Ordering

1. **Security containment (G1).** Credentials, legacy DBs and incident logs leave OneDrive; ACLs applied;
   leak audit passes.
2. **Reference/archive organization (R1/R2).** OneDrive tree, backlog/institutional/agent-memory,
   legacy code copy, venv backup, review/cutover archives; manifests and SHA-256.
3. **Conventions/tooling (R2).** `WORKSPACE.md`, `docs/WORKSPACE_LAYOUT.md`, relative-path wrapper,
   layout check and test.
4. **Operational migration (G2, R3).** Repo, worktrees, backup roots, ledger, secrets, PG17, TEMP and
   venv; task action/workdir update.
5. **Verification/close (R3).** One complete governed generation, ledger/status, Git integrity, archive
   manifests, final layout, `PROJECT_STATE.md`.

### 9.2 Migration window

- After a successful 20:00 governed run; at least 12 hours before the next cadence deadline.
- Task disabled or confirmed idle; no `daily_governed_backup.ps1` process running.
- Same-volume `Move-Item` preserves ACLs and is fast; record a migration manifest before moving.
- Keep a read-only ledger rollback copy and hash; never restore it over a newer ledger.
- Keep the old venv until the first complete generation succeeds.
- Keep old paths/rollback until the new task has produced one generation with result 0 and a new ledger
  entry.

### 9.3 Rollback

- Filesystem: move back using the migration manifest; same-volume moves are reversible.
- Task: restore the prior action/workdir; the old wrapper remains until verification.
- Ledger: only the authoritative moved ledger is used; a rollback copy is disaster-only and never
  overwrites newer entries.
- Worktrees: `git worktree repair`; fallback re-add from recorded HEAD/branch.
- Venv: keep the old venv until the new one proves the cycle.
- `pg15`: if G3 is unavailable, it remains a documented blocker; it does not block the rest of the
  migration.

### 9.4 Publication

- Freeze commit: docs-only, SPEC plus `docs/specs/README.md`.
- Implementation slices: explicit-path staging, conventional commits, FF push to
  `refactor/design-system-foundation`.
- PROD deployment HOLD; no protected branch, tag, release or PR action.
- A remote move, divergence or need for merge/rebase is H10.

## 10. External boundaries / environment permissions

- Local: `D:\Projetos\SGAA`, `D:\OneDrive\Programação\Informações específicas - apps\SGAA`, approved
  external encrypted media for restricted archives. No PROD.
- Owner gates:
  - **G1** - security containment: relocation of credentials/DBs out of OneDrive and ACL application.
  - **G2** - operational cutover: scheduled-task action/workdir, ledger/backups/secrets, one governed
    cycle.
  - **G3** - elevated removal of `D:\SGAA_PG\pg15`.
  - **G4** - post-C14/MP-4 disposal/archive of preserved/frozen/baseline/pgdata/core evidence.
- No credential rotation, provider action, deployment, protected-branch action or retention change.
- Run-owned temp paths under `ops\tmp`; clean after verification.

## 11. Evidence plan

- **T0 - Static/custody.** `git diff --check`; migration manifest with old/new paths, sizes and SHA-256;
  file identity for the ledger and registries; no secret/DB in OneDrive; layout check output.
- **T1 - Direct contract.** `tests/test_ops_workspace_01_layout.py` proves the wrapper has no absolute
  `D:\` paths, resolves the expected relative paths, and the layout check rejects a fake `SGAA_*` root
  and a runtime artifact inside `repo`; it fails on the pre-migration wrapper/layout.
- **T2 - Owner contract.** Full wrapper path resolution and layout-check behavior; the existing wrapper's
  command arguments, exit codes and ledger interaction are unchanged.
- **T3 - Impact set.** `git grep` for old `D:\SGAA_*` paths in active scripts/docs; task definition; all
  six worktrees; active probes. Historical scripts are recorded, not rewritten.
- **T4 - Governance.** The new layout guard/test and `docs/ENGINEERING_STANDARDS.md` owner row are the
  relevant global guard; no full-suite trigger.
- **T5 - Full suite.** Not triggered: no application behavior, route, RBAC, schema, migration dependency
  or test infrastructure change. Collection is reconciled for the added test.
- **E-PG1/E-PG2/E-UI/E-LIVE.** Not applicable; no database/UI/provider behavior. `pg_dump --version`,
  `pg_restore --version` and the governed generation are operational checks, not new DB semantics.
- **R3 review.** IAsup selects GPT-6.2 (High reasoning, independent context). The packet contains this
  frozen SPEC and amendments, the migration mapping, the diff, the value-free evidence index and the open
  questions: security containment, cloud-history exposure, ledger identity, stale-ledger prevention,
  cadence, custody, secrets, Git history and rollback. The R3 PASS must cover both security containment
  and operational cutover before G1 and G2 respectively. Reference organization may use R1/R2 review; it
  is not on the R3 critical path.
- Evidence pointers live outside the repository (`ops\tmp` or the operator evidence directory); no dumps
  in the SPEC or commits.

## 12. Slices

| # | Goal | Paths | Exit evidence | Status |
|---|---|---|---|---|
| 1 | Freeze the SPEC and index it | this SPEC, `docs/specs/README.md` | freeze commit; FF push | PLANNED |
| 2 | Security containment (G1) | OneDrive secrets/DBs/logs; `ops\secrets`, `restricted`; ACLs | leak audit; hashes; ACL proof | PLANNED |
| 3 | Reference/archive organization (R1/R2) | OneDrive tree; legacy code/venv; review/cutover archives | archive manifest; SHA-256 | PLANNED |
| 4 | Conventions and tooling (R2) | `WORKSPACE.md`, `docs/WORKSPACE_LAYOUT.md`, wrapper, layout check/test | T1/T3; self-review | PLANNED |
| 5 | Operational migration (G2, R3) | repo, worktrees, backups, ledger, secrets, PG17, TEMP, venv, task | task idle; migration manifest; one generation; ledger OK; Git fsck | PLANNED |
| 6 | Verification and close (R3) | final tree; active docs; `PROJECT_STATE.md` | AC1-AC9; phase report | PLANNED |

Post-C14/MP-4 disposal is not a slice of this phase; it is deferred by charter.

## 13. Acceptance criteria

- AC1 - OneDrive contains no credential, `pgpass`, `.env`, DPAPI, live `.db`/WAL/SHM, dump or raw
  incident log; local restricted copies are hash-verified and ACL-controlled.
- AC2 - The OneDrive SGAA tree matches the reference/archive design; every archive has a SHA-256
  manifest; nested archives and any Git history/bundle have been inspected and cleared; `AUDITORIA` is
  not in ordinary cloud unless sensitivity is explicitly cleared.
- AC3 - `D:\` contains no `SGAA_*` directory after G3; `D:\Projetos\SGAA` contains the tree in section
  3.1; `pg15` is either removed under G3 or recorded as the only blocker. G3 is independent and does not
  block G1/G2 or the other acceptance criteria.
- AC4 - The scheduled task points to `ops\scripts\daily_governed_backup.ps1` with working directory
  `ops\worktrees\gf1_v20`; the wrapper contains no absolute `D:\` paths and refuses while
  `ops\migration.lock` exists; PG17 and the rebuilt venv work.
- AC5 - One complete governed generation after cutover returns 0, appends one ledger generation, keeps
  chain OK, leaves no unresolved operation and preserves the three-primary/three-off-platform sets.
- AC6 - `git fsck --full` exits 0; six worktrees exist at the new paths; branches/remotes/tags are
  unchanged; local HEAD == origin == `ls-remote` after FF push; ignored and untracked worktree material
  is byte-present after the move and repair.
- AC7 - The ledger is byte-identical to its pre-move manifest immediately after relocation and before
  the first new ledger entry; subsequent verification proves the original ledger prefix is preserved and
  the append-only chain advanced correctly; no stale ledger or registry was restored.
- AC8 - `WORKSPACE.md`, `docs/WORKSPACE_LAYOUT.md` and `tools/check_workspace_layout.ps1` exist; the
  layout check passes on the final tree and fails on a fake `D:\SGAA_*` root and on a runtime artifact in
  `repo`; it treats the historical database custody destination and other binding retention locations as
  approved exceptions, never as violations.
- AC9 - `docs/ENGINEERING_STANDARDS.md` self-audit passes; no application code, route, RBAC, schema,
  deployment descriptor or production setting changed.
- AC10 - The migration report records residual cloud exposure (version history, recycle bins, provider
  backups) for every sensitive object removed from OneDrive and the owner decision it requires; no purge
  or credential rotation was performed without separate authorization.
- AC11 - M1 fail-closed containment/archive verification: the layout guard fails on a missing/unreadable
  local, repository or OneDrive root; the archive verifier rejects missing/mismatched manifests, forbidden
  nested archive members and unverifiable/encrypted archives; no source is removed before the checks pass.
- AC12 - M2 custody: the destination ACL is applied and `tools/verify_custody_acl.ps1` passes before any
  sensitive source is removed; inherited or broad Users/Everyone/Authenticated-Users allow ACEs fail.
- AC13 - M3 recovery: a pre-move snapshot of the authoritative ledger, both registries and the latest
  complete generation is hashed and retained; a partial first generation preserves the authoritative moved
  ledger and recoverable backup files; no general backup-subsystem redesign is introduced.
- AC14 - M4 exclusive custody/window: `ops\migration.lock` is exclusively held; the wrapper refuses while
  it exists; the migration has a bounded 90-minute recovery window and a rollback checkpoint before
  cadence risk.
- AC15 - M5 worktrees: ignored and untracked material is preserved by moving whole worktree directories;
  `git worktree repair` success is required; a repair failure aborts and rolls back rather than re-adding
  an incomplete worktree.
- AC16 - M6 mapping: migration rules are non-overlapping; the planner rejects overlapping sources,
  overlapping/duplicate targets and uncovered files; the verifier rejects missing, size-mismatched or
  hash-mismatched targets; source cleanup occurs only after every row verifies.
- AC17 - G3 independence: inability to remove `pg15` does not block G1/G2 or any AC other than the final
  `D:\SGAA_*`-free state in AC3; it is recorded as the sole blocker.
- AC18 - M7 PostgreSQL path: the exact source leaf `D:\SGAA_PG\pg17_extract\pgsql` maps to
  `ops\pg\pg17`; `pg_dump` and `pg_restore` resolve from `ops\pg\pg17\bin`, and a disposable PG17
  dump/restore roundtrip succeeds after relocation. The `pg17_extract` parent is never the mapping
  source.

## 14. Phase-specific hard stops

- Any ledger chain/head mismatch, or any need to restore an older ledger over newer entries.
- Any governed generation failure during/after cutover, or a cadence gap approaching 36 h.
- Any secret, live database, DPAPI file, `pgpass`, `.env` or raw incident log found in OneDrive or an
  archive.
- Any Git remote divergence, merge/rebase/force requirement, or history loss.
- Any request to change retention, rotation, C14/MP-4 disposal, credential values or production.
- Any application schema, route, RBAC, deployment or runtime behavior change.
- BLOCKER: `pg15` cannot be removed without elevation; all other work continues and the blocker is
  reported at close.

## 15. Deferred / known non-blockers

- C14/MP-4 disposal of `preserved`, `frozen`, `prepared`, `baseline`, `protected-pgdata`,
  `gf1_4087eaf` and core C14/MP-4 evidence. G4 is outside this phase and is not a closure prerequisite.
- Final archive of C14/MP-4 evidence and legacy DB retention decisions.
- Credential rotation (not authorized).
- `AUDITORIA` to OneDrive if the owner clears sensitivity; otherwise local restricted/encrypted external.
- Application feature changes and PROD deployment.
- Historical documents retain old paths; `docs/WORKSPACE_LAYOUT.md` is the mapping, not a rewrite of
  historical records.

## 16. Amendments

- A1 2026-12-11 - AC7 clarified: byte identity applies immediately after relocation and before the first
  new ledger entry; later verification must prove the original prefix and valid append-only advancement.
  Material: no; it removes an ambiguity in the acceptance evidence.
- A2 2026-12-11 - Removing sensitive material from OneDrive does not establish removal from cloud version
  history, recycle bins or provider backups. The report records residual exposure and the owner decision
  it requires; no unauthorized purge or credential rotation. Material: no; it bounds what containment can
  claim and adds a reporting obligation.
- A3 2026-12-11 - The cross-family R3 review covers security containment and operational cutover, before
  the corresponding gated actions. Material: no; it places the existing review before both gates.
- A4 2026-12-11 - G4 (post-C14/MP-4 disposal/archive) is outside this phase and is not a closure
  prerequisite. Material: no; it confirms the charter exclusion.
- A5 2026-12-11 - Layout enforcement must respect the historical database custody destination and other
  binding retention contracts; those locations are approved exceptions, not layout violations. Material:
  no; it prevents a guard from contradicting an existing retention contract.
- A6 2026-12-11 - Historical artifacts inside the migrated roots that are not individually rowed in
  section 3.3 are placed under the nearest mapped evidence/restricted category; content and retention are
  unchanged. Material: no; it avoids an incomplete path table becoming a migration blocker.
- A7 2026-12-11 - `docs/ENGINEERING_STANDARDS.md` section 2 names
  `tools/check_workspace_layout.ps1` as the workspace layout guard. Material: no; the guard is already
  required by AC8 and this records its canonical owner.
- A8 2026-12-11 - M1: containment/archive verification is fail-closed. The layout guard fails when the
  local, repository or OneDrive root is missing or unreadable; `tools/verify_archive_contents.py` verifies
  manifests, rejects forbidden names in nested ZIPs, and refuses encrypted/unverifiable archives. No
  OneDrive source is removed until destination custody, hash and archive checks pass. Material: no;
  correction of the migration design.
- A9 2026-12-11 - M2: the custody destination is created and ACL-verified with
  `tools/verify_custody_acl.ps1` before any sensitive source is removed. Inherited ACEs or broad
  Users/Everyone/Authenticated-Users allow ACEs fail. Hash equality is proven before and after the move.
  Material: no; it strengthens the existing G1 order.
- A10 2026-12-11 - M3: a pre-move recovery snapshot covers the authoritative ledger, both registries and
  the latest complete generation. The partial-first-generation decision matrix keeps the moved ledger
  authoritative and uses the snapshot only for pre-move backup/registry recovery; no general `ops_backup`
  redesign is introduced. Material: no; migration-specific recovery only.
- A11 2026-12-11 - M4: `ops\migration.lock` is held exclusively during relocation; the wrapper refuses
  while it exists. The task is disabled and the migration has a bounded 90-minute recovery window with
  checkpoints and rollback before cadence risk. Material: no; it enforces the existing cutover window.
- A12 2026-12-11 - M5: worktrees move as whole directories, preserving ignored and untracked material;
  `git worktree repair` must succeed. A repair failure aborts and rolls back; it never falls back to
  re-adding a worktree without the non-versioned material. Material: no; it corrects the rollback design.
- A13 2026-12-11 - M6: migration rules are non-overlapping leaf rules. `tools/workspace_migration_plan.py`
  builds a per-file SHA-256 manifest and rejects overlapping sources, overlapping/duplicate targets and
  uncovered files; its verifier rejects missing, size-mismatched or hash-mismatched targets. Source
  cleanup occurs only after every row verifies. Material: no; it makes the mapping exhaustive.
- A14 2026-12-11 - G3 is independent: inability to remove `pg15` does not block G1/G2 or any other AC; it
  is recorded as the sole AC3 blocker. Material: no; it resolves the G3 wording inconsistency.
- A15 2026-12-11 - `docs/ENGINEERING_STANDARDS.md` section 2 names
  `tools/verify_archive_contents.py`, `tools/verify_custody_acl.ps1` and
  `tools/workspace_migration_plan.py`. Material: no; it records the new operator-tool owners.
- A16 2026-12-11 - M7: the PostgreSQL mapping source is exactly
  `D:\SGAA_PG\pg17_extract\pgsql`, never the `pg17_extract` parent. The target is `ops\pg\pg17`;
  `pg_dump`/`pg_restore` must resolve from `ops\pg\pg17\bin`. A disposable PG17 dump/restore roundtrip
  is required after relocation. The parent mapping would place the tools at
  `ops\pg\pg17\pgsql\bin` and is forbidden. Material: no; correction of the exact path contract.
- A17 2026-12-11 - Integrated migration rehearsal executed on disposable synthetic infrastructure:
  22/22 checks passed, covering the actual path topology, fail-closed roots/archive inspection, custody
  ACL before source removal, protected/ignored worktree material, registered-generation recovery after
  partial rotation, ledger prefix/advance and stale-restore refusal, exclusive lock, and relocated PG17
  dump/restore. Real components: guard, archive verifier, ACL verifier on synthetic paths, Git worktrees,
  planner/verifier, relocated PG17. Synthetic-only boundaries: PROD connection, DPAPI, scheduled-task
  principal and real-root ACL inheritance; those remain owner-gated. Material: no; it supplies the
  direct resolution evidence the second FAIL required.

### R3 correction disposition (M1-M7)

| Finding | Correction | Evidence |
|---|---|---|
| M1 - fail-closed containment and archive verification | Guard requires existing local/repo/OneDrive roots; archive verifier checks manifests and nested ZIPs; source removal is conditional on all checks | AC11, layout/archive tests, guard precheck |
| M2 - verified custody and effective access before sensitive source removal | Destination ACL applied and verified before move; broad/inherited ACEs fail | AC12, `verify_custody_acl.ps1`, ACL negative control |
| M3 - recoverability across partial first-generation failure | Pre-move ledger/registry/latest-generation snapshot and decision matrix; no backup redesign | AC13, revised runbook, recovery evidence |
| M4 - exclusive operational custody and bounded recovery window | `ops\migration.lock`, wrapper refusal, task disabled, 90-minute checkpoint/rollback | AC14, wrapper test, revised runbook |
| M5 - complete Git worktree state including non-versioned material | Whole-directory move; `git worktree repair`; abort/rollback on failure; no re-add fallback | AC15, ignored-worktree move/repair test |
| M6 - overlapping mappings and per-file custody | Non-overlapping rules; per-file planner/verifier; overlap/duplicate/coverage/hash negatives | AC16, planner/verifier tests |
| M7 - PostgreSQL executable-resolution regression | Exact leaf `pg17_extract\pgsql` -> `ops\pg\pg17`; never the parent; binaries resolve at `ops\pg\pg17\bin`; real dump/restore roundtrip | AC18, integrated rehearsal, PG roundtrip evidence |
| G3 inconsistency | G3 independent; `pg15` may remain the sole AC3 blocker | AC17 |

## 17. Closure

Pending. Filled in the last slice with acceptance results, slice commits, residuals carried to
`PROJECT_STATE.md`, and follow-ups.
