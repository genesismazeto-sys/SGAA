# SGAA-EJ — Design System

The visual layer of SGAA-EJ, made explicit.

This document is **operational**: it tells you where things live, what you are
allowed to do, and how to avoid breaking the approved look of the system.

> **The current appearance is approved and is a hard invariant.**
> This design system exists to make the design SGAA-EJ *already has*
> explicit and maintainable. It is not a redesign. Changing a colour, a
> spacing value or a radius because it "looks better" is out of scope.

---

## 1. Where things live

```
static/css/
  foundation/
    tokens.css          ← every global design token. Single source of truth.
  modern-style.css      ← global app UI: reset, base, layout, forms, tables,
                          buttons, cards, list grids, print helpers.
  components/
    list-cards.css      ← list/card grids, toolbars, popovers, status badges.
                          Owns no global rule. Do not add one.
    modal.css           ← the shared modal contract (overlay/card/header/
                          body/footer). Size and placement stay per page.
    form.css            ← shared form compositions. See form-contract.md.
    detail-header.css   ← canonical detail title/supporting text/Back layout.
    select.css          ← the select picker: how every single-choice <select>
                          opens (customizable select), §2.6e. Loaded globally.
    actions-float.css   ← the floating actions bar (#pedido-actions-float).
    turma-alunos.css    ← the Turma student list ("Alunos da turma") shared by
                          Adicionar turma and Editar turma. Component tokens
                          on .alunos-wide resolve to --surface / --bg. On a
                          phone the list scrolls sideways at a readable width.
    turma-form.css      ← the Turma form's Início/fim row, shared by the same
                          two pages; start and end stack on a phone.
    auth-recovery.css   ← the authentication recovery state inside the auth
                          shell (a dead password link), §2.6f.
    auth-alert.css      ← the feedback banner of every public auth page
                          (danger / positive / info), §2.6g.
    section-card.css    ← the section card (.cfg-card head / body / footer),
                          §2.8. Loaded globally.
    actions.css         ← the button placement contract (.btn-row), §3.1.
                          Loaded globally.
    inline-progress.css ← the compact meter behind a number in a table cell
                          (.inline-progress), §2.10. Linked by the page.
    turma-meta-strip.css ← the labelled-value strip under a detail header
                          (Detalhes da turma, Ver Aluno), §2.11. Linked by the page.

templates/components/
  design_system_css.html  ← THE load-order contract. One owner, one list.
  design_system_font.html ← THE typeface: Inter (--font-sans), loaded by every
                            full document through design_system_font().
  detail_header.html      ← shared semantic markup for detail-page headers.
  auth_recovery.html      ← the recovery card of a dead password link, §2.6f.
  auth_alert.html         ← the auth feedback banner, §2.6g.
  inline_progress.html    ← the inline progress cell, §2.10.

tools/ds_css.py           ← static cascade analyser + equivalence gate.
tests/test_ds_design_system_contract.py  ← the structural gates.
```

This layout is deliberately small. It grows as CSS is repatriated out of
templates — see [Roadmap](#7-roadmap). Files are not split before there is
enough content to justify a split.

---

## 2. The contracts

### 2.1 Token contract

* Every **global** token is defined in `static/css/foundation/tokens.css`,
  inside `:root`, and **nowhere else**.
* `tokens.css` contains tokens only. No selectors other than `:root`, no
  visual rules.
* A component may own **component tokens** — for example `--imp-cols` in
  `components/list-cards.css`. These live with the component. They must never
  shadow a global token.
* **Variant tokens** are the established pattern for stateful components and
  should be preferred:

  ```css
  .badge.status-pill.status-positive{
    --status-pill-bg:#e9f5e7;
    --status-pill-text:#1f5a3c;
  }
  ```

  This is scoped overriding, not duplication. It is correct — keep doing it.

**The alert palette is one palette.** `--alert-*` in `tokens.css` holds the
owner's Alertas colours — seven background/border pairs (blue, yellow, green,
orange, red, purple, cyan) and one text colour, `--alert-text` — and is the only
palette of messages: the Alertas presets (`app/views/admin/alertas.py`
`ALERTA_COLOR_OPTIONS`, and the automatic yellow alert in `app/requisitions.py`)
equal these values, the `.flash` toasts, the auth alert (§2.6g), the
diagnostic page's error box (`.diag-alert`), and in the e-mail confirmation
of Requisições the warnings (`.req-email-warnings`, red, its link included),
the unconfirmed-resend box (`.req-email-resend`, yellow) and the recipient rows
those boxes list (blocked: red; unconfirmed: yellow) use them, and the Alertas
cards' text is `--alert-text`. Text on an alert is always
`--alert-text`, whatever the tone. Guard: `tests/test_ds_alert_palette.py` (one
owner, every copy equal, every message box on the tokens, and the boundary
below). The other colour families keep their own roles and are
not alerts and never take the alert palette: `--status-*` the status pills,
decision buttons and deadline meter; `--field-invalid-*` field validation;
`--danger-*` destructive actions, error text and error states (a file in
error); `--info-*` the selected/active highlight. In a status template the
`--status-*` names are reserved for domain status tones
(`tests/test_status_badge_semantics_ui_b02_b03.py`).

Enforced by `test_global_tokens_have_exactly_one_owner`,
`test_no_token_resolves_to_two_values_on_one_page`,
`test_tokens_file_declares_tokens_only`.

### 2.2 Cascade / load-order contract

Load order is decided in exactly one place:
`templates/components/design_system_css.html`.

```
foundation/tokens.css   →   modern-style.css   →   component CSS   →   page <style>
```

* Base templates call `{{ design_system_css(static_asset_version) }}`. Do not
  add `<link>` tags for foundation or global CSS anywhere else.
* Page-specific component stylesheets are linked from the page's own
  `{% block extra_head %}`, which always renders after the macro.
* Component stylesheets must have **disjoint selectors**. If two component
  files style the same selector, their relative order becomes load-bearing and
  the architecture has failed. `list-cards.css` and `actions-float.css` are
  currently disjoint — keep it that way.

**The typeface** has one owner too: `templates/components/design_system_font.html`
`design_system_font()` emits the Inter stylesheet and its preconnects, and every
full document (`base.html`, `base_aluno.html`, `error_page.html`, `login.html`,
`forgot_password.html`, `set_password.html`) calls it before
`design_system_css()`. A document without it renders in the system font (the
auth pages did until UI-B46). It lives apart from `design_system_css.html`
because `tools/ds_css.py` expands every macro of a file that declares `css/`
paths. Form controls on the auth pages inherit the family (`font-family:inherit`,
as `.btn` does, UI-B06), and take the DS field colours (`--text-primary`, the
placeholder `--text-tertiary`) and the brand link colour. Enforced by
`test_every_document_loads_the_typeface_from_its_one_owner`.

Enforced by `test_every_page_loads_the_token_foundation_first`,
`test_every_referenced_stylesheet_exists`.

**Cascade layers (`@layer`) are deliberately not used yet.** Partial adoption
inverts the cascade: unlayered rules beat layered ones regardless of
specificity, and 4.5k lines of CSS still live unlayered inside templates.
Revisit once template CSS has been repatriated.

### 2.3 Template CSS contract

CSS in a template is allowed only when it is genuinely unique to that one
page and used nowhere else.

If a rule is shared by two or more pages, it belongs in a stylesheet with a
named owner. The number of templates carrying `<style>` blocks is capped by a
ratchet test and may only go **down**.

Enforced by `test_templates_with_style_blocks_does_not_grow` and
`test_cross_template_duplication_does_not_grow`. The second one is the metric
that actually tracks progress: line counts barely move when duplicated rules
are written as one-liners, but the count of byte-identical declarations shared
between templates falls every time a family gets an owner.

### 2.4 Inline style contract

* `style="…"` with a **static** value is not allowed in new markup. It has no
  owner, cannot be themed, and cannot be overridden without `!important`.
  Use a component class.
* `style="…"` containing Jinja (`{{ … }}`) is legitimate when the value is
  genuinely dynamic — a computed width, a progress percentage. Prefer passing
  the value through a CSS custom property:

  ```html
  <div class="progress" style="--progress:{{ pct }}%"></div>
  ```

  so the *styling* stays in CSS and only the *data* is inline.

Enforced by `test_static_inline_style_attributes_do_not_grow`.

### 2.5 Detail-page header contract

Detail pages use `components/detail_header.html` when their page-level
navigation consists of a title, optional supporting text, and a secondary Back
link. The title and Back link share the header row at normal widths; the Back
link wraps below intentionally when the content track is narrow. Primary
actions for a page section remain with that section and are not passed into the
detail header.

### 2.6 Accessibility contract

These must not regress:

* `:focus-visible` styling stays visible and distinguishable.
* Disabled and error states keep their contrast.
* `.sr-only-focusable` (the skip link) keeps working.
* `@media (prefers-reduced-motion:reduce)` keeps disabling transitions.

**The sort control focus contract (F-7).** `#sort-field` and its direction
toggle set `outline:0` and `box-shadow:none` unconditionally, so those applied
in the focus state too: measured on all four live id families, the focused
presentation was identical to the resting one while `:focus-visible` matched. A
keyboard user had two invisible stops on every list page. The
`.input-group:has(> input, > select):focus-within` rule that rescues the search
box cannot help — an ordenar group contains only buttons.

The indicator is drawn **inside** the control, `outline-offset:-2px`. Measured
group geometry, identical on all four families: the group is 32px tall with
`overflow:hidden` and a 1px border while both controls are 30px tall, so each has
exactly 1.0px of slack top and bottom and the toggle 1.0px on the right.
Anything drawn outside the button is clipped away in full.

Everything else matches the treatment already shipped in six places (the toggle
switches, the dashboard alerta cards): `outline:2px solid` in the focus colour.
Those six hardcode `rgba(37,99,235,.35)`; **F-7 is the first consumer of
`--focus-ring-color`, the token that holds exactly that value.** Only the offset
differs, and only because of the clip above.

Specificity is load-bearing: the suppressors are `(1,0,0)` on the field and
`(2,0,0)` on the toggle, and three of the four families declare their own copies
from a page `<style>` block that loads *after* the component. The owned rule is
`:is(group) :is(control):focus-visible` at `(2,1,0)`, which wins on specificity
rather than order.

This is a focus contract for the sort controls, not a global one. The rest of
the system's focus states are unchanged, and **the broader focus-ring contrast
question is not closed by it**: the token composited over a white button surface
measures about 1.68:1, below the 3:1 non-text contrast target. That value is
inherited convention — six pre-existing `:focus-visible` rules already use the
same literal — so raising it is a colour decision for a later phase, recorded as
F5 in §8. Modal focus containment is also still open: several dialogs declare
`aria-modal="true"` without trapping focus.

### 2.6b Status column contract

For any data list/table that carries a **semantic status/situação column**
(`.badge.status-pill`, tone from `app/status_presentation.py`):

* it is the **last data column** — as far right as the row's data layout
  allows;
* the **header text and every value are centred**;
* the track reserves the width of the **largest status the column's DOMAIN
  supports**, plus the normal pill and cell padding;
* **the width does not depend on which statuses happen to be rendered.** The
  same dataset at different pages, filters or search states must not shift the
  column. A list showing only `Ativo` still reserves `Disponibilizado`;
* the track is **not flexible** and never absorbs leftover width; the
  **descriptive columns absorb the remaining space** (they own every `fr` on the
  row);
* no supported pill ever wraps;
* **the status stays in view.** When the list is wider than its box and
  scrolls sideways (§2.7), the status cell is pinned to the box's right edge
  (`position:sticky`, on screen only) and the other columns scroll under it,
  fading in over the column gap; scrolled to the end, or when the list fits,
  the cell is exactly where it always was (measured: the four lists below
  render pixel-identical where they fit). On Requisições the e-mail flag,
  which qualifies the status, is pinned with it;
* **actions are a separate contract.** The floating action bar is not a grid
  column and does not change any of the above. On hover it overlays the right
  end of its row, Status included, as it always did where the list fits.

**The pinned cell, in detail** (O2, 2026-11-20). The row is the grid
container, so the sticky cell may travel the whole row. It takes the row's
background (`inherit`, hover included) and stretches to the row's inner height
1px short of each edge, so a taller cell beneath never shows above or below it
and an inset selection ring stays visible. The fade is an `::after` just
outside the cell, over the gap; only that pseudo-element is masked, because
masking the cell itself put its text on its own compositing layer and cost it
its subpixel antialiasing. The transparent header row's cell paints `--bg`,
at `(0,4,0)` so a page's own header tint (the student list's sorted column)
still wins. Measured cost, unavoidable with sticky positioning: while a list
overflows, Chromium composites its pinned cells, and at device-pixel-ratio 1
the column-header labels then render with grayscale instead of subpixel
antialiasing; row text is unaffected, and where the list fits nothing changes.
On Requisições the flag's offset is the status track plus the gap rounded to a
whole pixel, resolved in the row's own font (the token's `ch` resolves where it
is used: at the cell's 13px, or in the bold header, it came out 11px short or
6px long). Pinned by `tests/test_request_lists_status_in_view_browser.py`.

**How to opt in.** Owner: `components/list-cards.css`.

```html
{'text':'Situação', 'class':'status-col'}          {# header #}
{'content': …, 'class':'status-col', 'badge': true, 'status_badge': true, …}
```

```css
.imp-<list>{ --imp-status-col-chars:15; }              /* domain's longest label */
.imp-<list>{ --imp-cols: … var(--imp-status-col); }    /* last track */
```

#### How the width is derived

```
--imp-status-col = chars × 1ch × (pill font-size ÷ grid font-size) + chrome
```

| Term | Value | Where it comes from |
|---|---|---|
| `--imp-status-col-chars` | per list; `15` for Acesso | character count of the **longest label the domain supports**. The only value a list supplies, and it is semantic — a fact about the vocabulary, not a width |
| `1ch` | — | one character's advance in the inherited font |
| `--imp-status-col-font-scale` | `calc(11 / 14)` | `ch` resolves at the **grid box's** font-size (`--font-size-base`, 14px) but the text is the **pill's** (11px). Omitting this over-reserves by about a third. CSS cannot divide two lengths, so it is unitless |
| `--imp-status-col-chrome` | `28px` | pill `padding 0 6px` (12) + `border 1px`×2 (2) + `::before` dot 5 + `gap` 5, plus `.cell` `padding 0 2px` (4). Read off the two owners, not measured |

`--imp-status-col` is declared on `.impressoes-cards-scroll` — the element
every `.imp-<list>` scope sits on — not on `:root`. A custom property
substitutes its `var()` references where it is declared and descendants
inherit the result, so a `:root` declaration froze every list at the default
21 characters and a list's own `--imp-status-col-chars` was silently ignored
(measured: Acesso, Reportes and Versões all rendered the 21-character track).

The residual slack is wanted, not padding: `0` is wider than the average
lowercase glyph, so N scaled `ch` still exceeds N characters of real mixed-case
text. Measured against the installed UI font, Acesso reserves ≈122px where the
longest pill needs 103–109px — **13–20px of no-clip allowance**, and 28px
narrower than the rejected `150px` it replaced.

The file-level default is `21` — `Deferida Parcialmente`, the longest label in
*any* SGAA status domain — so a list that adopts the contract without declaring
its domain over-reserves rather than silently truncating.
`tests/test_status_column_geometry_ui_b08.py` pins every number above against
its real source: the declared character count against the domain's label set in
`app/status_presentation.py`, the chrome against the pill and cell rules, and the
font scale against the two declared font sizes. A new or renamed status that
outgrows a column fails a test instead of clipping in a browser.

#### What is forbidden

* **`max-content` / `min-content` / `fit-content` / `auto`** — these size to the
  widest pill *present*, so the column moves between pages. This was the
  rejected first attempt.
* **`fr` on the status track** — absorbs the row's leftover width and drags the
  column left. This was the original defect (`minmax(150px, 0.9fr)`: flexible
  *and* a guessed floor).
* **a page-local width, alignment or status-column class**, inline centring,
  spacer elements, invisible sentinel rows or hidden pills, and JavaScript
  measurement.
* **a second notion of this column's width.** `--imp-list-min-width` is a pixel
  scroll threshold by construction; it reuses `var(--imp-status-col)` directly
  rather than restating it. An earlier round carried a separate
  `--imp-status-col-reserve:120px` beside the track — two numbers for one column
  is how they drift apart.

The shared `.cell.status-col` block owns alignment; `--imp-status-col` owns
width. That block sits at the end of `list-cards.css` and is `(0,4,0)`, so it
beats both the broad `.imp-* .impresso-card .cell{ justify-content:flex-start }`
rules above it and an equally specific `:nth-child()` — which is why the contract
needs no `!important` and no per-list `nth-child` rule.

**Adopted by:** `admin_acesso.html` (`.imp-acesso`, 15 characters),
`admin_requisicoes.html` (`.imp-req`, 21 — `Deferida Parcialmente`, which the
old `minmax(120px, 160px)` track clipped below 1920px), `admin_reportes.html`
(`.imp-reportes`, 10 — `Em análise`) and `admin_catalogo_versao_detalhe.html`
(`.imp-version-detail`, 13 — `Descontinuada`). The last two had Status before
`Data` / `Matrizes`; it is now the last column. `aluno_minhas_requisicoes.html`
(`.imp-areq`, 21) joined with O2: its page-local `minmax(164px, 1.55fr)` was a
flexible status track; its minimum width is now `calc(1048px +
var(--imp-status-col))`, 10px more than the old 1212px.

**Status is always the last column** of any table that has one. The
Banco de dados provider-log `<table>`s (`Data · Provedor · Arquivo · Tamanho ·
Erro · Status`) follow the same rule; their auto-layout + `white-space:nowrap`
last cell already fits the pill.

**Audited, not yet migrated** — six further lists carry a status pill, already
have it as the last column and fit their domain's longest label at 1280, 1440
and 1920px (measured), but still centre via per-list `nth-child` rules:
`admin_alunos` (status pill is `left`-aligned), `admin_cursos`, `admin_turmas`,
`admin_matrizes`, `admin_detalhes_curso`, `admin_detalhes_turma`. Each is a
visible change needing its own acceptance; they were deliberately not
mass-migrated.

### 2.6c Empty table/list contract (DS-EMPTY-TABLE-STATE)

For every ordinary data list/table (`impresso-card` grids and `<table>` lists):

* **rows** → the column-header row and the rows;
* **zero rows** → **only** the surface's own empty-state message — no header
  row, no column labels floating above it, never a fake
  `<tr><td colspan>` row. Each surface keeps its established wording
  ("Nenhum reporte enviado ainda.", "Nenhuma turma cadastrada.", …).

**Owner:** `templates/components/card_list.html` `collection(rows, message)`.
The caller puts its header and rows inside the call; the macro renders them only
when rows exist, otherwise `<div class="table-empty">message</div>` — the shared
`.table-empty` class in `modern-style.css` (centred, `--text-secondary`).
`components/list_table.html` applies it to its own `<table>`.

**Client-side search** (`initToolbarLiveSearch` in `static/js/toolbar-filters.js`)
honours the same contract: when the typed query leaves zero visible rows, the
column-header row is hidden with them and only the shared `.table-empty`
message ("Nenhum resultado encontrado.") shows; clearing the query brings both
back.

```jinja
{% call cl.collection(alunos, "Nenhum aluno encontrado.") %}
  {{ cl.header([...]) }}
  {% for a in alunos %}{{ cl.row([...]) }}{% endfor %}
{% endcall %}
```

The list container (`id="…-list"`, bound by page JS) stays outside the call.
**Guard:** `tests/test_ds_empty_table_state.py` — every header row and `<thead>`
in `templates/` must sit inside `cl.collection`, except four pinned tables with
a stated reason (the Banco de dados retention grid and its already-conditional
logs/history tables, the per-eixo diagnostic table, the CSV import preview, and
the unrendered `admin_turma_form.html`).

### 2.6d Field guidance and file list (UI-B23)

* **Field guidance** — `.form-note.form-note--guide` (`components/form.css`), a
  `.form-note` variant for guidance the user must read while filling a field.
  Visible whenever the field is editable — never behind hover, a tooltip or an
  icon click; information, not validation (accent tone, never
  `--field-invalid-*`). It is the grid item right after its `.form-row` (inside
  the row it would re-centre the absolute `.row-label`) and the control names it
  with `aria-describedby`. Used by Nome do evento / Data do evento.
* **File list** — `.file-list` / `.file-list-item` / `.file-list-remove`, one
  compact row per attachment under an upload `.file-card`: icon, readable name
  (a link when stored), and a real remove button named for its file. Behaviour
  (append, dedupe, remove, stored-file removal marks) is
  `static/js/comprovantes-picker.js`, enabled by `data-file-list` on the input.
* **Upload feedback in the form grid** — the direct-upload list and its status
  `.form-note` are always in the markup and are live regions. As direct
  children of `.form-cards-narrow` they are pulled up under their card like the
  guide, and while **empty** they are out of flow (`position:absolute`), so they
  hold no grid row open yet stay in the accessibility tree; `display:none` would
  drop the live region before its first announcement. Guide text is justified
  (last line start-aligned).
* **Separate failure feedback (ADMIN-FILES-01 A3; HOTFIX-UPLOAD-01)** — every
  direct-upload form (Admin → Arquivos and the three comprovante forms: Nova
  requisição, the request detail page, the Requisições modal) holds
  `<div class="direct-upload-alert" data-direct-upload-error hidden>` with
  `auth_feedback('')` (§2.6g, danger tone) after its status line. The row keeps the bare filename (`.file-list-filename`, ellipsis) and a
  state word (`.file-list-state`: Preparando… / Enviando… N% / Verificando… /
  Enviado / Não enviado — secondary, `--danger-text` when failed); the reason of a
  failure is the danger alert, the next item of the form grid (pulled up 6px like
  the status line); the status line says "Aguarde…" only while a file is still on
  its way. Remove stays on the row; retry only where it can help (not after a
  final refusal: format, size, empty, 400/413/422 at issue, `rejected` verification). The reason never
  goes into the row. Pinned by `tests/test_admin_file_formats_browser.py` and
  `tests/test_comprovante_upload_feedback_browser.py`.

### 2.6e Select picker contract (UI batch 4)

Owner: `static/css/components/select.css`, loaded on every page by the
load-order macro (last). Key guard: `static/js/select-picker.js`, loaded by
both shells. Enforced by `tests/test_ds_select_picker.py`.

**What a select does.** Where the customizable select exists
(`@supports (appearance: base-select)`), every eligible `<select>` opens an
in-page picker instead of the browser popup: anchored to its own field, at
least as wide as that field, long options wrap, it flips above the field when
the viewport has no room below (and inline when it has none to the right),
max 320px tall and never past the viewport, with `--radius`,
`--border-strong`, `--shadow-md`, `--surface`, hover `--field-hover-bg`, the
selected option on `--info-bg` / `--accent-blue`, a 2px `--focus-ring-color`
ring on the keyboard-focused option and `--text-tertiary` for disabled
options. Value, `option.hidden` filtering, keyboard, focus, `disabled`,
`required`, validation and submission are the native element's; no script
draws the list. Without the feature the `@supports` block is skipped and the
browser popup is the fallback.

**Anchoring.** A select that is the only `.control` of its `.field-card` opens
against the whole card (chip included) and exactly as wide as the card; any
other select (two controls sharing a split card, toolbars, page selects) opens
against itself and at least as wide as itself. Each card scopes its anchor
name (`anchor-scope`), so adjacent cards never share an anchor.

**Eligible.** Every `<select>` except `multiple`, a `size` list box,
`[hidden]` data carriers and `data-select-native` (a control whose
presentation script owns). Current exceptions:

| Control | Why it keeps the native popup |
|---|---|
| Turma status arrow (`.status-arrow`, Adicionar/Editar turma) | `data-select-native`: a 24px arrow trigger whose visible state is a script-synced status badge, not the select's label. |
| Substitution lists (`select[hidden][data-substitution-options]`, catalogue version detail) | Never rendered: option stores that script copies into the visible substitute select (which is enhanced). |
| Progress type selector (`#progresso-tipo`, the section title) | `data-select-native`: sized by its content once the header stacks (below ~1000px). A native select measures its widest option; a closed base-select measures its *selected* label, so the title would change width with the choice ("Acadêmicas Complementares" vs "Extensão Universitária"). No CSS can size a closed base-select to its widest option, so it keeps the native control. |

**The closed control does not change.** base-select is a different rendering
mode with its own UA defaults; each is reset to the native menulist value at
zero specificity (`:where()`), so every family's own declarations still win.
What the native menulist draws inside the box was measured in Chromium 151
and is reproduced: the label 4px in from the content edge and 1px in on the
block axis, a 10×6 chevron 3px inside the right border with its top offset
floored like the native arrow, and the label clipped 16px before the content
edge. That room is **`--select-arrow-room`**: a family that sets its own padding
adds it to its end padding — `padding:6px calc(10px + var(--select-arrow-room, 0px)) 6px 10px`
— which is 0 natively, so one declaration is right in both modes. It is
`clamp(0px, 100% - 32px, 16px)`: a percentage, so it is ignored when the
browser measures a select's minimum width (natively the arrow area is content
and ignored too) and a select squeezed to its minimum keeps the native width
(the Turma *Início* semester select, 20px at 768/640); 16px wherever the field
has room. The test
fails for any select padding rule that forgets it. The chevron is
anchor-positioned against its select but contained by the select's parent, so
the label's clip never cuts it while a scrolling ancestor still clips it with
the field (never by `.modal-body` itself: positioning the modal scroller
changes how Chromium composites it and costs the footer its subpixel text).

* `.select--plain` — a select whose page draws no chevron or its own
  (`appearance:none` natively): no chevron, no menulist inset, no arrow room.
  Turma switcher, Novo reporte, aluno Reportar.

**Keys.** A native popup swallows its keys; the in-page picker would let the
Escape that closes it reach the modal/menu handlers on the document and close
the surface too. `select-picker.js` stops key events whose target is inside an
open picker in the capture phase; the browser's own handling still runs. Once
the picker is closed, keys reach the page exactly as before.

**Measured deviation (accepted).** The chevron is a CSS mask, so a few
anti-aliasing pixels per chevron differ from the painted native arrow; boxes,
label position and clip are identical.

**Verification.** Every page with a select was rendered enhanced and with the
`@supports` block neutralised (native) at 1440/1366/1280/768/640: identical
boxes everywhere, ≤ 4 differing pixels per select (the chevron), no page-level
difference. The neutralised run is also the fallback proof; the committed test
repeats it on representative pages at 1440 and 640.

### 2.6f Authentication recovery state (AUTH-RECOVERY-01)

What a public password link (`/redefinir-senha`, `/primeiro-acesso`) renders
when it can no longer be used — invalid, expired or already used. It never
ends in a dead end: the card offers a new link at once, through the
self-service recovery (`/esqueci-minha-senha`), so no administrator is needed.

**Owner:** `templates/components/auth_recovery.html` `expired_link_card(ttl_minutes,
email)`; styles in `static/css/components/auth-recovery.css`,
linked by the page after the macro. The card is the shared auth shell
(`.login-page` / `.login-card`, with its title, form, primary button and footer
link); the component styles only what is new inside it and never re-opens the
shell (`tests/test_auth_shell_viewport_centering.py`).

Structure, top to bottom: a 64 px logo; the title "Link expirado" (no
subtitle); the danger auth alert (§2.6g) "Este link é inválido, expirou ou já
foi utilizado."; the validity paragraph; the E-mail field; the full-width
"Enviar novo link"; "Voltar para o login".

* **Validity** is the configured TTL of the link "Enviar novo link" sends —
  the public recovery always mails a reset link, whatever link was lost
  (`app.password_recovery.recovery_link_ttl`) — worded by the macro in days,
  hours or minutes, never a literal.
* **The address** is pre-filled only when the backend identifies the account
  safely (`app.password_recovery.expired_link_email`: the link expired
  untouched, at most 24 h ago, and its account may still recover); otherwise
  the field is blank and focused.
* The paragraph is justified, last line start-aligned, when it wraps (a
  phone width); "e-mail" never breaks at its hyphen (no CSS can prevent that
  break, so the macro wraps it in `.auth-recovery-nowrap`). No literal colour.

**Guard:** `tests/test_auth_recovery_expired_link.py` (behaviour, pre-fill
cases, configured validity, and the single-owner / token-only contract).

### 2.6g Authentication feedback alert (AUTH-RECOVERY-01)

The one banner of every feedback state on the public authentication pages —
`login.html`, `forgot_password.html`, `set_password.html` and the recovery
card (§2.6f). Instructions, explanatory text and field hints are never alerts.
Also the upload failure alert of every direct-upload form (§2.6d, separate failure
feedback), placed by `.direct-upload-alert > .auth-alert{margin:0}`.

**Owner:** `templates/components/auth_alert.html` — `auth_feedback(message, tone)`
and `flash_feedback(category, message)`; styles in
`static/css/components/auth-alert.css`, linked by each page after the macro.

| Tone | Used for | Icon (`components/icons.html`) | Role | Tokens |
|---|---|---|---|---|
| `danger` (default) | "E-mail ou senha inválidos.", the login throttle, set-password form errors, a dead link | `alert-circle` | `alert` | `--alert-red-*` |
| `positive` | "Senha definida com sucesso. Entre com sua nova senha." | `circle-check` | `status` | `--alert-green-*` |
| `info` | the recovery request's acknowledgement (it confirms neither an account nor a delivery), "Você foi desconectado.", the session-ended notice | `info-circle` | `status` | `--alert-blue-*` |

* `flash_feedback` maps a flash category: `error`/`danger` → danger, `success` →
  positive, anything else → info (neutral; it asserts nothing).
* Colours are the DS alert palette (§2.1): tones set `--auth-alert-bg/-border`;
  text and icon are `--alert-text` in every tone, as on the Alertas card. The
  icons are the banner's own (they say what the message is); the Alertas bell
  is not reused, because its function is different. No literal colour. Inside the auth form (`.login-form`, a flex column with its own gap)
  the banner takes no margin; elsewhere it has `16px` above and below.
* The login keeps its approved layout and logo: the banner sits in the same
  slot the message line had (after the password, before "Lembrar-me").
* Text is 13 px / 500, justified with the last line start-aligned when it
  wraps; "e-mail" never breaks at its hyphen (`.auth-alert-nowrap`, set by the
  macro). The message wording is the caller's and is escaped.
* The former `.login-feedback*` line styles are retired.

**Guard:** `tests/test_auth_feedback_alerts.py` (every state, tone mapping,
escaping, layout slot, single owner and token-only stylesheet).

### 2.7 Responsive contract

Delivered by DS-7 and the F-5/F-6 phases. The governing idea is that a rule
should measure **the box it actually lives in**, not the window: the shell eats
240px of sidebar plus 64px of padding plus the scrollbar gutter, so a viewport
number is wrong by an amount that changes with the platform.

**Supported width.** `768px` is the floor of the desktop shell and of the list
and dashboard contracts below; from 768 up nothing in this section changed
with the phone shell. MOBILE-01 compared 768 and 1366 renders pixel for pixel
with Inter loaded (identical); in the harness's fallback font the only
difference on the 80 desktop shots is the antialiasing of two letters of the
header title (a 22×8px box), because the title is now two inline runs.

**Phone shell (MOBILE-01), below 768px, supported down to 320px.** The binding
box here IS the viewport: what changes is the shell itself, so the query is
`@media (max-width:767.98px)` and it lives with the shell in
`modern-style.css`.

* The sidebar becomes a drawer. The header's menu button
  (`#app-menu-toggle`, `static/js/app-shell.js`) opens it over the content
  under the `--backdrop` scrim; Escape, the scrim or the button close it and
  return the focus to the button, and following a link closes it. Closed, the
  drawer is `visibility:hidden` (not focusable, not announced); open, the
  content (`#conteudo`) is `inert`. The button never opens it from 768 up.
* The content column takes the whole width (`.app-main` padding 16px) and the
  layout uses `100dvh`, so the browser's own bars never cover the page.
* The header shows the short name "SGAA" (`.logo-text-long` is hidden) and
  truncates the user's name before anything runs past the screen.
* The toolbar search drops its 320px floor and takes the toolbar's first row;
  the other controls wrap below it as on desktop.
* `.popover` keeps its 520px minimum only where the viewport has room for it
  (`min(520px, 100vw - 24px)`), so the sort and filter popovers stay inside
  the screen; the 12px clamp of §2.7 Popovers places them.
* Form labels still never wrap and still stack above their control (DS-7, at
  ≤720px); the `.form-note--guide` text stays justified, as approved.
* List grids (`.impressoes-cards-scroll`) keep their minimum width and scroll
  sideways inside their own box: that is the intended horizontal scroll, not
  page overflow. Nothing else may run past the viewport.

Pinned by `tests/test_mobile_shell_browser.py` (Chromium, phone emulation at
320/360/390/430, desktop shell at 768/1366).

**Forms**

* `--form-gutter` reserves the space the absolutely positioned `.row-label`
  needs to the LEFT of the form. The form's left margin is floored at that
  gutter and only centres itself when there is room to spare, so the form
  narrows rather than pushing its labels out of view. Two tuned variants exist
  as named classes: `.form-cards-narrow--gutter-wide` and
  `--gutter-compact`.
* At `max-width:720px` the gutter is released and the form is contained by its
  own track (`max-width:100%`), not by a `100vw` expression. The historical
  `100vw-32` / `100vw-64` split does not survive below 720 and is gone there.
* Label **stacking** below 720 is the DS-7 contract and is unchanged by F-5.
* Where the shipped contract requires it, form width derives from the available
  track rather than the raw viewport.

See [form-contract.md](form-contract.md) for the measured detail.

**Toolbars**

* `.app-main .toolbar`, `.filters` and `.actions` all wrap. Wrapping is
  **intrinsic / container-driven**: it fires exactly when the toolbar exceeds
  its own content box, which is `.app-track`.
* **No viewport breakpoint is responsible for toolbar wrapping.** Do not add
  one — it would have to be re-derived per platform.
* Filters and actions stay visible and in DOM order; wrap reflows in DOM order,
  so tab order is unchanged. Nothing is hidden, reordered or scrolled away.
* The `.app-main` scoping and the separate `row-gap` longhand are load-bearing:
  a bare `.toolbar{row-gap:8px}` loses to the `gap` shorthand on
  `.app-main .toolbar`, and using the `gap` shorthand here would overwrite the
  2px column gap that sets the horizontal rhythm.

**Popovers**

* Sort, filter and the actions menus share one clamp on **both axes**. Where it
  binds, the popover sits exactly **12px** inside the viewport edge; where it
  does not bind, the popover stays on its button with the usual 6px gap.
* **Both axes are clamped (F-7).** The vertical axis was previously deferred on
  the premise that "an overrun bottom edge still scrolls with `.app-main`, so it
  stays reachable". **That premise was measured and is false.** `.app-layout` is
  `height:100vh` and `.app-main` owns the scroll, so `window.scrollY` is 0 and
  the document never scrolls: `openPopover` writes viewport coordinates into an
  absolutely positioned element whose containing block is the initial containing
  block, and `openFixedMenu` writes them into a fixed one. Either way the popover
  is pinned to the *screen* while its anchor scrolls away underneath. Measured on
  /admin/acesso: scrolling `.app-main` by 120px moved the button −120px and the
  popover 0px, growing the 6px gap to 126px and leaving the overflow unchanged.
  And on the only path that reaches the control at those heights — scroll the
  toolbar into view — `.app-main` is already at maximum scroll. What was off
  screen was `#filter-apply`, `#filter-clear-all` and the destructive
  `access-action-*` items.
* **Popovers are positioned once and dismissed on viewport change.** They are not
  re-positioned while open; continuous tracking would write geometry every frame
  for a menu about to be dismissed. So a `.app-main` scroll or a window resize
  closes them. The filter popover always did this; F-7 gives sort and the actions
  menus the same contract, which is what stops them floating over unrelated
  content while still reporting `aria-expanded="true"`. Scrolls originating
  *inside* a popover are exempt — `.menu-list` and `.filter-values` are their own
  `max-height:260px` scroll panes.
* **Dimensions are measured after reveal, not from the hidden element.** Every
  opener reveals the menu before measuring it, parked at the containing block's
  origin so a shrink-to-fit box is not constrained by the edge the clamp is about
  to move it away from. `openMenu()`'s hidden-width fallback is gone: it read
  `offsetWidth` while the menu was still `display:none`, measured 0 and resolved
  to 190 against a real width of 212–395px, which is why the actions menu came to
  rest flush against the viewport edge with 0px of margin instead of 12.

  **This is not a universal claim about the final content box.** Two page-local
  consumers — `admin_reportes` and `admin_requisicoes` — call their own
  `syncItems()` *after* the opener, so the box the clamp measured can be the
  previous content state rather than the one that ends up rendered. R1 measured
  the difference (up to 115px wide, 16px tall) and reproduced no reachability
  failure: the vertical clamp does not bind on either page at any supported
  height. It is recorded as F1 in §8 and is a sync-order hardening item, not a
  defect this phase closes. The other ten consumers sync before opening.
* **One owner, four former copies.** `static/js/toolbar-filters.js` owns the
  clamp. `admin_acesso`, `admin_matrizes`, `admin_reportes` and
  `admin_requisicoes` each carried a byte-identical copy of it — with a 190 or
  200 fallback and their own literal 12s — and now call
  `openFixedMenu` / `bindDismissOnViewportChange` from the shared helpers object.
  `admin_atividades`'s per-row "more" menu is deliberately **not** in this family:
  it is a row context menu with its own 8px margin that already measures after
  reveal and already flips above its anchor.

**Dashboards**

* `.app-track` is `container-type:inline-size` with `container-name:track`. It
  is the named query container everything inside the content column measures
  against.
* Four KPI columns have a hard intrinsic minimum:

  ```
  4 × 180px + 3 × 24px = 792px
  ```

* At an actual track of **≤791px** the grid drops to 2 columns — `.kpi-grid` on
  both dashboards and `.dashboard-turma-row-kpis` on the admin dashboard.
  The threshold is the track, never the viewport.
* Two columns have their own minimum, `2 × 180px + 24px = 384px`, and every
  phone track is narrower (288px at 320). At a track of **≤383px** `.kpi-grid`
  stacks in one column (O3, 2026-11-20): before, its second column ran past the
  content column on both dashboards (+26px at 390, +96 at 320) and the page
  scrolled sideways. Its fallback, like the 791 one, is conservative: a 432px
  viewport (the phone shell's track is the viewport less 32px, less a classic
  17px scrollbar where one is drawn). Pinned by
  `tests/test_dashboard_kpi_phone_browser.py`.
* An `@supports not (container-type: inline-size)` fallback with an identical
  rule body exists for engines without inline-size container queries. Its
  viewport threshold is deliberately conservative, so it switches early rather
  than late on every platform.
* Verified on Chromium, Firefox and WebKit that `container-type:inline-size`
  does **not** make `.app-track` the containing block for absolutely or fixed
  positioned descendants — the reserved label gutter and the popover/modal
  geometry are unaffected by it.

**Content block**

* `.content-block-body` may **wrap** when its children no longer fit, instead of
  running past the card edge. `gap:16px` already supplies the row gap.

### 2.8 Section card contract (DS-CONSISTENCY-01)

A section or settings panel is the shared section card, owned by
`components/section-card.css` (the owner's reference is "Prazo de adequação"
on Configurações):

```
.cfg-card
  .cfg-card-head     .cfg-section-label (title)  ·  .cfg-chips (right)
  .cfg-card-body     the content
  .cfg-card-footer   .cfg-footer-left (.cfg-footer-note)  ·  .cfg-footer-actions.btn-row (right)
```

* Header tags are chips (`.cfg-chip`, `.is-active` for the value chip), never
  status pills (§2.9).
* Footer buttons follow §3.1: on the right on the desktop; on the phone the
  note sits on top and the buttons fill the line below.
* Multi-line notes are justified with the last line at the start.
* A page may restyle the surface (Reportar and Progresso keep their
  under-panel fill) but never redefine the anatomy. Before this phase the rules
  were copied into three templates; a new copy fails
  `test_the_section_card_is_defined_once`.

### 2.9 Chip versus status pill (DS-CONSISTENCY-01)

`.badge.status-pill` (the dotted pill, `--status-*` tones) carries a
**status** only: Pendente, Deferida, Ativo, Conectado, Em andamento. A label,
a level, a count or a tag is a chip (`.cfg-chip`): "Admin-only", "Total",
"Enviados: 3", "28 atividade(s)".

**Status tones (UI-B54).** The pill has six tones, each a `--status-*` family
in `tokens.css` and a `.badge.status-pill.status-<tone>` variant: positive,
neutral, caution, negative, info and partial. `partial` (olive, text 6.9:1 on
its background) is the partial grant, Deferida Parcialmente; `info` stays the
blue of an intermediate access step. The partial-approval decision button
(`.btn-deferir-parcial`, `modern-style.css`) takes the same olive family;
Devolver keeps `.btn-parcial` (caution). Which tone a status takes is
`app/status_presentation.py`, never a page; a request's label and tone together
come from `request_status_display`, which reads a resubmitted returned request
as "Retificada" in the Pendente tone.

### 2.10 Inline progress (UI-B50)

A number that has a requirement can carry a compact meter **behind** it, in
its own table or list cell: `components/inline_progress.html`
`inline_progress(indicator, value, required)`, styled only by
`components/inline-progress.css` (the page links it). First consumer: Total AAC
and Total AEU of Detalhes da turma.

* The number is the information and keeps the cell's formatting, colour and
  centring; the meter is supplementary: a 64 × 20 px track (`--surface`,
  `--divider` edge, `--progress-radius`) and a fill of width
  `--inline-progress`, the one inline datum: `color-mix(--brand 30%, --surface)`
  while the requirement is open, and, once it is met (`.inline-progress--met`,
  fill 100 %), `color-mix(--status-positive-dot 35%, --surface)` with the
  `--status-positive-border` edge -- the deadline meter's rule of switching to a
  status colour. Both fills stay light, so the number keeps ≥ 4.5:1 over the
  filled and the unfilled part wherever the boundary crosses it. No icon,
  percentage or animation.
* The fill is capped at 100 %; the number never is.
* Accessibility: `role="meter"` with `aria-valuenow` (capped), `aria-valuemax`
  and an `aria-valuetext` naming the approved and the required hours. No hidden
  text: the row text the list search reads stays the number.
* A requirement of zero reads "NA" with no meter; an unknown requirement shows
  the number alone. The state comes from the owner
  (`app.student_hour_progress.axis_indicator`), never from the template.
* It fits the existing 32 px row and does not change a column. The other
  meters (`.progress`, the dashboards) are not migrated to it.

Enforced by `tests/test_turma_hour_indicators_browser.py`.

The meter fills with the approved hours up to the requirement and "met"
follows them (ACAD-PROGRESS-02: every approved hour counts, including hours
approved beyond an activity's limit; each axis credits at most its
requirement); the number stays the approved hours.

### 2.11 Turma meta strip (ACAD-PROGRESS-01)

The row of labelled values under a detail header -- Detalhes da turma and
Ver Aluno -- is `components/turma-meta-strip.css`
(`.turma-header-strip > .turma-meta-cards > .turma-meta-block` with
`.turma-meta-label`, `.turma-meta-card .meta-value` and an optional
`.turma-meta-note`). A page sets only its own column tracks
(`.turma-meta-cards { grid-template-columns }`, bare class so the strip's
narrow rule outranks it). Below 760 px of strip width (phone, tablet beside
the sidebar) the values go three per row, label over value. Enforced by the
header-geometry tests of `tests/test_academic_attainment_ui_b52_b55.py` and
`tests/test_student_overview_ui_b56.py`.

### 2.12 Over-limit confirmation dialog (ACAD-PROGRESS-01, UI-B51)

Going past an activity's semester or total limit asks first, in one dialog for
both actors: `components/limit_confirmation_dialog.html`
(`limit_confirmation_dialog('admin' | 'aluno')`) on the shared modal contract
(`components/modal.css`), filled and resolved by `static/js/request-limit-confirm.js`
(`window.confirmLimitExcess(confirmation)` → `true` / `false`). The notice is the
DS alert palette's yellow banner (`--alert-yellow-*`, text `--alert-text`); each
applicable limit is a bordered block of figures (Já aprovadas, Solicitadas, A
deferir for the administrator, Total projetado, Excedente) -- one row of five
at 600 px, two columns on a phone. Buttons follow the compact-dialog rule:
centred, Cancelar first and focused, the primary confirm rightmost; full width
on a phone. Cancelar, Escape and the backdrop resolve `false` and touch nothing
on the page underneath. When the server sends a student's form back for a missing or
stale confirmation, the dialog opens with the current figures and its primary
reads just "Confirmar": it records the confirmation without sending, since the
re-rendered form starts without its attachments -- the student re-attaches and
sends with Enviar. Styles live with the rejection dialog in
`modern-style.css` (`.limit-confirmation`, `.limit-line`, `.limit-figures`).
Enforced by the geometry checks of `tests/test_request_limit_confirmation_ui_b51.py`.

---

## 3. The button contract

```
.btn.primary                 canonical primary — #003366, no elevation
.btn.primary.btn--raised     explicit raised variant — #002244 border,
                             1px shadow, 0 6px 16px hover glow
```

Both are owned by `modern-style.css`. The variant wins on **specificity**
(`0,3,0` vs `0,2,0`), not on load order, so it works regardless of which
stylesheets a page happens to include.

Use `btn--raised` when you deliberately want an elevated primary button. If you
just want the standard primary, use `.btn.primary` and nothing else.

> Before DS-3 the raised appearance was imposed by `components/list-cards.css`
> on *every* primary button of *any* page that loaded it — an accident of
> cascade order, not a decision. DS-3 preserved the rendering exactly and made
> the intent explicit. Do not reintroduce a `.btn.primary` rule in a component
> stylesheet.

### 3.1 Placement contract (DS-CONSISTENCY-01)

Owner: `components/actions.css`. A group of action buttons is a `.btn-row`:
card footers, modal footers (`.modal-footer.btn-row`), data-entry form
actions (`.form-actions.center.btn-row`) and page or section actions. The list
toolbar implements the same rules in `modern-style.css`, its owner.

**Order.** Secondary action(s) first, the primary last: the primary is always
the rightmost button and always blue (`btn primary`; `btn-primary` does not
exist in the DS and renders white).

**Desktop.** Card footers, page actions and dialogs that only show something: the buttons
together on the right (`.btn-row`). Data-entry forms (Salvar + Voltar / Cancelar): centered
(`.form-actions.center`, or `.btn-row--center`) -- **a dialog with fields to fill is a form**
(Nova requisição, Novo reporte, Novo alerta, Novo acesso, the imports…): its footer is
`.modal-footer.btn-row.btn-row--center` (owner, 2026-11-21). Spacing between buttons on the
desktop: 8px, 12px in `.form-actions`; the phone keeps the system gap. A compact choice dialog -- a short question
answered by its buttons, such as the Requisições pending-email quick actions
(UI-B49) -- centres its row too (owner, 2026-11-21):
`.modal-footer.btn-row.btn-row--center`; every other modal stays on the right.

**Phone (below 768px).** No empty space beside the buttons. Every visible
button grows from a zero basis and keeps its label as its minimum width, so:

| Buttons | Layout |
|---|---|
| 1 | the whole line |
| 2 | side by side, half each, primary on the right; one above the other (primary on top) when a label does not fit half the line |
| 3 | one line when the labels fit; otherwise the primary on top with the whole line and the other two sharing the line below |
| 4 | `.btn-row--pairs`: two rows of two, primary bottom right |

The rows wrap in reverse (`flex-wrap:wrap-reverse`), which is what puts the
primary on top. Hidden buttons (`[hidden]`) take no part, so a row may carry
mode-dependent buttons. A `<form>` that only wraps one button is transparent
to the row (`display:contents`).

**Outside the contract** (owner decision, DS-CONSISTENCY-01 D4): the back
button in a page header, header actions such as Nova versão / Criar versão /
Nova requisição, and buttons inside a row or field (Baixar, Retificar,
Adicionar comprovante, Conectar Microsoft).

Enforced by `test_ds_button_contract.py`: the static rules and a browser
contract over every page and modal at 1440 and 390px.

### No remaining load-order divergence

DS-3b finished the job. `components/list-cards.css` no longer defines `*`,
`body`, `.btn`, `.btn:hover`, `.badge`, `.toolbar` or `.toolbar .filters`.
Those duplicated `modern-style.css` and existed only so the stylesheet could
stand alone for an unrouted demo template, which was removed.

The only selectors still shared between the two files are inside
`@media print` (`body`, `.btn`, `.toolbar` → `display:none`), which is a
separate concern, not a screen-contract duplication.

`components/list-cards.css` is now what its header always claimed: list and
card grids, toolbar composition, popovers and status badges.

---

## 4. How to do common things

**Add a new page**
1. `{% extends "base.html" %}` (admin) or `base_aluno.html` (aluno). The
   foundation loads automatically.
2. If it is a list/card page, link `components/list-cards.css` from
   `{% block extra_head %}`.
3. Use existing component classes. Add page-unique CSS only if it truly is
   page-unique.

**Add a colour / spacing value**
Check `foundation/tokens.css` first. If an equivalent token exists, use it.
If not, and the value is used in more than one place, add a token. A one-off
value inside a single component may stay literal.

**Add a component**
Create `static/css/components/<name>.css`, add it to the page's
`extra_head`, and keep its selectors disjoint from other component files.
Document its variants at the top of the file.

**Style a toolbar control**
`components/list-cards.css` owns the toolbar: the input group, the chips, and
the per-control overrides for `#grp-busca-impressoes`, `#grp-ordenar`,
`#sort-field`, `#sort-toggle` and `#filter-btn`. Do not paste those into a
page. If a page genuinely needs something different, override it from that
page's own `<style>`, which loads after the component.

> Those ids are inherited from the print-shop origin of the file and mean
> nothing in SGAA. They are kept verbatim because they are the ids in the
> markup; turning them into semantic classes changes specificity from
> `(1,0,0)` and needs its own phase.

**Use a modal**
Link `components/modal.css` and use `.modal-overlay > .modal-card >
.modal-header/.modal-body/.modal-footer`. The component sets appearance and
structure but deliberately not size: give the dialog its own
`.modal-card{width;max-height}` and its own header/body/footer padding in the
page, because those legitimately differ per dialog. Never copy the core rules
into a page again.

**Change how something looks**
Stop. That is a visual change and needs product sign-off. This document
covers refactoring, not redesign.

---

## 5. Visual regression: how equivalence is proved

`tools/ds_css.py` statically resolves, for every page template, the ordered
stream of CSS declarations that page loads, and the winning declaration for
each `(at-rule context, selector, property)` triple.

Two invariants prove that a move/merge/delete refactor cannot change rendering:

* **ORDER** — the new declaration stream is a *subsequence* of the old one.
  Nothing was reordered or inserted.
* **RESOLUTION** — every `(context, selector, property)` still resolves to the
  same value, and `var()` chains resolve to the same literal.

Usage:

```bash
python tools/ds_css.py --out before.json
```

```bash
python tools/ds_css.py --compare before.json
```

**Limits — read these before trusting the result.**

* Winners are resolved **per exact selector text**, not per DOM element.
  Identical selector text implies identical specificity, so document order
  decides — which is exactly what proves *file reorganisation* safe.
* It does **not** model cross-selector competition (`.btn` vs `.toolbar .btn`).
  Any phase that changes selector text, specificity, or markup is **outside
  what this gate can prove** and needs a browser-based check.
* It does not see styles applied by JavaScript.
* A green backend test suite is **not** evidence of visual equivalence.

### 5.1 The browser gate

For anything the static analyser cannot prove — selector changes, specificity
changes, markup changes — there is a Playwright harness that renders a fixed
catalogue and compares against versioned baselines.

```bash
python -m pip install playwright && python -m playwright install chromium
```

```bash
python -m pytest tests/test_visual_regression.py --visual
```

Re-approve the current appearance (a deliberate act — it accepts whatever is on
screen as correct):

```bash
python -m tools.visual.harness
```

* **87 shots**: every admin page, every aluno page, login, 404, the filter
  popover on 8 list pages, the sort popover, focus-visible, a toast, plus the
  responsive bands added by the F-5/F-6 phases (form containment at 640/720,
  toolbar wrap at 768–1366, the popover clamp at 768/900, and the dashboard
  grids at 768–1094), plus the four F-7 states: the filter popover and the
  actions menu vertically clamped on /admin/acesso at 1366×768, the actions menu
  at 1440 (it had no baseline at any width), and the sort control's focus ring.
  The two F-7 acesso shots are the first in this catalogue where viewport
  **height** is the load-bearing dimension, which is why they carry it in their
  names.

  One caveat worth knowing: `page_admin_mensagens` renders the *source line
  number* of every message literal, computed at runtime by AST-walking the
  templates. Editing any template that carries one shifts those numbers and
  changes that baseline — F-7 moved one origin from `admin_acesso.html:1090` to
  `:1095`. It is a content delta, not a layout one, but it means that shot is
  coupled to line numbers across the whole template tree.
* **Opt-in.** Skipped unless `--visual` is passed, so the canonical suite count
  and runtime stay stable. Takes ~6 minutes.
* **Tolerance: ±1 per channel, 0 pixels beyond that.** Repeated captures are
  byte-identical; across processes the compositor occasionally rounds an edge
  pixel by 1. Measured: 5 and 7 pixels out of 1,296,000, all delta 1, all on
  rounded borders. A single pixel changing by 2 fails the gate. This is much
  stricter than a percentage-of-pixels threshold, which would let a small
  element change completely as long as it was small enough.
* On failure, a red-highlighted diff and the actual render are written to
  `tests/visual/_diff/` (gitignored).

**Determinism is engineered, not assumed:**

| Source of drift | How it is pinned |
|---|---|
| Google Fonts | blocked; falls back to the stack's next entry |
| `lucide@latest` from a CDN | served from a vendored, pinned copy in `tests/visual/vendor/` |
| Clock | `Date` frozen to 2026-06-15T12:00:00Z |
| Data | database seeded from scratch each run |
| Runtime paths | fixed directory — `/admin/banco-dados` renders them |
| pytest's runtime root | capture runs in a subprocess with `APP_*` stripped |
| Animation, caret, scrollbars | disabled via injected CSS |
| Viewport | 1440×900, `deviceScaleFactor` 1 |

**Baselines are machine-specific.** With webfonts blocked, text falls back to a
system font, so a baseline captured on Windows will not match one captured on
Linux. On a new machine, regenerate rather than treating the mismatch as a
regression.

**Coverage is not uniform.** Most `.btn.primary` instances live inside popovers
and modals that are invisible on page load — of 40 templates using
`class="btn primary"`, a naive page-only catalogue detected a change to that
selector on just 4 shots. The filter-popover shots exist specifically to close
that gap and bring it to 12. When you change a component, check that some shot
actually renders it before trusting a green run.

**`full_page=True` does not reach below the internal fold.** `.app-layout` is
`height:100vh` and `.app-main` is what scrolls, so the *document* is always
exactly viewport-height. A "full page" capture therefore captures the viewport
and nothing more, on every shot in this catalogue. A shot whose target sits
below that fold must scroll `.app-main` first — `toolbar_acesso_768` does, via
`scroll_toolbar_into_view`. Anything below the fold on every other shot is
**not pinned**.

### 5.2 The dashboard container contract

A screenshot cannot pin the container-query threshold, because the visual
harness injects `scrollbar-width:none` and so renders one scrollbar geometry
while the contract spans two. These tests sidestep it by setting the query
container's inline size directly and asserting the resulting column count:

```bash
python -m pytest tests/test_dashboard_container_contract.py --visual
```

* **7 tests**: 792 → 4 columns and 791 → 2 columns for `.kpi-grid` on both
  dashboards and for `.dashboard-turma-row-kpis`, plus a probe asserting that
  `container-type` has not become a containing block for absolute positioning.
* Same opt-in flag as the visual gate.

### 5.3 The popover reachability contract

```bash
python -m pytest tests/test_popover_reachability_contract.py --visual
```

38 tests. Neither the screenshot catalogue nor the static analyser can pin these:
one behaviour only appears after the user scrolls `.app-main` and opens a menu
whose bottom edge would fall past the viewport, the other only exists while a
control holds keyboard focus. They assert that every actionable control in an
opened popover is on screen, that resting geometry is untouched where no clamp
binds, that no popover is ever left detached from its anchor, that both sort
controls present differently when focused from the keyboard on all four id
families, and that all **eleven** actions menus clamp against their real width.

Five of those eleven sit behind `initToolbarRowSelection`, which returns
undefined when a list renders zero rows — and the demo seed produces no rows for
them. That gate predates F-7. Rather than skip five of eleven consumers, those
cases invoke the shared opener directly: since F-7 every one of these menus
reaches the viewport through that one function, so the geometry contract is still
exercised on the page's real markup.

**Know what that fallback does and does not prove.** It exercises the shared
positioning function on the page's real markup and viewport, but it bypasses the
page's own `syncMenu()` / `syncItems()` step, so for those five it measures a
content state that does not occur in production — R1 measured 305px through the
fallback against 241px through a real click on the same page. It therefore proves
the geometry function, not the consumer wiring. Adding one seeded-row end-to-end
case would close the gap; recorded as F2 in §8.

**Opt-in browser total: 132 = 87 visual + 7 dashboard container-contract + 38
popover-contract.** Static Design System gates: 11
(`tests/test_ds_design_system_contract.py`, not opt-in).

**Cross-engine status: verified.** The responsive contracts in §2.7 were
verified before publication of the responsive milestone on **Chromium
151.0.7922.34, Firefox 153.0 and WebKit 26.5** — the 792/791 container
boundary, the F-5D absolute label geometry, the F-6A2 popover clamp, and the
fixed-overlay geometry of real modals inside `.app-track`. All four passed on
all three engines.

F-7 was re-verified on the same three engines, with **full agreement and no
divergence**: the vertical clamp lands on a 12px bottom margin with zero controls
off screen; non-binding popovers keep their 5.9px measured anchor gap; sort,
filter and actions all dismiss on `.app-main` scroll with `aria-expanded`
returning to `false`; the sort controls' `outline:solid/2px/-2px` renders
unclipped and `:focus-visible` matches after a real Tab on every engine
(including WebKit); and the actions menu measures 305px — not the old 190
fallback — landing 12px inside the right edge.

The committed gates themselves still run Chromium only; re-run the cross-engine
check by hand when a responsive contract changes. Note that any such run must
work around `login()`'s navigation race, which WebKit loses 11 times in 12 (§8).

---

## 6. JavaScript-managed styles

There are ~147 places where JavaScript writes to `.style.*` or `.style.cssText`
(popover positioning, column sizing, show/hide). CSS refactors do not see them.

Rule going forward: JavaScript may set **geometry and visibility** computed at
runtime (`top`, `left`, `display`, custom properties). It should not set
colours, borders, radii, shadows or fonts — those belong to a class or a token.
Existing violations are tracked, not yet migrated.

---

## 7. Roadmap

### Completed

Ownership phases (DS) moved CSS and proved equivalence. Responsive phases
(F-5 / F-6) are the first ones that deliberately change rendered behaviour.

| Phase | Scope | Gate |
|---|---|---|
| **DS-1 ✅** | Token contract. Single owner, load-order macro, analyser + gates. | static cascade equivalence |
| **DS-2A ✅** | Playwright visual harness, 47 versioned baselines. | validated both directions |
| **DS-3 ✅** | `.btn.primary` decoupled from list context into the explicit `.btn--raised` variant. | Playwright, 47/47, zero baseline delta |
| **DS-3b ✅** | Removed the last global rules from the component file; unrouted demo template deleted. | Playwright, 47/47 |
| **DS-4 ✅** | Modal core extracted to `components/modal.css`: 27 declarations that were identical across 7 copies. The 60 that legitimately differ (width, max-height, padding, footer alignment, borders) stay as page overrides. | Playwright 58/58 |
| **DS-5 ✅** | Toolbar per-control overrides relocated: 34 declarations that were copy-pasted into 6–13 templates each (302 instances, zero divergence). | Playwright 59/59 |
| **DS-6 ✅** | Form ownership foundation. `components/form.css` created; 92 provably-shared declarations relocated; 72 look-alike declarations proven page-specific and kept. See [form-contract.md](form-contract.md). | Playwright 66/66 |
| **DS-7 ✅** | Approved form state contract: validation, disabled, read-only, required marker, 2px focus ring, and `.row-label` stacking at ≤720px. **First approved visual change.** | Playwright, 17 baselines replaced |
| **F-5B ✅** | Form widths named as tokens; redundant restatements deleted. | Playwright, zero delta |
| **F-5C ✅** | The arquivo modal takes the canonical modal form width. | Playwright |
| **F-5D ✅** | Reserved label gutter (`--form-gutter`). Fixed label clipping across the 860–1366 band on 16 of 23 label-bearing surfaces. | Playwright 70/70 |
| **F-5E ✅** | Narrow-viewport form containment: below 720 the form is bound by its track, not by `100vw`. | Playwright 72/72 |
| **F-6A1 ✅** | Toolbar wraps, container-driven, no breakpoint. Restores controls clipped from 1344px down. | Playwright 76/76 |
| **F-6A2 ✅** | Sort/filter popovers get the actions menu's horizontal viewport clamp. | Playwright 79/79 |
| **F-6B ✅** | `.app-track` becomes the named inline-size query container `track`; dashboard grids switch on the actual track at 792/791, with an `@supports` fallback. | Playwright 82/82 + 7 container-contract |
| **F-6B2 ✅** | `.content-block-body` wraps instead of running past the card edge. | Playwright 83/83 |
| **F-7 ✅** | Popover reachability on both axes, dismissal on viewport change, measure-after-reveal instead of the hidden-width fallback, and a visible `:focus-visible` ring on the sort controls. Reopened the F-6A2 vertical deferral on new evidence: the popover does **not** scroll with `.app-main`. **R1 independent review: ACCEPT, zero MATERIAL findings**; F1–F5 carried forward in §8. | Playwright 87/87 + 7 container-contract + 38 popover-contract, cross-engine PASS on Chromium / Firefox / WebKit |
| **DS-8 ✅** | Dead CSS removal with two-method consumer evidence (static class-token scan + live-DOM query across every route/viewport). 108 selectors deleted across 113 (context, selector) keys, plus the `--btn-primary-light` token and `templates/components/content_block.html`. `admin_turma_form.html` was authorized for deletion but proven **not** dead — it is scanned by `utils/messages.py`'s directory glob and contributes 3 message-catalog entries — so it was withheld and reclassified `UNROUTED_BUT_REFERENCED`. `modern-style.css` 1623→1281 lines (−21.1%); total DS CSS 2683→2333 (−13.0%). **R1 independent review: ACCEPT, zero MATERIAL findings.** | Playwright 87/87, zero baseline regeneration; cascade equivalence 0 ORDER VIOLATED / 0 RESOLUTION CHANGED / 0 RESOLUTION ADDED; cross-engine PASS on Chromium / Firefox / WebKit |
| **UI batch 4 ✅** | Select picker (§2.6e): the Atividade picker generalised into `components/select.css` for every single-choice select (73 `<select>` tags in 26 templates; 3 documented exceptions), closed controls native-equivalent, `select-picker.js` key guard, `.select--plain`. | 20 browser + static tests; enhanced-vs-native page diff at 5 widths |

The F-5/F-6 chain closed as the **responsive milestone**: R1 independent
adversarial review ACCEPT with zero material findings, and cross-engine
verification on Chromium, Firefox and WebKit (§5.2). DS-8 closed the same way.

### Not started

| Phase | Scope | Gate |
|---|---|---|
| DS-2 | Extract `foundation/reset.css` + `base.css`; give the standalone demo page an explicit foundation; remove the last duplicated base rules. | static cascade equivalence |
| — | Static `style=""` → component classes / custom properties. | ratchets |
| — | Breakpoint scale / tokens for the remaining ad-hoc viewport breakpoints. F-6 removed the viewport constant only where the binding box is the track; the rest still have no scale. | browser gate |
| — | Centralised focus contract. F-7 wired `--focus-ring-color` into the sort controls (§2.5) and proved the rest of the tab order already presents a focus state, so what remains is consolidation rather than a defect. Modals declare `aria-modal="true"` with no focus containment — that one is a real gap. | browser gate + manual a11y pass |

---

## 8. Pre-existing defects recorded, not yet fixed

This is a **register, not a work list.** Nothing here is closed by the
responsive milestone or by F-7, and none of it should be picked up incidentally
while doing something else.

**F-7 R1 review findings — carried forward, not actioned**

The independent adversarial review of F-7 returned **ACCEPT with zero MATERIAL
findings**. These five were recorded and deliberately left in the tree, so the
reviewed technical tree is exactly the tree that was accepted.

* **F1 — `NON_MATERIAL`. Sync-order in two page-local consumers.**
  `admin_reportes` and `admin_requisicoes` call `syncItems()` *after*
  `openFixedMenu()`, so the box the clamp measures can be the previous content
  state. Measured difference: up to 115px wide and 16px tall. No production
  reachability failure was reproduced — the vertical clamp does not bind on
  either page at any supported height, and the demo seed cannot reach the
  divergent state. Fix would be to move the sync above the open call, as
  `admin_acesso` and the shared helper already do. See §2.7.
* **F2 — `PRE_EXISTING_TEST_DEBT`. Consumer-wiring coverage.** Five zero-row
  actions-menu consumers are exercised through the shared opener rather than a
  seeded real click path, so their *wiring* is unproven even though the geometry
  function is. One seeded-row end-to-end case would close it. See §5.3.
* **F3 — `NON_MATERIAL`. Over-eager dismissal.** Sort/actions dismissal is
  capture-phase, so it also fires on unrelated page scrollers such as the list's
  horizontal pane. The filter popover has always behaved this way. Over-eager but
  not functionally wrong: the anchor does not move in those cases, so nothing is
  mispositioned.
* **F4 — `NON_MATERIAL`. Conditional assertion.** The `clamp_binds` heuristic in
  the contract suite gates one 12px assertion; if it ever evaluated false the
  assertion would skip rather than fail. Not triggered — all consumers bind.
* **F5 — `FUTURE_HARDENING`. Focus-ring contrast.** `--focus-ring-color`
  composited over the white button surface is approximately **1.68:1**, below the
  3:1 non-text contrast target. This is inherited Design System convention — the
  same literal six pre-existing `:focus-visible` rules already use — and not an
  F-7 implementation defect. **F-7 does not close the broader focus-contrast
  problem.**

**DS-8 — carried forward, not actioned**

DS-8 (§7) returned **ACCEPT with zero MATERIAL findings** from independent
review. These were recorded and deliberately left in the tree.

* **`admin_turma_form.html` — `UNROUTED_BUT_REFERENCED`, not dead.** It has no
  routed consumer, but `utils/messages.py::_iter_frontend_files()` scans
  `templates/**/*.html` by directory, and this template contributes 3 message-
  catalog entries. Deleting it drops the catalog 536→533; restoring it returns
  536. A name-reference check alone would have missed this.
* **The Atividades v1 template family** was likewise classified
  `UNROUTED_BUT_REFERENCED` rather than dead and was not deleted.
* **Other deferred templates need the same catalogue-aware proof before
  deletion, not name-reference analysis alone.** Measured directly:
  `admin_turma_alunos.html` contributes 1 exclusive catalog entry (536→535 if
  deleted); `list.html`, `admin_requisicao_nova.html`, `admin_curso_form.html`
  and `admin_importar_turma.html` are catalogue-neutral.
* ~~`admin_detalhes_curso.html` does not exist, yet `admin_detalhes_curso`
  renders it and `admin_visualizar_curso` redirects into it. Both live admin
  routes 500. Pre-existing functional defect, outside DS-8.~~ **FIXED / CLOSED**
  by the post-DS-8 course-detail defect fix (technical commit `7911e57`,
  governance-ledger reconciliation `63bd7e6`) — an application fix, not a
  Design System phase; recorded here only for the Design-System-relevant
  facts: the new `templates/admin_detalhes_curso.html` composes only current,
  already-live DS vocabulary (`.content-block`/`.content-block-body`/`.item`
  from `aluno_dashboard.html`'s "Resumo", `card_list.html`'s `cl.header`/
  `cl.row` from `admin_cursos.html`/`admin_turmas.html`); mechanically
  verified against the DS-8 removed-selector manifest to resurrect none of
  the 108 removed selectors or `--btn-primary-light`; adds exactly one new
  scoped rule, `.imp-curso-turmas` in `components/list-cards.css`, following
  the same no-default-`--imp-cols` pattern every other list scope already
  uses; the 87 existing baselines stayed byte-identical, and one new
  populated-state baseline (`page_admin_curso_detalhes`) raises the total to
  88; the 768px supported floor remains valid — the new page was measured at
  1440/1024/900/768 with zero horizontal overflow. Full defect record,
  including the live user path and canonical evidence, is in
  `PROJECT_STATE.md`. This entry does not reopen DS-8 or any Design System
  phase.

**Student UI batch 1 — recorded, not actioned**

* ~~**Native select popup placement (Atividade, `/aluno/nova-requisicao`).**~~
  **Resolved where supported** by a page-scoped progressive enhancement in
  that template: under `@supports (appearance: base-select)` the same
  `<select>` opens a `::picker(select)` anchored to the field card (card
  width, long names wrap, flips above and shrinks to the room available).
  Cause, for the record: Chromium sizes a native popup to its widest visible
  option and right-aligns it to the select when it would clip, so
  regulation-length names (a 464px select, a 1046px option) opened it far to
  the left. The closed control keeps the native geometry (same 33px card, text
  inset and clip, chevron position — measured against the native control).
  Residual: browsers without the customizable select (non-Chromium at the
  time of writing) keep the native popup; the keyboard model differs from
  Windows' native one (an arrow opens the list instead of changing the value
  while closed). Pinned by `tests/test_student_ui_corrections_batch1.py`.
* ~~**Direct-upload rows overflow their item.**~~ **Resolved by UI batch 2.**
  `static/js/direct-upload.js` now renders the `.file-list-item` anatomy —
  file icon / name / `.file-list-actions` — with "Tentar novamente"
  (`.file-list-action`, rotate-cw) and "Remover" (`.file-list-remove`, x) as
  24px Lucide icon buttons named for their file, the action shown by the DS
  tooltip. An error row wraps its message in the danger family instead of
  ellipsing it. Verified on all four surfaces (Nova/Editar requisição, student
  request detail, Requisições modal, Arquivos modal); pinned by
  `tests/test_ui_corrections_batch2.py`.
* ~~**Upload row label centring (admin surfaces).**~~ **Resolved by UI
  batch 3** without touching `.form-row` / `.row-label`: in the Requisições
  and Arquivos modals the upload feedback (list + status) moved out of the
  card's `.form-row` to be its next siblings in the form grid — the FILE LIST
  contract in `form.css` that the student surfaces already follow. The label
  stays centred on its card (stacked above it below 720px) whatever is
  listed; the list spans the card 6px under it; the next field is one 12px
  row-gap away. The Requisições modal hides the pair with its upload row
  outside Criar/Editar (`.form-note[hidden]`, a rule `.file-list` already
  had; no `.form-note` was ever rendered hidden before). Note: a modal
  overlay centres its dialog (`place-items:center`), so a growing list still
  shifts the *whole* dialog — label and field together — by half the
  growth; that is the shared modal primitive, not label drift. Pinned by
  `tests/test_ui_corrections_batch3.py`.

**UI batch 2 — decision buttons**

* The Requisições decision family (`.btn-action-ghost` +
  `.btn-indeferir` / `.btn-parcial` / `.btn-deferir`) moved from the
  stylesheet `admin_requisicoes.html` injects at runtime into the button
  contract in `modern-style.css`: plain `.btn` geometry and the `--status-*`
  negative / caution / positive families, with `aria-pressed="true"` as the
  selected state (filled with the family's text colour). The standalone
  Processar page uses the same family instead of turning the choice
  `.primary`. See `form-contract.md` §4.

**Ownership / dead code**

* ~~`--btn-primary-light` is defined but never used.~~ Removed by DS-8 (zero
  `var()` uses). `--focus-ring-color` is the live token — F-7 wired it into the
  sort control focus contract, §2.5.
* `templates/demo_impressoes.html` was unreachable (no route) and was removed
  in DS-3b. It was the only consumer of the `--imp-cols` print-shop default.
* `templates/aluno_minhas_requisicoes.html` defines `--col-id`, never used.
* ~~`templates/components/content_block.html` has no consumers — dead
  template.~~ Removed by DS-8. Proven catalogue-neutral first: the message
  catalog is 536 before and after its deletion.
* ~~`.form-cards-narrow--modal` is declared in `components/form.css` but
  nothing uses it.~~ Removed by DS-8. Both modals still set their width
  through their own page rules.
* 185 distinct hardcoded colour literals across 585 occurrences.
* `class="btn btn-primary"` (hyphen) appears in 5 places but `.btn-primary` is
  styled nowhere, so those buttons silently render as plain `.btn`.
* `admin_requisicoes.html` builds a `<style>` element in JavaScript and appends
  it at runtime (~50 lines of form/file-card/button CSS). It is the only place
  in the codebase that delivers CSS this way. The modal core it duplicated was
  removed in DS-4; the rest still has no owner.
* `@media print` rules live in `components/list-cards.css` and have no owner.
* **Nine rules in `components/list-cards.css` never apply** (found by O2,
  2026-11-20; not fixed). Nine `--imp-cols` blocks end in `};`: the stray `;`
  opens the next rule's prelude, so the browser drops the rule right after each
  one: `.imp-req … .req-email-cell{ padding:0; overflow:visible }`,
  `.imp-cursos .badge.status-badge{…}`, `.imp-atividades .cell.left{…}` and six
  `.impressoes-cards-scroll.imp-<list>{ width:100% … }` (Turmas, Alunos,
  Matrizes, Curso-Turmas with its margins, Arquivos, Mapeamento). Removing the semicolons
  would switch those rules on, a visible change on those lists that needs its
  own acceptance; O2's own rule restates the one property it needs.
* **The pinned-status fade is written twice** (BL-02 review, non-material; kept so
  the accepted render is the reviewed one): the `::after` fade and the header
  `--bg` rule appear once for `.cell.status-col` and once for the Requisições
  e-mail flag in `components/list-cards.css`. One selector list would own both;
  merging them needs its own pixel check. Also pre-existing: pages link
  `components/list-cards.css` without the `static_asset_version` query, so a
  change to it is not cache-busted the way the foundation files are.

**Responsive / layout**

* 16 distinct breakpoints with no scale. F-6 removed the viewport constant only
  where the binding box is the track.
* ~~**Vertical popover overflow.**~~ Fixed by F-7. The deferral's premise — that
  an overrun bottom edge stays reachable because it scrolls with `.app-main` —
  was measured and found false; see §2.7.
* ~~**`openMenu()` hidden-width measurement.**~~ Fixed by F-7, which had to
  measure the same opener for the vertical axis anyway.
* ~~**Mobile shell / C5.**~~ Fixed by MOBILE-01: below 768px the sidebar is a
  drawer and the content takes the whole width (§2.7, Phone shell). Its effect
  on the catalogue was measured (RELEASE-CANDIDATE-01, 2026-11-19) by
  capturing it at `fffee38` and `790467f`: the three shots below 768
  (`form_responsive_640`, `form_responsive_720`, `form_responsive_wide_720`)
  change to the phone shell; every other shot changes only in the title box
  above. No baseline was re-approved: see Harness below.
* ~~**Residual narrow-form geometry below the supported floor.**~~ Between the
  720 stacking breakpoint and 768 the `--gutter-wide` surfaces were squeezed
  far enough that field cards could exceed the form box. Under the phone shell
  that band has no sidebar: MOBILE-01 measured `/admin/adicionar_atividade` and
  `/admin/adicionar_aluno` at 721, 744 and 767 with no field card outside its
  form and nothing past the viewport.

**Harness**

* **The baselines are stale since August and await a decision to re-approve
  the catalogue.** From 2026-08-21 (prod-1 made `turmas.ano_inicio` and
  `semestre_inicio` required) `tools/seed_demo_data.py` could not seed the
  harness database, so the gate could not run and later approved interface
  work was never re-approved. With the seed fixed (RELEASE-CANDIDATE-01),
  all 85 captured shots already differ from their 2026-08-14 baselines before
  MOBILE-01: for example the "Backup de dados" icon, course names shown as
  formatted text, list row borders and new version-form fields. Re-approving a
  shot would accept all of that at once, so none was re-approved; doing so is
  the owner's call (`python -m tools.visual.harness`, then review every shot).
  Three baselines have no shot any more (`page_admin_catalogo_versoes`,
  `page_admin_mapeamento_legado`, `page_admin_normas_atividade`).
* A shot can be disturbed by the previous one: one full run captured
  `page_admin_arquivos` 25px taller, with the list's floating action bar shown
  below the page; it did not recur in four reruns.
* `full_page=True` cannot reach below `.app-main`'s internal fold (§5.1), so
  content below the first viewport is unpinned on every shot except
  `toolbar_acesso_768`.
* The container-contract probe checks `position:absolute` only. The
  higher-consequence `position:fixed` case is covered by the manual
  cross-engine check (§5.2), not by a committed test.
* `tools/visual/catalogue.py`'s `login()` waits for `domcontentloaded` after
  submitting, which can resolve against the pre-POST document. Chromium and
  Firefox win that race; WebKit loses it from the second browser context on.
  Harmless today because the committed gates are Chromium-only and use one
  context, but any future multi-engine or multi-context run must account for it.
