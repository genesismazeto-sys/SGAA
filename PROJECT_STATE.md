# PROJECT_STATE — present state

Rewritten, never appended, when a phase closes. Process: `docs/OPERATING_MODEL.md`.
History: Git, closed SPECs (`docs/specs/`) and the verbatim pre-MP0 archive
`docs/history/PROJECT_STATE_PRE_MP0_2026-10-09.md`, which also holds the carried
non-blocking findings of closed fronts (each SPEC imports those in its scope).

## Repository

- `origin` = `github.com/genesismazeto-sys/SGAA`. Development branch:
  `refactor/design-system-foundation` (HEAD: `git rev-parse HEAD`).
- Protected, no action without explicit user authorization: `main` (`340fc7c`)
  and `clean-baseline` (pull-request base).

## Architecture

- Flask; composition root `app/__init__.py::create_app`; `main.py` is a frozen
  compatibility facade. Structural refactor complete.
- Logical schema `prod-1` v20 in the repository on SQLite and PostgreSQL (v17 permits activity
  correction; v18 expands the notification decision CHECK to include Devolvida, with no backfill;
  v19 adds the DOCX fill-in templates of activity versions, purely additive; v20 lets admin ARQUIVOS
  hold editable documents -- the storage MIME domain widens, a comprovante stays PDF / PNG / JPEG,
  no row changes; `docs/specs/ADMIN-FILES-01.md`). PROD is v20 since GF1-V20 (2026-12-04).
  The processing repairs and controlled recovery are documented in `docs/request-processing-corrections.md`;
  the activity documentation guidance and templates in `docs/activity-document-guidance.md`.
  PROD PostgreSQL 17 is v20 (41 tables, contract `4de40017…`): the GF1-V20 of `1119770`
  (2026-12-03/04, ledger seq 300-310) upgraded it from v19 with `python -m app.pg_schema upgrade` in
  one transaction, after a preserved, restore-drilled pre-migration generation; earlier, GF1-V19 of
  `4087eaf` (2026-11-19, seq 239-250) took it from v18 to v19 and the GF1 of `5b989cd` (seq 190-199)
  from v17 to v18. The daily governed generations, which validate the exact version, run from the
  v20 worktree of `1119770` (`D:\SGAA_wt\gf1_v20`) since 2026-12-03.
- PostgreSQL schema authority, runtime dialect and transaction semantics are in
  place. The production database is hosted in Supabase PostgreSQL 17; Path-B
  migration, governed Layer-2 backup/restore and the production cutover are recorded.
- Runtimes (`docs/HOSTED_RUNTIME.md` is the operator contract):
  - `local` (default): the Windows workstation, development, tests — unchanged;
  - `hosted` (`SGAA_RUNTIME=hosted`, declared, never inferred): PostgreSQL only,
    scratch-only disk, environment-only secrets (the DPAPI store is never read or
    written), fixed-code startup blockers, durable login/recovery throttling and
    import previews in the database, and a PostgreSQL-coherent Banco de dados page.
    Readiness: `python -m app.hosting_cli check [--database]`.
- Storage:
  - images live in the database;
  - Supabase Storage receives new request documents and admin ARQUIVOS
    (direct signed TUS) and is their staging copy and durable fallback;
  - Google Drive and OneDrive hold the permanent copies, each mirrored
    independently by the operator CLI `python -m app.storage.cli`
    (`mirror-run [--provider onedrive]`, `mirror-requeue`) or by the deployed
    authenticated scheduler front `app.storage.scheduler:application`, which
    also releases a staging copy once every connected drive's copy is read back
    and proven (`release-run`); reads then come from a verified drive copy.
    The OneDrive copy and staging state live in `sgaa_ops` (PostgreSQL only);
    documents uploaded before the activation keep their Supabase copy until the
    operator's bounded `staging-backfill --apply` enrolls them.
    The backup endpoint is also called by Supabase Cron every 15 minutes;
    Vercel Hobby supplies the daily mirror and backup fallback.
  - the same CLI provides `census`, `verify` (cross-check of references,
    canonical objects, bucket and mirrors), `converge` (legacy Google / local →
    canonical, dry run by default) and the object-byte backup
    (`backup-objects`, `verify-backup`, `restore-objects`: sealed set, offline
    verification, restore that never overwrites or deletes);
  - a legacy row with a canonical reference is canonical custody in every
    runtime path; legacy local documents are unavailable when hosted until
    converged.

## Status

- OPS-WORKSPACE-01: CLOSED 2026-12-11. Operational relocation was abandoned as
  disproportionate; the scheduled backup, ledger, backups, repository,
  worktrees, PostgreSQL tools, venv and TEMP paths are unchanged. The separate
  SEC-1 containment completed: misplaced OneDrive credentials and legacy SQLite
  backup sets are in local ACL-restricted custody, and the OneDrive SGAA tree
  holds only non-sensitive reference/archive material. Residual cloud-history
  exposure remains a separate owner decision; no purge or credential rotation
  was performed.
- Refactor, PostgreSQL readiness and real-PG qualification fronts: closed.
- STORAGE S1–S3: CLOSED_AND_PUBLISHED. MP-0 (governance): CLOSED.
- MP-1 storage convergence: CLOSED (`docs/specs/MP-1-storage-convergence.md`).
- MP-2 hosting readiness: CLOSED (`docs/specs/MP-2-hosting-readiness.md`).
- MP-3 production integration / cutover: IN PRODUCTION, **C13 PONR_RECORDED**
  (`docs/specs/MP-3-production-integration.md`; governed ledger outside the repository).
  Public admission is OPEN, with no write barrier or unresolved ledger act.
  C14 remains UNRECORDED, with A21's exceptional restitution window ACTIVE
  (the historical `BACKUP_CADENCE_BROKEN` is permanently preserved).
  The historical seq 89 (2026-10-13T15:07:54Z) to seq 94
  (2026-10-15T20:07:04Z) gap is 52 h 59 m 10 s, exceeding C12's 36 h
  allowed interval. The owner authorized GX2; grant seq 110 and the single
  `cadence_exception` seq 111 are recorded with classification
  `NOT_COMPLIANT_HISTORICAL` (hash `f90b6259…`). Three later Layer-2 gaps
  frozen on the chain move the restitution start: 2026-10-20T23:00:26Z to
  2026-10-22T23:00:34Z (48 h 00 m 08 s), 2026-11-15T23:00:29Z to
  2026-11-17T23:49:44Z (48 h 49 m 15 s) and 2026-11-28T23:00:36Z to
  2026-12-01T13:01:14Z (62 h 00 m 38 s; the scheduled runs of 2026-11-29 and
  2026-11-30 stopped at start because the task's interpreter
  `D:\SGAA_venv\mp3_py312_b` and `D:\SGAA_tmp` had disappeared; the owner
  ordered the venv rebuilt at the same path from the pinned worktree's
  requirements, task and script unchanged, and the task run by hand recorded
  seq 290). The ledger reports 4 breaches, none open; the object cadence has
  no breach. At that generation the ledger was at 290 entries, chain OK, head
  `ef9f1152a6908c77ad80b48887be9ddfff83bb500e8d02fbe8d5132b5e8d0f19`, no unresolved operation
  (GF1-5 then appended seq 291-297, which do not touch the cadence); C13 is at seq 83. The ledger's current
  `clean_since` is therefore 2026-12-01T13:01:14Z; the qualifying 30-day
  window completes at **2026-12-31T13:01:14Z** (2026-12-31 10:01:14 local),
  and C14 is BLOCKED by `QUALIFYING_WINDOW_NOT_ELAPSED` until then. Any new
  Layer-2 gap above 36 h before the boundary would move `clean_since` again, so
  the daily 20:00 governed run must hold through 2026-12-31T13:01:14Z. A fresh
  post-window governed generation, its restore drill (receipt after the
  boundary) and the owner's C14 authorization remain required; the prior
  drills (seq 109, 238, 240, 250) predate the current window and cannot
  substitute. No GX2 grant or exception was created from this documentation
  update. MP-4 remains blocked until an actual C14 entry.
- A19 is deployed (operator-visible PostgreSQL backup posture and Microsoft integration).
  A20 hosted automation is in PROD: commit `ffa2749`, deployment
  `dpl_Att7FUkPuzyj63yk12kE3Zp79L3E`, smoke 11/11. Supabase Cron calls the
  bearer-authenticated backup endpoint every 15 minutes. One triggered due pass
  produced a complete hosted snapshot to Google Drive and OneDrive on 2026-10-15
  22:05 UTC (two snapshot and two CSV file receipts, zero delivery failures).
  The first subsequently scheduled DUE pass is still awaiting observation;
  a no-op scheduled wake returned HTTP 200/NOT_DUE. The configured policy is the
  default 24 h database / 7 d objects / 2 retained / 30 d restoration drill.
- OPS-LOG-01, governed daily backup logging reliability (R2): CLOSED 2026-11-19; INSTALLED 2026-11-21
  in the Windows scheduled environment (see Production). The wrapper is outside the deployment export;
  publication of its commits remains HOLD.
- MP-3 A22 (`docs/specs/MP-3-A22-request-reclassification.md`): a student or administrator
  corrects the activity of an editable request in place (schema v17). In PROD since gate G1
  on 2026-10-19 (upgrade to v17, then the GF1 deploy of `f559e3d`, ledger seq 173-181).
- GF1-V19 (2026-11-19, owner-authorized, completed and accepted): published `4087eaf`
  (UX-ACCESS-01, SEC-REVOCATION-01, 7-day first-access links, UX-REPORTES-01, COMPROVANTES-01,
  MOBILE-01) with the v18 -> v19 upgrade. Ledger seq 239 pre-migration v18 generation (preserved
  outside rotation), 240 its PostgreSQL 17 restore drill, 241 the GF1 grant, 242 post-migration v19
  generation, 243 daily v19 generation, 244-249 deployment, authorize-code and promotion (both
  COMMITTED), 250 restore drill of the v19 generation 242 (41 tables). Every generation and both
  drills VERIFIED; the strict v19 proof matched the rehearsed catalog. Anonymous production smoke
  (`tools/hosted_smoke.py`) PASS 10/10. Its authenticated manual smoke (`SMOKE_V19.md` in the GF1
  folder) was never executed; it is folded into the pending smoke of GF1-CONSOLIDATED (below).
  `4087eaf` (deployment `dpl_2PX2spzLjgTeNgrN9taFFSM9tsJo`) is the previous deployment, superseded
  by `107f63e` on 2026-11-21. C14 and the historical visual-gate exception (baselines
  stale since 2026-08-14, none re-approved; `docs/design-system/README.md` §8, Harness) are
  unchanged by this operation. Three operational failures, none of them in PROD, are recorded with their
  resolutions in the GF1 folder's README (outside the repository):
  1. Run 1 died silently at the drill wait, before the grant (PROD unchanged): Windows PowerShell
     5.1 `Add-Content` opens a file without sharing reads, an executor's `tail -F` observer held
     `execution.log`, and `Write-Log` threw on the main path and again inside the catch, losing
     the STOPPED line. Resolution: `Write-Log` in `run_gf1_v19.ps1` and `drill_terminal.ps1` appends
     with shared read/write access, retries for 5 s, continues in a fallback file and stops only
     when no file takes the line (validated locally against the observers involved). The anchor
     check admits only backup entries, so the owner re-anchored `$InitialHead` to the head after
     run 1's generation (seq 237) and drill (seq 238); both stay in the ledger and the seq-237
     preserved copy is kept aside, hash-verified.
  2. Run 2 committed the upgrade, validated v19 and took generation 242, then stopped with
     `DAILY_V19_GENERATION_NOT_NEW` before any deployment: the laptop was on battery, the daily
     task has `DisallowStartIfOnBatteries`, so `Start-ScheduledTask` left it Queued, and the wait
     loop took any state but Running for finished. Resolution: a resume script, on AC power, whose
     constants, functions and deploy-to-final-status block are byte copies of `run_gf1_v19.ps1`,
     with a wait that requires state Ready, result 0 and a new verified ledger generation.
  3. Resume 1 stopped with `DAILY_V19_RUN_FAILED` (no deployment): a defect of the resume script
     itself, since PowerShell 5.1 returns a single row as a bare object whose `.Count` is `$null`,
     while the queued task had already produced generation 243. Resolution: the calls wrapped in
     `@(...)`, validated against the real ledger; resume 2 completed.
- GF1-CONSOLIDATED (2026-11-21, owner-authorized, COMMITTED): published `107f63e` -- the RC-01
  correction (COMPROVANTES-01, UI-B40), BL-02 (UI-B41…B45), UI-B46, DIAG-500 and DS-CONSISTENCY-01 --
  as a code-only release: schema v19 unchanged, no migration. Qualified READY the same day (outside
  the repository: `D:\SGAA_tmp\gf1q_107f63e`; the full suite on `e8c5107` carried through TEP §6 with
  a targeted rerun on the exact bytes). Ledger evidence, recorded 2026-11-21 20:43:50Z-20:45:27Z:
  seq 253 the GF1 grant, 254-255 the deployment, 256-257 authorize-code COMMITTED, 258-259 the
  promotion COMMITTED; the reopening backup was governed generation seq 252 (2026-11-20, VERIFIED,
  off-platform copy VERIFIED, re-verified after the promotion). Anonymous production smoke
  (`tools/hosted_smoke.py`) PASS 10/10; the public proof matched the export (served code, nine
  release assets byte for byte, four anonymous auth pages). The authenticated manual smoke
  (`SMOKE_107F63E.md` in `D:\SGAA_CUTOVER\gf1_107f63e`, which includes the outstanding SMOKE_V19
  checks) is PENDING / NOT EXECUTED: no test identities were provided and the executor does not sign
  in to production. C14, MP-4 and OPS-LOG-01 (then uninstalled; installed 2026-11-21) are unchanged by
  this GF1.
  Record: `D:\SGAA_CUTOVER\gf1_107f63e\README.txt`.
- GF1-2 (2026-11-21 21:44-21:47 local; 2026-11-22T00:45-00:47Z; owner-authorized, COMMITTED):
  published `227ec51` -- TECH-CLEANUP-01, UI-B47 and UI-B49 -- as a code-only release: schema v19
  unchanged, no migration. Qualified READY the same day (outside the repository:
  `D:\SGAA_tmp\gf1q_227ec51`; T5 `e8c5107` carried through TEP §6, exact-byte lane 1945 passed with
  the PG17 real-PG lanes and real Chromium). Ledger seq 261 the GF1 grant, 262-263 the deployment,
  264-265 authorize-code COMMITTED, 266-267 the promotion COMMITTED; reopening backup seq 260
  (2026-11-21, VERIFIED, off-platform copy VERIFIED, re-verified after the promotion). Anonymous
  production smoke (`tools/hosted_smoke.py`) PASS 10/10; the public proof matched the export (served
  code `849c6b2b…`, nine release assets byte for byte, four anonymous auth pages). The authenticated
  manual smoke (`SMOKE_227EC51.md` in `D:\SGAA_CUTOVER\gf1_227ec51`, which incorporates the pending
  `SMOKE_107F63E.md`) is PENDING / NOT EXECUTED: no test identities were provided and the executor
  does not sign in to production. UI-B49 owner visual acceptance remains pending. C14, MP-4, UI-B48
  and OPS-LOG-01 (then uninstalled; installed 2026-11-21) are unchanged by this GF1.
  Record: `D:\SGAA_CUTOVER\gf1_227ec51\README.txt`.
- GF1-3 (2026-11-21 23:20-23:24 local; 2026-11-22T02:20-02:24Z; owner-authorized, COMMITTED):
  published `502b14f` -- UI-B48 -- as a code-only release: schema v19 unchanged, no migration.
  Qualified READY the same day (outside the repository: `D:\SGAA_tmp\gf1q_502b14f`; T5 `e8c5107`
  carried through TEP §6; the exact-byte lane passed 127 tests on `502b14f`, including real
  Chromium at 1440 and 390). Ledger seq 269 the GF1 grant, 270-271 the deployment, 272-273
  authorize-code COMMITTED, 274-275 the promotion COMMITTED; reopening backup seq 268
  (2026-11-21, VERIFIED, off-platform copy VERIFIED, re-verified after the promotion). Anonymous
  production smoke (`tools/hosted_smoke.py`) PASS 10/10; the public proof matched the export (served
  code `793443ce…`, ten release assets byte for byte including `actions-float.css`, four anonymous
  auth pages). The authenticated manual smoke (`SMOKE_502B14F.md` in `D:\SGAA_CUTOVER\gf1_502b14f`,
  which incorporates the pending `SMOKE_227EC51.md`) is PENDING / NOT EXECUTED: no test identities
  were provided and the executor does not sign in to production. UI-B49 owner visual acceptance
  remains pending. C14, MP-4, OPS-LOG-01 publication and the visual-baseline decision are unchanged
  by this GF1. Record: `D:\SGAA_CUTOVER\gf1_502b14f\README.txt`.
- GF1-4 (2026-11-22 01:08 local; 2026-11-22T04:08-04:12Z; owner-authorized in chat, COMMITTED):
  published `2e19a39` -- the owner's desktop restorations of the DS screens (`1b90307`, `2e19a39`:
  form dialogs centred, original button spacing, Novo reporte padding, Banco de dados headers and provider
  grid, Configurações, Processar requisição and the student request rows as before) -- code-only, schema
  v19, no migration. Deployment `dpl_BDkVyuBeTjp3zCStNQKhaHLhW6t6`, code `a3398fa6…`, ledger seq 276-282
  (head `37c9c684…`); hosted_smoke PASS 10/10, public proof VERIFIED. Owner visual check pending.
  Record: `D:\SGAA_CUTOVER\gf1_2e19a39\README.txt`.
- GF1-5 (2026-12-01 10:31-10:34 local; 2026-12-01T13:32-13:34Z; owner-authorized in chat, reference
  `owner-gf1-e314a24-20261201`, COMMITTED): published `e314a24` -- the request-processing correction
  `db7e66f` (a refused decision stays in the Requisições modal and shows its catalog message; production
  request #75 was refused by its full 40 h semester limit, a correct refusal whose message was lost) plus
  two documentation commits -- code-only, schema v19, no migration, no academic rule changed. Deployment
  `dpl_GjjzRoghWwFqq8ProdLV9SsNsQRi`, code `bb9eee85…`, deploy tree `e67ce11f…`; ledger seq 291 grant,
  292-293 deployment, 294-295 authorize-code COMMITTED, 296-297 promotion COMMITTED (head `1b55c399…`);
  reopening backup seq 290 (VERIFIED, both copies). hosted_smoke PASS 10/10; public proof VERIFIED (ten
  assets, four anonymous pages); schema identity v19 VERIFIED. Qualified READY by TEP §6 delta
  qualification (`D:\SGAA_tmp\gf1q_e314a24\QUALIFICATION.md`; T5 `e8c5107` carried; 462 related nodes
  green; exact tree 111 passed; real Chromium). Provenance limitation: the operator interpreter
  `D:\SGAA_venv\mp3_py312_b` used for qualification and execution was rebuilt on 2026-12-01 from the
  pinned requirements of `4087eaf` (Python 3.12.10); the transitive package versions of the lost venv that
  ran T5 `e8c5107` are unknown. Authenticated smoke of the modal refusal in production and the owner's
  visual check: pending. Record: `D:\SGAA_CUTOVER\gf1_e314a24\README.txt`.
- GF1-V20 (2026-12-03 to 2026-12-04; owner visual acceptance PASS and authorization GRANTED in chat
  2026-12-03, reference `owner-gf1-v20-admin-files`, COMMITTED): published `1119770` -- ADMIN-FILES-01
  (editable admin file formats, A3 upload-failure alert) and UI-B50 (A1) -- with the v19 -> v20
  upgrade. Ledger seq 300 pre-migration v19 generation (manifest `048a53e6…`, preserved outside
  rotation in `gf1-preserved\gf1_v20-pre-v20`), 301 its PostgreSQL 17 restore drill (41 tables, 71
  objects, VERIFIED), 302 the GF1 grant, upgrade + strict v20 proof (contract `4de40017…`, catalog
  `46b6355b…`, no editable rows before deploy), 303 post-migration v20 generation, 304 daily v20
  generation (task repinned to `gf1_v20`), 305-306 deployment, 307-308 authorize-code COMMITTED,
  309-310 promotion COMMITTED (head `85b696f0…`). Deployment `dpl_88HNizUF7oD2frjvjXJdVjHZUyvi`, code
  `88cd6e93…`; hosted_smoke PASS 10/10; public proof VERIFIED (static features too); schema identity
  v20 VERIFIED. Qualified by TEP §6 delta qualification (DELTA-QUALIFIED vs T5 `71b5896`, lane
  `af44ba7`). The run needed two governed recoveries (Known procedural deficiencies below); no backup,
  migration, drill or test was repeated. Authenticated smoke (`SMOKE_V20.md`): pending. Record:
  `D:\SGAA_CUTOVER\gf1_v20_prep\` (`execution.log`, `final-report.json`, README "RECOVERY" and
  "CONTINUATION" sections).
- HOTFIX-UPLOAD-01 (`docs/specs/HOTFIX-UPLOAD-01.md`, R2, URGENT, CLOSED 2026-12-08, `4d51b0b`; IN
  PRODUCTION since GF1-6, 2026-12-08): two production defects in student comprovante uploads.
  (1) A session that ended while the form was open: CSRF refused the upload intent with an HTML 400 page
  (PROD log 2026-12-08T17:30:59Z), and the client showed "Não foi possível preparar o envio." with a useless
  retry and a lasting "Aguarde"; a 401, a non-JSON 400 / 403 or a redirected page is now a final session
  refusal with an actionable message. (2) `app/file_validation.py` capped images at 8 MP, so every phone
  photo was refused as malformed; the cap is 50 MP (all other checks unchanged). The ADMIN-FILES-01 A3
  failure feedback now serves the three comprovante forms. R2 review FAIL -> recheck PASS.
- GF1-6 (2026-12-08 17:53-17:55 local; 2026-12-08T20:54-20:55Z; owner-authorized in chat,
  COMMITTED): published `4d51b0b` (HOTFIX-UPLOAD-01). (owner authorization in chat, reference
  `owner-gf1-hotfix-upload-2026-12-08`): deployment `dpl_7wLu8yGe5r6TYeSfvp7rApDD4Hjq` (code `710811de…`,
  deploy tree `d52fc1f7…`) promoted 2026-12-08T20:55:26Z; code-only, PROD schema v20 unchanged (identity
  VERIFIED, contract `4de40017…`, catalog `46b6355b…`), no migration; hosted_smoke PASS; public proof
  VERIFIED with this release's static features (the served `direct-upload.js` is the commit's bytes);
  backup seq 315 VERIFIED (no additional generation needed); ledger seq 316 grant, 317-318 deployment,
  319-320 authorize-code COMMITTED, 321-322 promotion COMMITTED, 322 entries, chain OK, head `58fd8df7…`,
  cadence exception not breached (C14 window intact).
  Before it, the first preflight refused DAILY_TASK_NOT_OPERATIONAL: the 2026-12-07 daily run recorded
  its generation (seq 314, re-verified) but the task was stopped by its stop-on-battery setting when AC
  was unplugged at 20:51 (0x8007042B; the wrapper outlived its generation by ~39 min, cause not
  determined); the owner ran the task on demand (seq 315, 0x0). Authenticated smoke pending. Record:
  `D:\SGAA_CUTOVER\gf1_4d51b0b\`.
- ACAD-PROGRESS-01 (`docs/specs/ACAD-PROGRESS-01.md`, R2, CLOSED 2026-12-14; LIVE via GF1-7
  2026-12-14): UI-B54 olive partial-grant tone and Retificada (`caa3723`); UI-B53
  Requisições "Nome da atividade" column (`f91c4c0`); UI-B52 effective attainment and UI-B55 Turma
  Pendências / Finalizados / completion filters (`4f2d81b`); UI-B56 Ver Aluno academic overview
  (`3891dde`); UI-B51 over-limit submissions and approvals after an explicit confirmation, stale
  confirmations refused server-side, student-row lock and guarded approval UPDATE (`53451eb`; R2
  review FAIL -> repaired -> PASS; E-PG2 / E-PG1 on PostgreSQL 15). No schema change. Owner functional
  and visual acceptance of UI-B51…B56 PASS 2026-12-14; local review instance `D:\SGAA_tmp\acad01` (`serve.py 5201`).
  Findings left for the owner are listed in the SPEC's §17.
- ACAD-PROGRESS-02 (`docs/specs/ACAD-PROGRESS-02.md`, R1, CLOSED 2026-12-14; LIVE via GF1-7
  2026-12-14): owner follow-up decision correcting UI-B52 -- every approved hour counts (activity
  limits are confirmation thresholds only), each student credited up to the AAC / AEU requirement, no
  compensation between students or axes, one arithmetic on the student and admin dashboards, Detalhes
  da turma and Ver Aluno (`c0596ff`). Owner functional and visual acceptance PASS 2026-12-14.
- ACAD-PROGRESS-03 (`docs/specs/ACAD-PROGRESS-03.md`, R2, CLOSED 2026-12-14; LIVE via GF1-7
  2026-12-14): pre-release corrections (`0c8e2cc`) -- one hours parser refusing
  non-finite values on every submission, edit and approval path; batched Matrix resolution on the
  dashboards; NA / unknown / inconsistent kept apart; Admin Requisições fits 1440 px; "Total AEU";
  olive partial-approval button. R2 FAIL (2 material) -> repaired -> targeted R2 re-review PASS.
  Targeted regression 126 modules sequential and isolated: 1 pre-existing failure left (SPEC §15 D1).
- Workstation SQLite custody incident H4 (2026-12-14T20:26Z, during ACAD-PROGRESS-03 review): a
  scratch pytest plugin outside `tests/` imported `app` before the test isolation and migrated the
  repository `database.db` v12 -> v20, adding the suite's synthetic root admin. Owner decision: the
  v20 file is NOT accepted as the rollback asset; it is preserved as is (no migration, restore,
  overwrite or deletion) pending explicit owner authorization. The pre-incident file is proven
  byte-identical (SHA-256 `e458a9f7…`, recorded by the root guard) to the custody copy
  `D:\SGAA_CUSTODY\mp3-cutover\frozen\database.db` (GR1 / C3 / C4 source), which is intact. The
  ledger, the governed daily task, PROD and the C14 qualifying window are unaffected. Value-free record:
  `D:\SGAA_tmp\rc03\recon\RECONCILIATION.md`.
- SMOKE-AUTH-01 (2026-11-21 23:37 local; 2026-11-22T02:37Z; operational verification,
  PARTIALLY VERIFIED): the pending authenticated checks of `SMOKE_502B14F` / `SMOKE_227EC51` /
  `SMOKE_107F63E` / `SMOKE_V19` were consolidated into one nonduplicated checklist
  (`D:\SGAA_CUTOVER\gf1_502b14f\SMOKE_AUTH_01.md`). The anonymous/public production portion was
  revalidated PASS (`hosted_smoke` 10/10; login, recovery and dead links, security headers, admin
  refusal, scheduler 401, UI-B48 CSS `z-index:20`/`no-cache`). No authorized test identity or
  production session was available, so every authenticated read-only, production-write and
  owner-visual step remains NOT EXECUTED; UI-B49 acceptance remains pending and UI-B48 remains
  accepted. No functional defect found. Record: `D:\SGAA_CUTOVER\gf1_502b14f\SMOKE_AUTH_01.md`.

## Production

- Web runtime: Vercel Hobby project `sgaa` (`https://sgaa.vercel.app`), Supabase Free PROD
  `sgaa-prod` (`uckadhcwfknklmdktuyi`) holding the migrated data, canonical storage bucket and the
  Google Drive mirror (proven at C11). Every PROD action follows the runbook and the ledger.
- Code in production: `c73f442bdcf8d3f8903d1b23adcf42e6ad680a82`, deployment
  `dpl_DcDQq12DRxDR9eCCjLi5wQU6rjw8` (served code identity
  `c43a35c5e02beb885a17a9b5813680604bc051ca384c3e9ed3487d837a6d6c01`, verified at the public
  address), schema v20, published by GF1-7 on 2026-12-14 (promotion 23:43:06Z; owner reference
  `owner-gf1-acad-progress-2026-12-14`): ACAD-PROGRESS-01/02/03 and the Ver Aluno requests table.
  Code only, no migration; `app/db.py` was pinned to its reviewed blob in the runner by owner approval.
  Smoke PASS; record `D:\SGAA_CUTOVER\gf1_c73f442\`.
  Previous deployment: `4d51b0b` / `dpl_7wLu8yGe5r6TYeSfvp7rApDD4Hjq` (code `710811de…`),
  superseded; after C13 it is never re-promoted (forward fix only). The Vercel project has no Git
  connection: pushes deploy nothing; every deployment is `tools/deploy_audit.py deploy` under a GF1.
- Cutover ledger (outside the repository): at the close of GF1-7 (2026-12-14T23:43:20Z) it was
  verified at C13, 335 entries (GF1-7 seq 329-335), chain OK, head
  `f6ec3ff5a361307685dc28195d95d2e3868e8d3baf91311fdd051bd5820c95b7`, no unresolved operation and
  no write barrier; cadence exception not breached, clean since 2026-12-01T13:01:14Z (C14
  qualifying window intact). Each later daily generation appends an entry, so the current head is
  `cutover_ledger status`, not this line.
- Backups: the production A20 scheduler runs on the hosted platform; it records
  complete deliveries to every connected drive. The separate operator-run governed
  Layer-2 generations (`tools/ops_backup.py --ledger-dir`) and off-platform copies
  remain mandatory through C14 and are not replaced by the A20 receipts.
  The governed post-C13 generation from 2026-10-15T20:07:04Z was restored
  into a new isolated PostgreSQL 17 scratch database on 2026-10-15: 39 tables
  and 2 objects verified; the restore was recorded as cutover ledger seq 109
  (DRILL_VERIFIED, head 668b0ab7...). Scratch was removed after verification;
  PROD data and configuration were untouched. This was a governed Layer-2
  generation, NOT the separate A20-generated hosted snapshot. The drill
  receipt is in the cutover ledger; its publication to the PROD Banco de dados
  posture remains pending via the governed `ops_backup publish` procedure.
- Since 2026-12-03 (same-day repin, `repin_daily_v20.ps1`) the daily task runs from the v20
  worktree `D:\SGAA_wt\gf1_v20` of `1119770`; its first v20 run (2026-12-04 07:53, result 0) produced
  seq 304 (schema 20, VERIFIED, re-verified from disk); next scheduled run 2026-12-04 20:00. The
  2026-12-03 20:00 run was refused by an abandoned lock and recorded nothing (see GF1-V20). History:
- The daily governed backup task (Windows Task Scheduler, 20:00) ran
  `D:\SGAA_CUTOVER\daily_governed_backup.ps1` from the v19 worktree of `4087eaf` since GF1-V19
  (unchanged by GF1-CONSOLIDATED, GF1-2 and GF1-3); the runs of 2026-11-20 and 2026-11-21 produced
  generations seq 252 and seq 260 (schema 19, both VERIFIED; seq 260 re-verified after the GF1-2
  promotion). Its 20:00 run remains an operational obligation: it does not start on battery
  (`DisallowStartIfOnBatteries`) and waits, queued, for AC power. The OPS-LOG-01 installation
  confirmation run of 2026-11-21 22:11 local produced seq 268 (schema 19, VERIFIED; re-verified after
  the GF1-3 promotion); the next scheduled run is 2026-11-22 20:00.
- The installed daily wrapper is the OPS-LOG-01 correction (`tools/daily_governed_backup.ps1`:
  shared-mode append, bounded retry, a per-run fallback file; backup, ledger and exit-code contracts
  unchanged), installed 2026-11-21 22:10 local from HEAD `477e18f` under SPEC §9. The original blob
  `9cac1d4…` (SHA-256 `FE0E7358…`) is preserved byte-identically at
  `D:\SGAA_CUTOVER\daily_governed_backup.ps1.pre-ops-log-01.20261121T221040.bak`; the installed blob
  is `4d8db12…` (SHA-256 `CCF449E7…`); `$Wt` stays `D:\SGAA_wt\gf1_4087eaf`. The scheduled task
  definition, interpreter, arguments, working directory, credentials and the daily 20:00 trigger were
  not changed (task XML SHA-256 `412590F9…` identical before and after). The §9 confirmation run
  (2026-11-21 22:11 local) exited 0 in 4m14s: generation `sgaa-pg-20261122T011146Z-auto-daily`
  (VERIFIED; 402,251 bytes, dump SHA-256 matches its sidecar; manifest `result ok`, schema 19, 41
  tables, 71/71 domain checks, 19/19 triggers), objects `20261122T011143Z-auto-daily` with
  hash-matching off-platform copies, ledger seq 268 (head `dbdc0455…`), chain OK and no unresolved
  operation; all six run lines are in `daily_governed_backup.log` and match the console, with no
  fallback. Rollback: restore the preserved copy. Publication of the OPS-LOG-01 commits remains HOLD.
- The workstation SQLite runtime is stopped and frozen: the rollback asset until the window
  closes (C14); its contraction is MP-4.
- Residuals recorded by MP-2 (no hosting impact today): `main.py` still attaches a file handler
  when its directory is writable; the scratch path is predictable on a shared POSIX temp
  directory; a report `descricao` is bounded only by the request size.
- Agreed outside MP-1…MP-4, no recorded execution: reconcile/import the official
  deferred-hours spreadsheet.
- Published by GF1-CONSOLIDATED (in PROD since 2026-11-21): the COMPROVANTES-01 correction
  (required proofs are short names; the older regulation sentence is never listed; model titles and
  file names wrap instead of being cut at any width), UI-B40 (a closed request reads Indeferida) and
  BL-02 (UI-B41 the processing page reads the request's frozen record; UI-B42 the request lists keep
  Status in view through the shared DS status column, DS README section 2.6b; UI-B43 the KPI cards
  stack on a phone; UI-B44 a long proof name opens whole while edited; UI-B45 the student guidance
  says what every proof must hold; `docs/backlog/UI_ACCEPTANCE_BACKLOG.md`), together with UI-B46,
  DIAG-500 and DS-CONSISTENCY-01 (below). The owner accepted COMPROVANTES-01 and UI-B40 in VA-01 and
  the five BL-02 items on 2026-11-20 (packages outside the repository, `D:\SGAA_tmp\va01\package`
  and `D:\SGAA_tmp\bl02\package`). OPS-LOG-01 is outside the deployment export; its corrected wrapper
  was installed in the scheduled environment on 2026-11-21 (see Production).
- Still awaiting the owner, separate from the release: the 28 historical UI rows awaiting visual
  confirmation (none has an acceptance on record) and UI-B15 (clean in Chromium; the owner's own
  Chrome decides).
- UI-B46 (AUTH-RECOVERY-01 / UI-LOGIN-ERROR-01), accepted by the owner 2026-11-20 and integrated
  into the development branch with DIAG-500 on 2026-11-21, in PROD since GF1-CONSOLIDATED: a dead password link
  renders the DS recovery card (`docs/design-system/README.md`
  §2.6f) and resends through the existing self-service recovery, pre-filling the address only when
  safe; every feedback message of the public auth pages is the shared DS auth alert (§2.6g); the
  owner's Alertas colours are the DS's one alert palette (`--alert-*`, §2.1); Inter has one owner
  for every document; the Requisições e-mail confirmation and the versioned-activities diagnostic
  page are fully on DS tokens and components. Package and evidence outside the repository
  (`D:\SGAA_tmp\auth_recovery01`).
- DIAG-500 (`docs/specs/DIAG-500.md`, CLOSED), accepted by the owner and integrated into the
  development branch on 2026-11-21, in PROD since GF1-CONSOLIDATED: the versioned-activities diagnostic routes answer
  an unknown, zero, negative-but-absent, out-of-range or malformed id, or an unknown Turma code,
  with 404 and the UI-B46 red alert instead of HTTP 500; a Turma without a Matriz is a neutral
  note; stored negative ids resolve. Amendment A1 (after the R3 cross-family finding) makes the
  page, its JSON link and its unmodified form read one query. A NUL byte in `turma_codigo` answers
  the same 404 on PostgreSQL since TECH-CLEANUP-01 (in PROD since GF1-2).
- DS-CONSISTENCY-01 (`docs/specs/DS-CONSISTENCY-01.md`, CLOSED 2026-11-21), accepted by the owner
  and integrated into the development branch on 2026-11-21, in PROD since GF1-CONSOLIDATED: one
  section card (`components/section-card.css`) and one button contract (`components/actions.css`,
  DS README §3.1) on every screen and modal, chips instead of status pills for labels, the Turma
  form on a phone; guard `tests/test_ds_button_contract.py`.
- TEP v1.2 (2026-11-21, owner workflow correction): a full suite only on a named §5.1 trigger;
  ordinary changes follow §3.8 and are delivered without waiting on unrelated suites.
- Executor observation from UI-B46, not scheduled: 226 raw colours remain in product UI code
  (`MAX_RAW_COLOURS`).
- TECH-CLEANUP-01 (`docs/specs/TECH-CLEANUP-01.md`, R2, CLOSED 2026-11-21), in PROD since GF1-2:
  a NUL Turma code on the diagnostic routes is the DIAG-500 404 on PostgreSQL;
  concurrent control-schema DDL (`app/backup/pg_posture.py::run_ddl`) runs under one advisory lock,
  so overlapping scheduler or backup invocations no longer fail with `tuple concurrently updated`;
  the known test debt below was repaired at its causes. What it deferred is in its §15.
- UI-B47 (`docs/specs/UI-B47.md`, R2, CLOSED 2026-11-21), in PROD since GF1-2:
  Admin → Requisições → Ações → "Desmarcar sinalização de e-mail" withdraws the pending-email flag of
  the selected decisions -- exactly the generations the page showed, all or none, closed as
  `superseded` (schema v19 unchanged); nothing is sent and the request does not change; a page left
  open across a new decision is refused as stale. Route `admin_requisicoes_email_desmarcar`
  (requisicoes/edit). Accepted by the owner on 2026-11-21 (backlog UI-B47 DONE); residuals in its §15,
  the shared overlay one tracked as UI-B48 (corrected 2026-11-21; in PROD since GF1-3, below).
- UI-B49 (`docs/specs/UI-B49.md`, R1, CLOSED 2026-11-21), in PROD since GF1-2: the
  pending-email icon (blue or red) of a request opens Cancelar / Desmarcar / Enviar for that request
  (UI-B47's dismissal, no second confirmation; Enviar opens the existing preview); read-only profiles
  keep a plain status icon. A compact choice dialog centres its buttons
  (`.modal-footer.btn-row--center`, DS README §3.1). Owner visual acceptance pending.
- ADMIN-FILES-01 (`docs/specs/ADMIN-FILES-01.md`, R2, schema v20), in PROD since GF1-V20
  (2026-12-04): Admin -> Arquivos accepts DOCX, XLSX, PPTX, ODT, ODS and ODP besides PDF / PNG / JPEG,
  decided by the bytes (owner `app/admin_file_formats.py`: no macros, packaged objects, executables,
  DDE or external content); legacy DOC / XLS / PPT deferred (owner decision); comprovantes unchanged
  at every layer. A3: Novo Arquivo tells an upload failure in the DS danger alert, apart from the file
  row (filename + state word); "Aguarde" only while a file is on its way. Owner visual acceptance
  of A3 PASS and GF1-V20 authorization GRANTED 2026-12-03 for `1119770`; published by GF1-V20 with
  the v19 -> v20 upgrade (Release history). Authenticated smoke pending.
- HOTFIX-UPLOAD-01 (`docs/specs/HOTFIX-UPLOAD-01.md`, R2), in PROD since GF1-6 (2026-12-08): comprovante
  images up to 50 MP; a session lost while a form was open is told as such (no retry, no lasting
  "Aguarde"); the A3 failure feedback on Nova Requisição, the request detail and the admin Requisições
  modal. Authenticated smoke pending.
- UI-B50 (`docs/specs/UI-B50.md`, R1, CLOSED 2026-12-01), in PROD since GF1-V20 (2026-12-04):
  Detalhes da turma draws a compact meter behind Total AAC / Total AE against the effective Matrix
  requirement (NA when it is 0; the number alone when unknown); new DS component inline progress
  (DS README §2.10); A1 (`aecf3ce`): blue fill while open, DS positive green once met. Owner visual
  acceptance PASS 2026-12-02.
- UI-B48 (`docs/specs/UI-B48.md`, R1, CLOSED 2026-11-21), in PROD since GF1-3:
  the shared floating row-action bar now paints at `z-index:20` (`components/actions-float.css`), below
  `.popover` (1000) and `.modal-overlay` (40) and above the sticky header; open menus and dialogs are
  no longer covered on the fourteen list pages that use the bar. CSS-only; UI-B47/B49 behaviour
  unchanged. Owner visual acceptance PASS (2026-11-21); published as part of `502b14f`.

## Environment facts

- Supabase DEV `sgaa-dev` (`pkwtgqsiulzeqkqlsdou`): rehearsals use run-owned
  resources only, and there is no persistent bucket. Its bucket `/empty` is
  asynchronous: delete objects before the bucket.
- Supabase PROD `sgaa-prod` (`uckadhcwfknklmdktuyi`): every action on it is a user gate.
- PROD request logs: the Vercel MCP log tools answer 403; the user-authenticated pinned CLI
  `npx --yes vercel@63.1.2 logs --project <prj> --scope <team> --environment production --json` reads
  them (Hobby retains about one hour). Raw output carries request metadata: keep it outside the
  repository and redact it in any record.
- The DEV rehearsal credential is still active outside the repository; the user
  revokes it when rehearsals end.
- Real-PG lanes need `SGAA_PG_TEST_URL` (local PostgreSQL 15 or 17; the PROD major is 17);
  without it they skip and real-PG evidence is ABSENT. Native client tools: `SGAA_PG_BIN_DIR`.
  The backup/restore lanes (`test_pg_backup_restore_real_pg`, `test_mp3_ops_backup_real_pg`,
  `test_mp3_backup_source`, `test_mp3_opening_real_app`, `test_mp3_restore_profile`) need the PG17
  client tools in `SGAA_PG_BIN_DIR` and a PostgreSQL 17 target (local WSL cluster 127.0.0.1:54317):
  without the tools they fail with `NATIVE_TOOL_MISSING`, and against PostgreSQL 15 the restores fail.
  The live DEV rehearsal is opt-in: `SGAA_MP3_REHEARSAL=1` plus the DEV credential file. Full suite:
  ~7,183 tests collected on 2026-11-21; the last complete run (T5 `e8c5107`) took ~1 h 30 min with the
  real-PG lanes on. Run detached with ≥5 GB free RAM, from a clean checkout (the project-root
  isolation guard fails the session when another process writes there).

## Known procedural deficiencies (GF1 operator scripts; open, for later correction)

Recorded from GF1-V20 (2026-12-03/04). Neither interruption damaged data, the ledger or the C14
window; both were recovered under the same GF1 without repeating a completed stage.

- PD-1, overlapping executions / no run-level lock. `run_gf1_v20.ps1` was started twice: run A
  (10:47) stalled in its console after recording generation seq 300; run B (11:03, second window)
  saw seq 300 as newest and started another v19 generation (backup lock 11:04:21). Run A resumed,
  preserved and drilled seq 300 (seq 301), recorded the grant (302) and upgraded to v20, then its
  post-migration backup met run B's lock (`RUN_IN_PROGRESS`) and stopped. Run B was ended unfinished,
  leaving an abandoned `.ops_backup.lock` (reclaimed by `ops_backup` only after 13 h) and an
  unregistered partial set `20261203T140421Z-auto-daily` (still on disk; cleanup is a later governed
  decision). That night's 20:00 daily run was refused by the lock. Recovery: same-day repin
  (`repin_daily_v20.ps1`) and, after the lock aged out, `resume_gf1_v20_after_lock.ps1`.
  Correction owed: a gate-level single-instance lock/sentinel refusing a second run, and an
  ops_backup lock that records its owner PID so a dead owner is detectable.
- PD-2, console stalls defeat time-bounded waits. Every log line is written to the console before
  the file; a paused console (QuickEdit click/selection) blocks the script. On 2026-12-04 the
  resume's console was blocked 07:57:28-08:28 during the 25-minute `DAILY_TASK_V20` wait; on resume
  it judged the task by its stale 07:57 state (Running, 267009) and stopped `DAILY_V20_RUN_FAILED`,
  although the task had finished at 07:59 (result 0, seq 304). Recovery:
  `continue_gf1_v20_deploy.ps1` re-verified seq 303/304 and ran the verbatim deploy-to-report tail.
  Correction owed: disable QuickEdit for the gate console (or write the file before the console),
  and re-read the task state after the wait instead of asserting on the last sampled values.
- The same stall class appeared in GF1-V19 (Release history); one terminal per gate, no clicks
  inside it, remains the operating instruction until PD-1/PD-2 are corrected.

## Known test debt (not blockers)

The failures recorded by the release qualification of 2026-11-20 (6,908 collected) are repaired on
the development branch (TECH-CLEANUP-01 §2 F3): stale file paths, version pins and schema
declarations now follow their owners, with negative controls; the backup CLI isolation test also
runs in a clean checkout; the scheduler overlap test's intermittent HTTP 500 was the concurrent DDL
defect above. The GF1-2 qualification ran an exact-byte T1-T4 lane on 2026-11-21 (1,945 passed, PG17
real-PG lanes, real Chromium, no skips) and carried T5 `e8c5107` through TEP §6; no new full suite
was triggered. Collection needs `xlwt` in the test environment (`requirements-dev.txt`).

## Roadmap

| Phase | Scope | Status |
|---|---|---|
| MP-0 | Spec-driven governance transition | CLOSED |
| MP-1 | Storage convergence — Drive mirror worker (S4); legacy-migration tooling, census, DEV rehearsal (S5); storage reconciliation | CLOSED |
| MP-2 | Hosting readiness — read-only filesystem, environment-only secrets, scheduler trigger (mirror worker included), object-byte backup (S7, part of S6) | CLOSED |
| MP-3 | Production integration / cutover — S8, Phase C, real-data census and convergence, first live mirror run, DR proof, security review | C13 PONR_RECORDED; admission OPEN, A19 deployed, A20 S5 operational with first hosted backup verified; `227ec51` (GF1-2, code only, schema v19) in PROD since 2026-11-21, authenticated manual smoke pending; autonomous due wake and C14 pending |
| MP-4 | Legacy contraction after the rollback window — legacy document paths and bytes, SQLite file backup, Windows scheduler, purge policy (rest of S6) | NOT STARTED |
