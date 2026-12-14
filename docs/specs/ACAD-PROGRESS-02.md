# SPEC ACAD-PROGRESS-02 — Attainment capped per student and axis (follow-up decision)

Status: CLOSED 2026-12-14 (frozen the same day); development branch, not deployed (PROD HOLD); owner visual acceptance pending
Charter: owner follow-up product decision (2026-12-14, in chat), correcting ACAD-PROGRESS-01 UI-B52:
"The original charter wording was ambiguous. The intended cap is per student and applicable academic
axis, not per activity." Smallest cohesive correction, targeted verification, browser demonstration; no
unrelated refactoring, no unnecessary full suite, no production deployment.
Risk tier: R1 (attainment arithmetic and its presentation; no schema, route, RBAC, provider or
concurrency change).

ACAD-PROGRESS-01 (CLOSED) stays as historical evidence; this SPEC supersedes its D3 / D4 cap rule.

## 1. Outcome

The owner's decision, verbatim:

- Every valid, explicitly approved hour contributes to academic attainment, including hours approved
  beyond an activity's semester or total limit.
- Activity limits remain warning and confirmation thresholds.
- Cap each student's effective contribution at the applicable AAC or AEU requirement for percentage
  and aggregate attainment calculations.
- Never allow compensation between students or academic axes.
- Preserve and display actual approved hours without truncation.
- Use one authoritative attainment calculation across student and admin dashboards, class details,
  finalized indicators, completion filters and Ver Aluno.
- Preserve NA and unknown-data distinctions.
- Remove or correct the misleading warning that progress only considers hours within activity limits.

Example: limit 40 h, approved 50 h -> the student's axis counts 50 h (up to its requirement).

## 2. Current facts (at `02593e3`)

- `app/academic_attainment.py::effective_hours_by_axis` caps each frozen activity rule per semester and
  in total (UI-B52 as built); `met`, `credited`, `overall_pct` read those capped hours.
- `app/student_hour_progress.py`: per-axis `pct` is approved / target capped at 100; the total `pct`
  divides the sum of approved hours by the sum of targets, uncapped per axis (one axis's surplus
  covers the other's shortfall, and it can pass 100 %). `AxisIndicator.effective` /
  `capped_by_limits` and `components/inline_progress.html` ("h dentro dos limites") show the per-activity
  cap; the over-limit dialog's notes say progress counts only hours within the limits.
- `app/views/admin/dashboard.py::_build_admin_dashboard_turma_cards` computes class percentages from
  pooled raw hours over `meta x students` (one student's surplus covers another's shortfall) and the
  attainment distribution from AAC + AEU together over the summed target (compensation between axes).

## 3. Target design

- **One arithmetic owner**: `app.student_hour_progress.AxisProgress.credited` = min(approved, target)
  for an axis with a target; the axis `pct` and the total `pct` are credited / target (rounded down),
  so the total is Σ credited / Σ targets over the axes with a target. `completed` stays the actual
  approved hours (displayed untruncated).
- **`app.academic_attainment`** reads it: no per-activity cap (`effective_hours_by_axis` becomes the
  approved hours per axis); `AxisAttainment.credited` / `met` / `StudentAttainment.overall_pct` come
  from the student's `HourProgress`; unknown (no Matrix, inconsistent Matrix) and NA rules unchanged.
- **Indicators**: `AxisIndicator` fills its meter with the approved hours (capped at 100 %);
  `effective` / `capped_by_limits` and the "dentro dos limites" meter text are removed.
- **Admin dashboard**: per class, AAC / AEU / Total percentages = Σ credited / Σ requirements over
  the class's students whose axis applies (per student, through `read_students_attainment`; each
  student's effective Matrix); Total Geral sums the same over the classes; the distribution chart
  places each active student by their `overall_pct`. Displayed hours, applicability flags (the class
  Matrix) and populations (all students for the percentages, active students for the chart) are
  unchanged.
- **Dialog notes**: corrected -- confirmed hours count in full toward the student's progress, which
  credits at most each axis requirement (admin); the student's note drops the sentence.

## 4. Decisions

- E1 — The cap is the student's axis requirement only (owner decision above). Activity limits are
  thresholds for the UI-B51 confirmation, never for counting.
- E2 — The dashboards keep their populations, applicability source and displayed hours; only the
  attainment arithmetic moves to the owner (no compensation between students or axes).
- E3 — The student dashboard keeps its states (an axis the Matrix does not offer reads NA there, as
  before); unifying its inconsistent-Matrix state with the admin "unknown" is not part of this
  decision (§15).

Open decisions: none.

## 5. Phase invariants

- Approved hours, frozen rules, Matrices and records are never rewritten; displayed hours untruncated.
- One owner for the attainment arithmetic (`student_hour_progress` credited / pct, read by
  `academic_attainment`); templates hold no attainment arithmetic.
- NA and unknown never collapse into each other or into completion.

## 6. Scope

- Allowed: `app/student_hour_progress.py`, `app/academic_attainment.py`, `app/student_overview.py`,
  `app/views/admin/alunos_turmas_cursos.py`, `app/views/admin/dashboard.py` (attainment arithmetic
  only), `templates/components/inline_progress.html`, `templates/components/limit_confirmation_dialog.html`,
  `templates/admin_detalhes_turma.html`, `templates/admin_aluno_overview.html` (macro arguments /
  titles), tests, DS README wording, backlog, SPEC index, `PROJECT_STATE.md`.
- Protected: UI-B51 confirmation semantics, schema, RBAC, routes, layouts.

## 7. Data & schema

None.

## 8. Security & RBAC

Unchanged.

## 9. Compatibility / rollout

Code only; not deployed (PROD HOLD). Rollback: revert.

## 10. External boundaries / environment permissions

Local SQLite and Chromium; no PostgreSQL-specific SQL is added.

## 11. Evidence plan

- T1: owner arithmetic (over-limit hours count; per-axis cap; no compensation between axes in the total
  or between students in a class; NA / unknown kept apart) with mutation probes (activity cap restored,
  total uncapped per axis, class pooled).
- T2/T3: student dashboard, Detalhes da turma, Ver Aluno, admin dashboard, UI-B51 dialog tests.
- T4: DS guards. Full suite: not triggered (no TEP §5.1 trigger).
- E-UI: real Chromium with Inter at 1440 on the local review instance (`D:\SGAA_tmp\acad01`).
- R1 structured self-review.

## 12. Slices

| # | Goal | Exit evidence | Status |
|---|---|---|---|
| 1 | Per-student, per-axis cap across every attainment surface; dialog wording | T1–T4, E-UI, demo | done `c0596ff` |
| 2 | Close | T0 | done (this close) |

## 13. Acceptance criteria

- AC1 — Hours approved beyond an activity limit count toward the axis, up to its requirement.
- AC2 — No compensation between axes (student total) or students (class aggregates).
- AC3 — Student dashboard, admin dashboard, Detalhes da turma (meters, Pendências, Finalizados,
  filters) and Ver Aluno read the same arithmetic.
- AC4 — NA / unknown unchanged; displayed approved hours untruncated.
- AC5 — No text claims progress counts only hours within activity limits.

## 14. Phase-specific hard stops

None beyond `docs/OPERATING_MODEL.md` §7.

## 15. Deferred / known non-blockers

- The student dashboard shows an axis of an inconsistent Matrix (target without activities) as NA and
  computes the total without it, while the admin surfaces read that student as unknown (E3).

## 16. Amendments

- A1 (2026-12-14, non-material: placement) — The R1 self-review found the class sums (credited over
  required per class, the total counting only students with a known requirement) written in the
  dashboard view; they moved into `app.academic_attainment.summed_attainment`, the percentage into
  `app.student_hour_progress.credited_pct`, before the slice landed.

## 17. Closure

- Commits: `11754e7` (freeze), `c0596ff` (slice 1), this close. Development branch, fast-forward
  pushed; not deployed.
- Evidence: owner tests (every approved hour counts beyond activity limits; per-axis credit; no
  compensation between axes or students; unknown out of totals; NA / unknown); Detalhes da turma
  meter; student dashboard total; admin dashboard aggregates; dialog wording. Mutation probes killed:
  activity cap restored (3 failures), total uncapped per axis (4), class pooled (2). Regression set
  388 passed (10 opt-in `--visual` skips). Full suite not triggered (no TEP §5.1 trigger).
- E-UI (Chromium, Inter, 1440; `D:\SGAA_tmp\acad01\out\ap02`): a student over a 40 h semester limit
  (30 h approved) asks and confirms 15 h; the administrator confirms and approves; Detalhes da turma,
  Ver Aluno (AAC 125, Geral 64 %) and the student dashboard (125/160 h, 78 %) count all 15 h; the
  PPA-T11 dashboard card reads AAC 66 %, AEU 57 %, Total 63 %, matching an independent per-student
  count (pooled hours would read 71 / 61 / 68 %).
- R1 self-review against A–E: A runtime outside §1 unchanged (hours shown, populations,
  applicability flags, UI-B51 semantics); B no route / RBAC / CSRF change; C scope as §6; D one
  arithmetic owner (A1 repaired the one lapse); E tests fail on each defect (probes above).
  `docs/ENGINEERING_STANDARDS.md` §13: 1–11 yes, 12 not applicable.
- Findings for the owner, not changed: the admin dashboard shows a class whose Matrix is unknown (no
  Matrix) as "N/A" -- its applicability flags come from the class Matrix (E2), so unknown reads as
  NA there; and E3 (§15). The dashboard now resolves each student's effective Matrix (one query per
  student, the offered axes once per Matrix), as Detalhes da turma does per class.
- Acceptance: AC1–AC5 met; owner visual acceptance pending.
