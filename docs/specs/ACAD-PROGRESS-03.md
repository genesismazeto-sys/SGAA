# SPEC ACAD-PROGRESS-03 — Pre-release corrections after owner acceptance

Status: FROZEN 2026-12-14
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
| 1 | Hours parser on every path | route tests, probe | planned |
| 2 | Batched Matrix resolution; NA / unknown / inconsistent states | owner + render tests, E-PG | planned |
| 3 | Requisições fit at 1440; Total AEU; olive partial button | browser, render tests | planned |
| 4 | Owner acceptance records and close | T0 | planned |

## 13. Acceptance criteria

AC1–AC6 = §1 items 1–6, each with its evidence; AC7 no regression in the targeted set;
`ENGINEERING_STANDARDS.md` compliance.

## 14. Phase-specific hard stops

None beyond the operating model.

## 15. Deferred / known non-blockers

## 16. Amendments

## 17. Closure
