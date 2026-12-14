# SPEC ACAD-PROGRESS-01 — Academic progress and request management

Status: CLOSED 2026-12-14 (frozen the same day); development branch, not deployed (PROD HOLD); owner visual acceptance pending
Charter: "PHASE CHARTER — Academic Progress and Request Management" (IAsup, 2026-12-14). Improve
request processing, academic progress accuracy and the administrative student overview while
preserving the SGAA Design System. Local and authorized DEV; PROD deployment HOLD; normal FF push.
Risk tier: R2 (charter floor R2; slice 5 adds a route, a row lock and a stale-confirmation contract).

## 1. Outcome

- UI-B51: a student may submit, and an administrator may approve fully or partially, beyond an
  activity's semester or total limit, after a DS warning that shows the limit, approved, requested,
  proposed and projected hours and the excess, and an explicit confirmation. Cancelling keeps every
  typed value and attachment; a confirmation made against figures that changed is refused by the
  server. Hours are never truncated.
- UI-B52: each active student's effective attainment per applicable axis counts every approved
  request only up to its activity's own semester and total limits, and each axis only up to its
  requirement; approved hours are never rewritten and nothing compensates between students or axes.
- UI-B53: Admin → Requisições shows "Nome da atividade" (the request's `nome_evento`) right after
  Atividade, one line with ellipsis and the full text available; Aluno and Atividade narrower, Tipo
  compact; everything else unchanged.
- UI-B54: Deferida Parcialmente takes a shared, accessible olive DS tone; a returned request the
  student resubmitted reads "Retificada" in the Pendente tone and stays pending for processing,
  counters and filters.
- UI-B55 / UI-B56: Detalhes da turma computes Pendências AAC / AEU and Finalizados from effective
  attainment and filters by AAC cumprida / AEU cumprida / AAC e AEU cumpridas; Admin → Alunos → Ver
  is an academic overview (identity, Turma, effective Matrix, turno, overall / AAC / AEU attainment,
  requests with statuses, the activity × semester breakdown). Editar is unchanged.

## 2. Current facts (at `53a32cb`)

- Limits: `app/versioning/request_limits.py` owns the counting rule (exact frozen rule: base + axis +
  `limite_semestre` + `limite_total`; semester from `data_evento`). `admin_processar_requisicao`
  (`app/views/admin/requisicoes.py`) refuses an approval that exceeds a limit with a flashed message
  (`_processing_refusal`: redirect, or 422 JSON for the modal); the student create / edit /
  resubmission paths (`app/views/aluno.py`, `app/student_request_edit.py`) check no limit. Nothing
  truncates hours. The processing UPDATE is a compare-and-set on the classification only; no lock
  serializes two approvals of one student.
- Progress: `app/student_hour_progress.py` (APLICAVEL / NAO_APLICAVEL / INDEFINIDO, inconsistency
  report, `axis_indicator`) over raw approved sums; Detalhes da turma
  (`alunos_turmas_cursos.py::admin_detalhes_turma`) sums raw approved hours. No limit caps any total.
- The Turma header prints `pendencias_aac`, `pendencias_ae`, `finalizados_pct`, which no view
  supplies: they always read 0 / 0 %.
- The activity × semester breakdown is `_build_aluno_progresso_payload` in `app/views/aluno.py`
  (`/aluno/progresso`), a view module the admin views may not import (`ENGINEERING_STANDARDS.md` §3).
- Statuses: tones in `app/status_presentation.py` (Deferida Parcialmente = `info`, the blue shared
  with access "Disponibilizado"); tokens `--status-*` in `static/css/foundation/tokens.css`; pills
  in `static/css/modern-style.css`. A resubmission (`save_student_request_edit`) sets `Pendente` and
  writes `[Motivo da devolução: …]` as the first line of `observacao`; no other record of it exists.
- Ver Aluno (`admin_visualizar_aluno`) renders the Editar form read-only.

## 3. Target design

- **`app/request_limit_assessment.py`** (new owner: whether a proposed count of hours exceeds the
  frozen limits of one request's rule). `assess_request_hours(history, rule, *, data_evento,
  horas_solicitadas, horas_propostas, exclude_request_id)` → `LimitAssessment(lines, exceeded,
  fingerprint)`; one `LimitLine` per applicable limit (`semestral` for the event's semester,
  `total`): limit, approved (excluding this request), requested, proposed, projected = approved +
  proposed, excess = max(0, projected − limit). `fingerprint` is a SHA-256 over the request identity,
  the rule, the event semester, the hours and every line figure; `confirmation_matches(assessment,
  posted)` compares in constant time. Counting stays in `request_limits`.
- **Admin decision** (existing route): when the assessment exceeds and the posted
  `confirmacao_limite` does not match, nothing is written; the modal gets 409 JSON
  `{ok:false, limit_confirmation:{lines, fingerprint}}` (a missing confirmation and a stale one are
  told apart by `stale`), the standalone page re-renders with the DS confirmation panel. Within limits
  the old path is unchanged. The decision runs in `write_transaction` after `lock_student_requests`.
- **`app.db.lock_student_requests(conn, aluno_id)`**: PostgreSQL `SELECT … FROM alunos … FOR NO KEY
  UPDATE`; SQLite relies on `BEGIN IMMEDIATE`. Lock order: student row, then the request row UPDATE.
- **Student** (new route `POST /aluno/requisicoes/limites`, `aluno_required`, CSRF): JSON in
  (activity version, event date, hours, optional own request id) → the same assessment for the
  student's own scope. `static/js/request-limit-confirm.js` intercepts the submit of Nova requisição
  and of the edit / Retificar form after `direct-upload.js` accepts it, asks the route, and when
  exceeded opens the DS dialog; Cancelar closes it (form and verified attachments untouched),
  Confirmar re-checks and submits natively with the fingerprint. The POST handlers recompute and
  refuse a missing or stale confirmation with the typed values kept (UI-B27).
- **`app/academic_attainment.py`** (new owner: effective attainment). Per student and rule: each
  semester capped at `limite_semestre`, the sum capped at `limite_total` (rows without a parseable
  event date form one capped bucket); per axis effective = Σ rules; credited = min(effective,
  target). Per student: `AxisAttainment(state, approved, effective, required, met)` for AAC / AEU
  (states from `student_hour_progress`), `overall_pct` = Σ credited / Σ targets over axes with a
  positive target (`None` when none), `complete` (`True` / `False` / `None` = unknown). Class metrics
  `turma_attainment_summary(students)`: Pendências per axis = active students whose axis applies with
  a positive target and is not met (`None` = NA when it applies to none), Finalizados = complete /
  determinable active students, `indeterminados` = active students without a known requirement.
  `axis_indicator` gains the effective hours (meter fill and "met" from effective, the number stays
  the approved hours).
- **`app/student_progress_breakdown.py`** (moved owner, §8): `_build_aluno_progresso_payload` and
  its helpers keyed by `aluno_id`; `/aluno/progresso` and Ver Aluno both call it, output unchanged.
- **Ver Aluno**: `admin_visualizar_aluno` renders `admin_aluno_overview.html` from
  `app/student_overview.py::read_student_overview` (identity, Turma, effective Matrix, turno,
  attainment, requests, breakdown); DS detail header, the Turma meta strip, a section card per block.
- **Status**: tone `partial` (`--status-partial-{bg,border,text,dot}`, olive, text ≥ 4.5:1) in the
  DS; `status_presentation.request_status_display(status, observacao)` → label and tone,
  "Retificada" when the stored status is Pendente and `student_request_edit.is_resubmitted_observacao`
  holds. Stored values, filters and counters keep reading `Pendente`.

## 4. Decisions

- D1 — Retificada is derived from the resubmission's durable first line, not a new column: no
  schema change, existing resubmitted requests read correctly, history untouched. A Pendente edit
  of a rectified request keeps that line (the administrator's reason is history, never the
  student's to delete). A later Reabrir of a decided rectified request reads Retificada again — it
  was rectified and is pending again.
- D2 — Projection counts approved hours plus the hours being proposed, the counting rule the
  administrator's refusal used; other open requests are not projected (they may be refused).
- D3 — Approval over a limit records the hours confirmed; effective attainment (D4) is what keeps
  progress honest. No truncation anywhere.
- D4 — Effective attainment caps by the request's own frozen rule (semester, then total), then by the
  axis requirement; a target of 0 is NA (UI-B50 D2); unknown never reads NA or complete.
- D5 — Finalizados divides by active students whose requirement is determinable; the indeterminate
  count is shown beside it, and "—" replaces a percentage when none is determinable. A student whose
  Matrix requires no hours on any offered axis has nothing outstanding and counts as finalized.
- D6 — Pendências / Finalizados describe the whole roster's active students, independent of the list
  filters; the three new filters apply to rows (active or not) and combine with Status.
- D7 — Turma meters and Ver Aluno place attainment on effective hours while showing approved hours;
  the student and admin dashboards are not changed (not requested; recorded in §15).
- D8 — Ver Aluno keeps its URL, endpoint and RBAC (`alunos:view`); request rows link to the existing
  request detail only for profiles that already reach it.
- D9 — The olive tone is a sixth DS tone owned by the token file, not a page palette; `info` keeps
  its meaning for access "Disponibilizado".

Open decisions: none.

## 5. Phase invariants

- Approved hours, frozen rules, effective Matrices, raw records and RBAC are never rewritten.
- One owner per rule: counting (`request_limits`), assessment (`request_limit_assessment`),
  attainment (`academic_attainment`), tone/label (`status_presentation`); templates hold no ladder,
  no limit arithmetic and no raw colour.
- Every screen not named in §1 keeps its geometry; responsive behaviour holds at 1440 and 390.

## 6. Scope

- Allowed: the owners named in §3; `app/db.py` (one lock helper); `app/views/admin/requisicoes.py`,
  `app/views/admin/alunos_turmas_cursos.py`, `app/views/aluno.py` (thin calls only);
  `app/student_request_edit.py`, `app/status_presentation.py`, `app/__init__.py` (template globals);
  the templates and CSS / JS of Requisições, processing, Nova requisição, request detail, Minhas
  requisições, Detalhes da turma, Ver Aluno; DS tokens, pills, README; `utils/messages.py` catalogue
  entries and `tests/canonical_baseline_support.py::CATALOG_LEDGER`; the route inventory baseline;
  tests; backlog, SPEC index, `PROJECT_STATE.md`.
- Protected: schema, storage, upload pipeline semantics, e-mail rules, RBAC mappings of existing
  routes, Editar Aluno.
- Planned local refactors (§8): move the progress breakdown out of `app/views/aluno.py`; move the
  admin decision onto `write_transaction`.
- Out of scope: dashboards, imports, admin create/edit of requests (record in §15), PROD.

## 7. Data & schema

No schema change. Reads only, except the decision and submission writes that already exist.

## 8. Security & RBAC

- `POST /aluno/requisicoes/limites` (`aluno_limites_requisicao`): student-only (`aluno_required`),
  CSRF-protected, reads only the caller's own requests and an activity of their own Matrix; route
  inventory and CSRF inventory updated with negative controls. No admin route added.
- The confirmation fingerprint is a check value, not a secret or a capability: it cannot authorize
  anything the caller could not already do.

## 9. Compatibility / rollout

Code only; reaches PROD only through a later owner-authorized GF1 (HOLD). Rollback: revert.

## 10. External boundaries / environment permissions

Local SQLite, local PostgreSQL (WSL PG15 / PG17) and Chromium. DEV not needed. PROD gates: none.

## 11. Evidence plan

- T1 per slice: owners (assessment, attainment, display status, summary), routes (refusal,
  confirmation, stale, cancel keeps data), mutation probes (cap removed, compensation between axes,
  stale accepted, Retificada on a reopened-without-marker request).
- T2/T3: the test files of the touched owners and pages (limit enforcement, processing, rectification,
  hour axes, Turma indicators, Ver routes, status semantics, status column geometry).
- T4: route inventory, CSRF inventory, RBAC coverage and actor matrix, message catalogue, DS
  contract and button guards, view-import guards.
- E-PG2 (slice 5): two connections approving two requests of one student over a limit — the second
  waits, then sees a stale confirmation. E-PG1 for the new route's SQL.
- E-UI: real Chromium with Inter loaded at 1440 and 390 for each slice; a local review instance with
  synthetic data for the owner (outside the repository, `D:\SGAA_tmp\acad01`).
- Full suite: not expected (no §5.1 trigger: bounded owners, no shared primitive's existing
  behaviour changes; the lock helper is new). R2 independent review before slice 5 lands.

## 12. Slices

| # | Goal | Exit evidence | Status |
|---|---|---|---|
| 1 | UI-B54 olive tone + Retificada | T1–T4, E-UI, demo | done `caa3723` |
| 2 | UI-B53 Requisições columns | T1–T4, E-UI, demo | done `f91c4c0` |
| 3 | UI-B52 attainment + UI-B55 Turma indicators and filters | T1–T4, E-UI, demo | done `4f2d81b` |
| 4 | UI-B56 Ver Aluno overview (+ breakdown owner move) | T1–T4, E-UI, demo | done `3891dde` |
| 5 | UI-B51 over-limit confirmation (admin + student) | T1–T4, E-PG2, E-UI, R2 review, demo | done `53451eb` |
| 6 | Close: SPEC closure, backlog, PROJECT_STATE | T0 | done (this close) |

## 13. Acceptance criteria

- AC1 — UI-B51 per §1, both actors, cancel keeps data, stale refused server-side, no truncation.
- AC2 — UI-B52 effective attainment per §3 / D4, mutation probes fail on cap or compensation.
- AC3 — UI-B53 column order and ellipsis with full text; other columns and interactions unchanged.
- AC4 — UI-B54 olive tone contrast ≥ 4.5:1, Retificada label / tone / eligibility.
- AC5 — UI-B55 Pendências, NA, Finalizados, indeterminate kept apart; three filters.
- AC6 — UI-B56 overview content; Editar unchanged; responsive.
- AC7 — local browser demonstration per slice with synthetic data.
- AC8 — `docs/ENGINEERING_STANDARDS.md` self-audit (§13) passes.

## 14. Phase-specific hard stops

None beyond `docs/OPERATING_MODEL.md` §7.

## 15. Deferred / known non-blockers

- Student and admin dashboards still read raw approved hours (D7).
- Admin create / edit / import of requests check no limit (unchanged).

## 16. Amendments

- A1 (2026-12-14, non-material: stricter, from the R2 review of slice 5) — The independent R2 review
  returned FAIL on the uncommitted slice 5 (B1 atomicity guard; S1 a full approval assessed the hours
  the page read; S2 the student edit assessed the typed date while the save keeps the stored one; S3
  the re-rendered student form sent itself after Confirmar without its attachments; S4 no CSRF
  negative control for the new route). Repaired before the slice landed: the approval is assessed on
  the hours re-read under the student lock and its UPDATE is guarded on the hours and date assessed
  (`LockedApproval.guard_sql`; a concurrent edit matches no row -> 409, nothing written); every
  path assesses the date it will save, and a semester limit with no readable event date is refused
  ("Informe uma data válida para o evento."); non-finite hours are refused; on a server re-render the
  dialog's primary reads "Confirmar" and only records the confirmation -- the student re-attaches and
  sends with Enviar (§3 said Confirmar submits; that still holds on the preflight path). Re-review
  PASS.

## 17. Closure

- Commits: `e865801` (freeze), `caa3723` (slice 1, UI-B54), `f91c4c0` (slice 2, UI-B53), `4f2d81b`
  (slice 3, UI-B52 / UI-B55), `3891dde` (slice 4, UI-B56), `53451eb` (slice 5, UI-B51), this close
  (E-PG1 node for the preflight route, records). Development branch, fast-forward pushed; not deployed.
- Evidence: T1–T4 per slice (commit messages); mutation probes killed per slice (slice 5: confirmation
  always matching, student refusal disabled, stale hours on a full approval, UPDATE guard removed,
  re-render auto-submit, no-op student lock). E-PG2 on PostgreSQL 15 (WSL, `127.0.0.1:54315`): the
  second approval of one student waits and its confirmation is stale; different students never wait;
  the guarded UPDATE racing an uncommitted edit waits, then matches no row. E-PG1: the student
  preflight route through `main.app` on PostgreSQL (own request, stored date, other student's 404).
  `tests/test_request_limit_confirmation_real_pg.py` 4/4. Slice 5 regression set: 1412 passed; the
  remaining failure (`test_ui_corrections_batch4` subtitle at 1440 on `/aluno/progresso`) also fails at
  `e865801`, before this phase. Full suite not triggered (no TEP §5.1 trigger, as planned in §11).
- E-UI: real Chromium with Inter loaded at 1440 and 390 per slice; the owner's local review
  instance with synthetic data is `D:\SGAA_tmp\acad01` (`serve.py 5201`, `/entrar-local`), slice 5
  renders in `D:\SGAA_tmp\acad01\out\s5`.
- Independent R2 review (slice 5): FAIL -> repaired (A1) -> re-review PASS.
- Self-audit (`docs/ENGINEERING_STANDARDS.md` §13): 1–11 yes; 12 not applicable (no schema change).
  The added flashes reuse catalogued texts; the dialog's texts are template text like the other
  dialogs; the catalogue retired the two old refusals (term -2).
- Acceptance: AC1–AC6 and AC8 met; AC7 demonstrations prepared -- owner visual acceptance of
  UI-B51…B56 pending (backlog rows stay `IN_ACCEPTANCE`).
- Findings for the owner, not changed (outside this scope): `admin_editar_requisicao`, and a student
  request on an activity without limits, accept non-finite hours (`inf`), so a later full approval
  under a limited rule returns 500 (fails safe, nothing written); the `/aluno/progresso` subtitle
  wraps at 1440 (pre-existing, above); the Deferir parcialmente button keeps the caution tone; the
  Turma list header reads "Total AE"; the Requisições list scrolls sideways at 1440; the Turma link
  in the Ver Aluno overview is underlined; the rejection-dialog browser test may be intermittent.
- Production: none in this phase (HOLD). A later owner-authorized GF1 carries it.
