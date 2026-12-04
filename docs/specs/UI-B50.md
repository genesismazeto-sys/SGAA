# SPEC UI-B50 — Inline academic progress in Detalhes da turma

Status: CLOSED 2026-12-01; owner visual acceptance PASS 2026-12-02
(local instance, after A1); IN PRODUCTION 2026-12-04 via GF1-V20 (`1119770`,
dpl_88HNizUF7oD2frjvjXJdVjHZUyvi; record in ADMIN-FILES-01 §13)
Charter: "UI-B50 — Inline academic progress indicators" (owner requirements, 2026-12-01). In Admin →
Turmas → Detalhes da turma, the Total AAC and Total AE cells carry a compact progress indicator
behind the number. Starting HEAD `96727e7`; synthetic data only; commit and push to the development
branch; PRODUCTION HOLD.
Risk tier: R1 (presentation over an existing route and an existing read-only owner; no route, RBAC,
CSRF, schema, data or concurrency change).

## 1. Outcome

- Per student and axis, the cell shows the existing approved-hours total, formatted as before.
- Positive requirement in the student's effective Matrix: a compact meter behind the number,
  filled approved / required, capped at 100 % (183 of 160 h: full meter, number 183). Zero approved
  hours: 0 on an empty track.
- Requirement explicitly 0: "NA", no meter.
- Requirement unknown (no effective Matrix; a positive target on an axis the Matrix offers no
  activity of): the number alone, never NA, never progress.
- Everything else on the page is unchanged: columns, rows, header, toolbar, filters, sorting,
  floating actions, status pills.

## 2. Current facts (at `96727e7`)

- `app/views/admin/alunos_turmas_cursos.py::admin_detalhes_turma` sums approved hours per student
  from `list_approved_request_history` (eixo AAC / AEU) into `total_aac` / `total_ae`; sorting and
  the Status filter use those numbers. The template prints them with its `hours_br` macro in cells
  5 and 6 of the `components/card_list.html` row (32 px row, 120 px columns, 1182 px list minimum).
- The requirement authority is `app/student_hour_progress.py::read_student_hour_progress`: Matrix
  from `app.student_matrix.get_effective_matrix_for_student`, axis offered when the Matrix links an
  activity version of it, target `horas_aac_obrigatorias` / `horas_extensao_obrigatorias`
  (NOT NULL, ≥ 0 on both engines). States APLICAVEL / NAO_APLICAVEL / INDEFINIDO plus
  `inconsistencies`. Consumer: the student dashboard.
- DS: the only meter is `.progress` (6 px bar below content, dashboards). No component draws a
  meter behind a number.

## 3. Target design

- **Owner** (`app/student_hour_progress.py`): `read_student_hour_progress` is split into the
  per-Matrix computation and the per-student read, behaviour unchanged.
  `read_students_hour_progress(conn, {aluno_id: (aac, aeu)})` resolves each student through the same
  authority, reads the offered-axes catalogue once per Matrix and reports an inconsistent Matrix once.
  `axis_indicator(progress, axis, approved)` → `AxisIndicator(kind, approved, required, fill_pct,
  reason)`: `progress` (offered, target > 0, fill capped), `na` (target 0, offered or not), `plain`
  (`sem_matriz` or `matriz_inconsistente`).
- **View**: after the existing totals and Status filter, one batch read; each row gets
  `aac_indicator` / `ae_indicator`. Sorting keys unchanged.
- **DS component** (DS README §2.10): `templates/components/inline_progress.html` and
  `static/css/components/inline-progress.css`, linked only by this page; `static_asset_version`
  bumped.

## 4. Decisions

- D1 — Reuse the canonical requirement owner; no new academic rule, no hard-coded requirement.
- D2 — Owner rule: an explicit requirement of 0 reads NA even when the Matrix lists activities of the
  axis (the student dashboard keeps its own "Sem carga horária obrigatória" for that case; this
  table follows the charter).
- D3 — A positive target on an axis without activities is invalid Matrix information: the number
  alone (title explains), not the dashboard's NA.
- D4 — Accessibility through `role="meter"` and `aria-valuetext`, not hidden text, so the list
  search (row text) is unchanged.
- D5 — New component instead of reusing `.progress`, which sits below content and would change the
  cell; no other meter migrates.

Open decisions: none.

## 5. Phase invariants

- No route, RBAC, CSRF, schema, data or message-catalogue change; no other screen changes.
- Row height, column widths and every element outside the two cells keep their geometry at 1440 and
  390 (before/after geometry comparison).

## 6. Scope

- Allowed: `app/student_hour_progress.py`, `app/views/admin/alunos_turmas_cursos.py`
  (`admin_detalhes_turma` and imports), `templates/admin_detalhes_turma.html`, the two new component
  files, `templates/base.html` / `templates/base_aluno.html` (`static_asset_version`),
  `docs/design-system/README.md`, new `tests/test_turma_hour_indicators*.py`,
  `docs/backlog/UI_ACCEPTANCE_BACKLOG.md` (UI-B50 row), `docs/specs/README.md`, `PROJECT_STATE.md`,
  this SPEC.
- Out of scope: the student dashboard, the admin dashboard, other lists, academic rules.

## 7. Data & schema

None. Reads only.

## 8. Security & RBAC

No new route; the page keeps its RBAC. No user data leaves the server beyond the numbers already shown.

## 9. Compatibility / rollout

Code only; reaches production only through a later GF1. Rollback: revert the commit.

## 10. External boundaries / environment permissions

Local SQLite and Chromium only. PROD user gates: none.

## 11. Evidence

- T1 `tests/test_turma_hour_indicators.py`: 0 / 35 / 116 / 150 / 160 / 183 of 160 h; AE 0 of a
  positive requirement; AE requirement 0 (NA); three Turmas with different Matrices; no Matrix; target
  without activities; sorting and Status filter; batch read equals the single-student read; the rule
  per state. Mutation probes (cap removed; no Matrix as NA; inconsistency as NA; zero target as
  plain) each fail it.
- E-UI `tests/test_turma_hour_indicators_browser.py` (Chromium, 1440 × 900 and 390 × 844): meter
  64 × 20 inside the 32 px row and 120 px cell, number centred both ways, fill = required ratio,
  contrast ≥ 4.5:1 over fill and track, NA / plain without meter.
- Before/after screenshots and geometry outside the repository (`D:\SGAA_tmp\ui_b50`).
- T2/T3: the student dashboard hour-axes suite (owner refactor), the Turma page suites, DS contract
  and button guards, route inventory. Full suite: not triggered (no TEP §5.1 trigger: one page, one
  read-only owner).

## 12. Findings recorded, not fixed (pre-existing at `96727e7`)

- At 390 px the Turma meta strip overlaps its labels (Curso / Matriz / Turma / Período) and hides
  their values.
- At 1440 px the student list (1182 px minimum) scrolls sideways inside the content column; Status is
  cut until scrolled.

## 13. Amendments

- A1 (2026-12-02, owner review of the local instance) — The first meter (a 14 % brand tint on a
  `--surface-subtle` track) read as grey on grey: about 1.1:1 between fill and track, and a met
  requirement looked like a slightly longer pale bar. Owner approved the proposal: a white track
  (`--surface`, `--divider` edge); the open requirement fills `color-mix(--brand 30%, --surface)`;
  the met requirement (`.inline-progress--met`, fill 100 %) fills
  `color-mix(--status-positive-dot 35%, --surface)` with the `--status-positive-border` edge, the
  deadline meter's rule. The number keeps ≥ 4.5:1 over both; NA and the plain number are
  unchanged; geometry unchanged. DS README §2.10 updated; the browser test now also requires a
  visible fill (≥ 1.4:1 against the track), blue while open and green exactly when met (negative
  control: the first CSS fails it). Owner visual acceptance still pending.
