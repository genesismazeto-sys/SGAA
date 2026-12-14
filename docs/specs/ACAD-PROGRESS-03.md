# SPEC ACAD-PROGRESS-03 — Pre-release corrections after owner acceptance

Status: CLOSED 2026-12-14 (development branch, not deployed; PROD HOLD)
Charter: owner message (2026-12-14, in chat): "Owner functional and visual acceptance: PASS for UI-B51
through UI-B56, including ACAD-PROGRESS-02. Complete the remaining pre-release corrections" — the six
items of §1. Reconcile HEAD first; do not repeat corrections already implemented; preserve accepted
layouts, academic rules, authorization and historical records; targeted regression and browser
verification only; no unrelated refactoring, no unnecessary full suite; record owner acceptance,
commit, fast-forward push, return release readiness. PROD deployment HOLD.
Risk tier: R2 (charter floor of ACAD-PROGRESS-01, whose corrections these are; no schema, route, RBAC,
provider or concurrency change).

## 1. Outcome

1. Non-finite hours (NaN, ±inf, overflow such as `1e309`) are refused consistently on every existing
   path that writes a request's hours: submission, editing and approval.
2. The admin dashboard resolves the students' effective Matrices in batches, not one query per student.
3. NA, unknown and inconsistent-Matrix data stay distinct on every academic progress surface.
4. Admin → Requisições has no horizontal overflow at 1440 px.
5. Detalhes da turma says "Total AEU", not "Total AE".
6. The partial-approval decision button takes the DS olive `partial` tone of "Deferida Parcialmente".

## 2. Current facts (at `40b5f38`, reconciled)

- Hours, probed on every path (scratch harness outside the repository):
  - admin create stores `inf` / `1e309`; `nan` reaches the database and fails there;
  - admin edit refuses only by failing deeper (no explicit check);
  - student create stores `inf`, and "abc" raises a server error;
  - student edit refuses NaN / inf (422) but silently ignores a non-number;
  - the limits preflight and partial approval already refuse non-finite hours (not repeated here);
  - the spreadsheet import stores whatever `float()` accepts.
- `app.student_hour_progress.read_students_hour_progress` calls `get_effective_matrix_for_student` per
  student (ACAD-PROGRESS-02 §17 finding).
- `_progress_for_matrix` marks an inconsistent axis (positive target, no activity offered) as
  `NAO_APLICAVEL` plus `inconsistencies`. The admin surfaces read it as unknown; the student dashboard
  reads it as NA and leaves it out of the total (ACAD-PROGRESS-02 E3). The admin dashboard shows a class
  with no Matrix as "N/A" and flags applicability from targets only.
- `.imp-req` column minimums plus the Status track sum to about 1315 px (UI-B53 added "Nome da
  atividade"); a 1440 px viewport leaves about 1106 px, so the list scrolls sideways.
- `templates/admin_detalhes_turma.html` labels the column and its sort field "Total AE".
- `.btn-parcial` (caution) serves both the partial approval and Devolver.

## 3. Target design

- One parser, `app/request_hours.py: requested_hours(raw) -> float | None` — a finite number ≥ 0, else
  None. Admin create and edit, student create and edit, partial approval, the preflight and the import
  use it. Each path keeps its existing refusal message and status:
  - the student create gets the admin's "Informe um valor válido para horas solicitadas." (422 re-render);
  - the student edit refuses a submitted non-number like a non-finite one;
  - the import treats a non-finite cell like any unreadable one.
- `app.student_matrix.get_effective_matrices_for_students(conn, ids)`: the same rule as
  `get_effective_matrix_for_student`, in two chunked queries. `read_students_hour_progress` uses it.
- `app.student_hour_progress` gains the state `INCONSISTENTE`, for an inconsistent axis and for the total
  of a Matrix with one. `axis_indicator` and `app.academic_attainment` read it as unknown (unchanged
  outcome). The student dashboard shows "-" / "Matriz inconsistente" for it, beside the existing
  "Matriz não definida". The admin dashboard class card shows "—" (unknown) for an axis or total whose
  class Matrix is missing or inconsistent, and "N/A" only where the Matrix requires nothing; counts and
  percentages are unchanged.
- `.imp-req` column minimums lowered so the list fits 1106 px. Maximums are unchanged, so wider screens
  are unchanged.
- "Total AEU" in the column header and sort menu (the sort key `total_ae` unchanged).
- `.btn-deferir-parcial` (olive `partial` tone) on the two partial-approval buttons; Devolver keeps
  `.btn-parcial` (caution).

## 4. Decisions

- E1 — The student-facing unknown wording reuses the admin vocabulary ("Matriz inconsistente"); no new
  status pill, no new layout.
- E2 — Stored historical hours are never rewritten; full approval keeps reading the stored hours.

Open decisions: none.

## 5. Phase invariants

ACAD-PROGRESS-02 attainment rule; UI-B51 confirmation semantics; accepted layouts other than the four
named changes; RBAC and CSRF; `regra_snapshot_json` authority; `ENGINEERING_STANDARDS.md`.

## 6. Scope

`app/request_hours.py` (new), `app/views/aluno.py`, `app/views/admin/requisicoes.py`,
`app/student_matrix.py`, `app/student_hour_progress.py`, `app/academic_attainment.py` (docstring /
state read), `app/views/admin/dashboard.py`, `templates/aluno_dashboard.html`,
`templates/admin_dashboard.html`, `templates/admin_detalhes_turma.html`,
`templates/admin_requisicoes.html`, `templates/admin_processar_requisicao.html`,
`static/css/modern-style.css`, `static/css/components/list-cards.css`, DS docs naming these classes, and
their tests. Owner-acceptance records: backlog rows UI-B51..B56, the SPEC index, `PROJECT_STATE.md`.

## 7–10. Data, security, compatibility, boundaries

No schema or data change. Routes, RBAC and CSRF unchanged. Local and the WSL PostgreSQL lane only; PROD
HOLD.

## 11. Evidence plan

Owner unit tests (parser, batched resolver with a query count that does not grow with the roster,
states); route tests per hours path; rendered-state tests for the dashboards; browser checks at 1440 px
(Requisições fit, partial button tone), with Inter; targeted regression of the touched modules; E-PG:
the batched resolver on real PostgreSQL. Mutation probes on the parser, the batching and the state.

## 12. Slices

| # | Slice | Evidence | Status |
|---|---|---|---|
| 1 | Hours parser on every path | route tests, probe | done `0c8e2cc` |
| 2 | Batched Matrix resolution; NA / unknown / inconsistent states | owner + render tests, E-PG | done `0c8e2cc` |
| 3 | Requisições fit at 1440; Total AEU; olive partial button | browser, render tests | done `0c8e2cc` |
| 4 | Owner acceptance records and close | T0 | done (this close) |

## 13. Acceptance criteria

AC1–AC6 = §1 items 1–6, each with its evidence; AC7 no regression in the targeted set;
`ENGINEERING_STANDARDS.md` compliance.

## 14. Phase-specific hard stops

None beyond the operating model.

## 15. Deferred / known non-blockers

- D1 (pre-existing, not this phase) — `test_ui_corrections_batch4.py::test_subtitle_uses_the_free_width_
  and_wraps_only_when_it_must[1440]`: the `/aluno/progresso` subtitle wraps to two lines at 1440 px. It
  fails identically at HEAD `3be06fd` and at the PROD code `4d51b0b`; no file of this phase touches that
  page. Left for the owner (not changed: touch only what was asked).

## 16. Amendments

- A1 (non-material, R2 review) — The student edit's refusal of hours now reads "Informe um valor
  válido para horas solicitadas.", the student create's message, instead of the generic "Falha ao
  atualizar requisição." it gave NaN / inf: one message for one refusal on the student's two forms
  (§1 item 1, "consistently"). Status 422 unchanged. A submitted whitespace-only value is now refused
  the same way (it was silently ignored); an omitted or empty field still keeps the stored hours.
- A2 (non-material, R2 review) — The import reads hours with the same parser: a negative or boolean
  cell is now unreadable (0 h with the warning, as any unreadable cell) instead of being passed to the
  database's `horas_solicitadas >= 0` check.
- A3 (non-material: guards the declared change falsifies) — UI-B53's column guards pinned the old
  minimums (Aluno 160, Atividade and Nome da atividade 200 px; list 1160 px). Fitting 1440 px leaves
  794 px for the ten tracks beside Status, so Nome da atividade cannot keep 200 px with balanced
  floors (Atividade and Nome share 254 px once the other eight are at theirs); the guards now
  state the new minimums (128 / 124 / 124; list 926 px) and the browser guard also asserts no
  sideways scroll at 1440 px. Maximums unchanged. The status-in-view browser guard
  (`tests/test_request_lists_status_in_view_browser.py`) asserted the admin list still scrolls at
  1440 px; it now expects the list to fit there as at 1920 (pinning still proven at 1024 px and below).
- A4 (non-material: placement) — The admin dashboard reads each class Matrix's offered axes
  (`read_matrix_hour_progress`): one catalogue query per class, bounded by the classes, not the
  students.
- A5 (non-material, targeted R2 re-review) — §3's "Maximums are unchanged, so wider screens are
  unchanged" is approximate: below the sum of the maximums (about 1788 px of content) the spare width
  is shared from the new minimums, so at 1920 px Aluno gains and Atividade / Nome lose roughly 14-27 px.
  No track exceeds its unchanged maximum; the accepted layout's columns and order are unchanged.
- A6 (non-material: stale guard in the targeted set) — `test_label_sits_above_its_value_like_turma`
  read `.turma-meta-block` from `admin_detalhes_turma.html`; UI-B56 (`3891dde`, accepted) moved that
  rule unchanged (`gap:5px`) into `static/css/components/turma-meta-strip.css`, which the page links.
  The guard now reads the component and asserts the link. Passes at PROD `4d51b0b`, failed from
  `3891dde`; no runtime change.

## 17. Closure

- Commits: `3be06fd` (freeze), `0c8e2cc` (slices 1-3), this close (slice 4: owner acceptance of
  UI-B51..B56 PASS 2026-12-14 recorded in the backlog, the SPEC index and `PROJECT_STATE.md`).
  Development branch, fast-forward pushed; not deployed (PROD HOLD).
- Evidence before the fix: admin create stored `inf` / `1e309` and failed on `nan`; student create
  stored `inf` and returned 500 on `abc`; student edit ignored `abc`; Requisições scrolled sideways at
  1440 px (1347 / 1106).
- AC1: `tests/test_request_hours_acad03.py` (23). AC2-AC3: `tests/test_progress_states_acad03.py` (6),
  `tests/test_aluno_dashboard_hour_axes.py` (10), E-PG `tests/test_student_matrix_batch_real_pg.py`
  (2, PostgreSQL 15). AC4-AC6: `tests/test_requisicoes_columns_ui_b53.py`, render tests. Mutation
  probes killed: parser without `isfinite` (12), per-student resolver (1), inconsistent read as NA (3),
  admin unknown flag off (1), resolver without curso match (1), without `turma_id IS NULL` (1), old
  partial class (1), "Total AE" (1).
- E-UI (Chromium, Inter, `D:\SGAA_tmp\rc03\out`): Requisições at 1440 doc overflow 0, list 1106 / 1106,
  1920 at maximums, 1280 scrolls with Status pinned; partial button olive idle and pressed, Devolver
  amber; student dashboard "Matriz inconsistente"; admin dashboard dash for missing / inconsistent
  Matrix; Detalhes da turma "Total AEU".
- AC7: targeted regression, 126 modules, one isolated pytest process each (APP_* paths and TEMP on
  disposable scratch, isolation asserted first, project fingerprint checked after every module):
  1,778 passed, 52 skipped, 3 failed -> two guards repaired (A3, A6; rerun 25 passed), one
  pre-existing (D1, fails at `3be06fd` and at PROD `4d51b0b`). Full suite not triggered (no TEP §5.1
  trigger).
- R2: independent review FAIL (M1 guards pinning old minimums; M2 unrecorded message change) ->
  repaired (A1, A3) -> targeted R2 re-review PASS on both, non-material notes recorded (A1, A3, A5) and
  the empty / whitespace edit cases added to the tests.
- Custody incident H4 during the first review: a scratch plugin outside `tests/` migrated the
  repository `database.db` (v12 -> v20, synthetic root admin added). Preserved as is by owner order;
  the custody frozen source is intact and the C14 contract unaffected (`PROJECT_STATE.md`). Reviewer
  briefs now carry the isolation fence used for AC7.
- R1 self-review: no schema, route, RBAC or CSRF change; academic rules (ACAD-PROGRESS-02) and stored
  hours unchanged (E2); accepted layouts kept except the declared 1440 fit (A3, A5).
  `docs/ENGINEERING_STANDARDS.md` §13: 1-11 yes, 12 not applicable.
- Acceptance: AC1-AC7 met; release readiness: code ready for a GF1 qualification, PROD HOLD.
