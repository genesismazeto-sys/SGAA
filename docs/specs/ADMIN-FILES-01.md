# SPEC ADMIN-FILES-01 — Editable document formats for Admin → Arquivos (schema v20)

Status: CLOSED 2026-12-02; IN PRODUCTION 2026-12-04 (GF1-V20, `1119770`, dpl_88HNizUF7oD2frjvjXJdVjHZUyvi, schema v20)
Charter: owner request "ADMIN FILES FORMAT REGRESSION" (2026-12-02). Admin → Arquivos → Novo Arquivo
must accept editable institutional documents (Word, Excel, PowerPoint, legacy Office, OpenDocument,
Google Docs exports) besides PDF and images; comprovantes keep PDF / PNG / JPEG. Owner decisions
2026-12-02: build schema v20 and prepare the production migration run soon (PRODUCTION HOLD until
qualification); a broad document allowlist ("no point restricting"), within the charter's limits of
no unrestricted upload and no executable content. Starting HEAD `3bff204`.
Risk tier: R2 (schema change; upload validation widened behind the unchanged ARQUIVOS RBAC).

## 1. Outcome

- Novo Arquivo / Editar Arquivo accept PDF, PNG, JPEG, DOCX, XLSX, PPTX, ODT, ODS and ODP, up to
  the existing 16 MiB (A2: DOC / XLS / PPT deferred). The file is decided by its bytes and must
  match its extension.
- The Tipo column shows the original extension (DOCX, XLSX, …), as it already does for PDF.
- A student with access downloads a visible file byte-identical under its original name and
  extension; Visualizar of a type a browser cannot show inline downloads it under that name.
- Comprovantes (student and admin request uploads) are unchanged: PDF / PNG / JPEG only, enforced
  by the client, the server, the upload intent and the database.

## 2. Current facts (at `3bff204`)

- Since the clean baseline (`dea3de5`, 2026-05-29) admin files accepted only PDF / PNG / JPEG
  (`ALLOWED_ATTACHMENTS`, then `app.file_validation`); the storage migration (S3-B) carried that
  list unchanged. The owner's report calls it a regression; the repository shows it never accepted
  other formats.
- The list is enforced in: `templates/admin_arquivos.html` (accept), `static/js/direct-upload.js`
  (one map for both purposes), `app/storage/arquivo_documents.py` (intent issue),
  `app/storage/request_documents.py::_verify_stored_object` (shared verification), and the schema:
  `storage_objects.mime_type` and `storage_upload_intents.declared_mime_type` CHECKs
  (`BUSINESS_DOCUMENT_MIME_TYPES`) and the `admin_arquivos` custody triggers, on SQLite
  (`app.prod1_storage_ddl`, `app.prod1_document_custody_ddl`) and PostgreSQL (`app.pg_schema`).
- `app/docx_validation.py` validates the v19 activity DOCX templates (OOXML, no macros, no active or
  external content).

## 3. Target design

- **Format owner** `app/admin_file_formats.py`: the admin-file extension → MIME map, the content
  validator `validate_admin_file(content, mime)` and its refusal codes. PDF / PNG / JPEG
  through `app.file_validation`; OOXML through a generalized `app.docx_validation` package check
  (same rules, per-kind main content type; `validate_docx` unchanged); OpenDocument through the ZIP rules plus the ODF `mimetype` entry (Basic / Scripts macro
  folders and encrypted packages refused; an embedded OLE object is read by a bounded Compound
  File directory reader).
- **Purpose-aware pipeline**: the intent issue and the stored-object verification choose the
  comprovante or admin-file rules by intent purpose; the JS client chooses its map by
  `data-direct-upload-purpose`; the admin input's `accept` lists the admin formats.
- **Download**: an admin file whose type is not PDF / PNG / JPEG is always served as a named
  attachment (signed URL with download name, or `Content-Disposition: attachment`).
- **Schema v20**: `BUSINESS_DOCUMENT_MIME_TYPES` becomes the admin-file set;
  `storage_upload_intents` gains `CHECK(purpose='admin_arquivo' OR declared_mime_type IN
  (PDF, PNG, JPEG))`; the canonical (`supabase`) branch of the `admin_arquivos` custody rule accepts
  the admin-file set (legacy `google` / `local_legacy` branches and every `requisicao_arquivos` rule
  unchanged). SQLite rebuilds the two storage tables (scratch copy, rows and AUTOINCREMENT counter
  proven unchanged, foreign keys off as in v15) and replaces the two ARQUIVOS triggers; PostgreSQL
  `upgrade` replaces two CHECKs, adds one and replaces `fn_admin_arquivos_custody`, from the exact
  v19 contract, in one transaction.

## 4. Decisions

- D1 — No rename or conversion of a `.gdoc` / `.gsheet` link file (it holds no document); Google
  Docs files are uploaded as their DOCX / XLSX / PPTX / PDF / ODF export.
- D2 — Macro-capable variants (`.docm`, `.xlsm`, `.pptm`, templates), Excel 4.0 macro sheets, DDE
  links and Word DDE fields, program actions, ODF script / macro URLs and DDE, packaged OLE files
  (also inline in ODF) and executables stay refused, judged on parsed XML values; an embedded Office
  package (a chart's workbook) is admitted only when it passes the same rules, one level deep.
  Worksheet cell parts and shared strings are not value-scanned (bulk data, none of the constructs).
- D5 — Legacy binary Office (DOC / XLS / PPT) is not an admin-file format in this release (A2):
  macros kept inside a legacy main stream cannot be detected without parsing the binary formats, and
  the owner does not accept relying on Office Protected View. DEFERRED: legacy support needs a
  binary-format macro detector (or conversion) and its own SPEC.
- D3 — `BUSINESS_DOCUMENT_MIME_TYPES` widens; the comprovante restriction stays at the request
  tables' triggers (unchanged) and at the new intent CHECK.
- D4 — The production migration is a separate, owner-authorized GF1 run (pre-migration generation,
  restore drill, upgrade, daily governed task moved to the v20 worktree).

Open decisions: none.

## 5. Phase invariants

- No visual change; no route, RBAC, CSRF or visibility change; every existing file, row and counter
  is preserved by the migration; UI-B50 untouched.

## 6. Scope

- Allowed: the modules named in §2–§3, `app/prod1_schema.py`, `app/pg_schema.py`,
  `app/db_maintenance.py`, `app/pg_migrate_from_sqlite.py`, new `app/prod1_admin_file_formats_ddl.py`,
  `app/prod1_admin_file_formats_v20.py`, `app/prod1_document_templates_v19.py` (its migration now
  validates its own frozen contract), `app/storage/upload_intents.py`, `app/docx_validation.py`
  (opt-in hooks; `validate_docx` unchanged), `app/views/admin/arquivos.py`, `app/views/aluno.py`
  (Visualizar disposition only), `templates/base.html` / `templates/base_aluno.html`
  (`static_asset_version`), the version pins and revert chain of the test suite, new tests,
  `PROJECT_STATE.md`, `docs/specs/README.md`, this SPEC. `app/storage/object_backup.py` follows the
  widened set through the shared constant without an edit.
- Out of scope: comprovante rules, the activity DOCX templates' behaviour, the Supabase bucket
  configuration (verified, not changed, unless it refuses the types: then a gated DEV/PROD action).

## 7. Data & schema

prod-1 v19 → v20 on both engines, declared above; no backfill, no row change.

## 8. Security & RBAC

Unchanged routes and permissions. Content validation never trusts the name or browser type; bounded
parsing (entry count, expansion ratio, sizes, sector chains); `nosniff` and attachment disposition.

## 9. Compatibility / rollout

Development branch only. PROD: GF1 with the v19 → v20 upgrade, after owner authorization.
Rollback before the upgrade: revert; after it: restore the preserved pre-migration generation.

## 10. External boundaries / environment permissions

Local SQLite, local real PostgreSQL 15, Chromium. DEV Supabase read-only bucket check. PROD: none in
this phase.

## 11. Evidence

- T1 new `tests/test_admin_file_formats.py` (detector accepts each format, refuses macros, packaged
  objects, executables, mismatches, renamed files; comprovante path still refuses DOCX) and
  `tests/test_schema_v20_admin_file_formats.py` (v19 → v20 keeps rows and counters, tampered
  predecessor refused, DB refuses a DOCX comprovante and accepts a DOCX admin file).
- E-PG1: PostgreSQL v19 → v20 upgrade, provisioned v20, the same DB verdicts.
- E-UI: real Chromium upload of a DOCX through Novo Arquivo, listed as DOCX, downloaded
  byte-identical by a student; DOCX refused as a comprovante.
- T2/T3 per TEP: schema-version pins, storage, ARQUIVOS and comprovante suites.

## 12. Amendments

- A1 (2026-12-02, non-material: stricter) — The independent R2 review returned FAIL on `71b5896`
  (MATERIAL: Excel 4.0 macro sheets in XLSX; packaged OLE files inside ODF). Fixed in `070db93`,
  `d4a9aad` (checks on parsed XML values, inline ODF OLE) and `1154d77` (bounded memory, Word DDE
  fields, ODF macro listeners); targeted recheck PASS on `d4a9aad`.
- A2 (2026-12-02, owner decision, material and decided by the owner) — DOC / XLS / PPT removed from
  the admin-file set and from the v20 domain at every layer (validator, schema constant and both
  engines' CHECKs / custody function, browser map, input `accept`); legacy support deferred (D5).
  v20 was never applied outside test databases, so the v20 contract is amended in place.
- A3 (2026-12-02, owner charter "ADMIN-FILES-01 — UPLOAD ERROR FEEDBACK", non-material: presentation
  of the same states) — In Novo Arquivo a failed upload printed "<filename> — <reason>" in red inside
  the file row and kept "Aguarde a conclusão do envio do arquivo." under it. Now the row keeps the
  bare filename and a separate state word (Preparando… / Enviando… N% / Verificando… / Enviado /
  Não enviado, the last in `--danger-text`; the row keeps its danger border and its remove button;
  "Tentar novamente" only where a retry can help -- an interruption, a network or storage failure --
  not after a final refusal: unsupported, empty or oversized file, a 400 / 413 / 422 at issue, a
  `rejected` verification); the reason is the DS danger alert (`components/auth_alert.html` `auth_feedback`,
  `--alert-red-*`, `role="alert"`) as the next item of the form grid; "Aguarde" shows only while a
  file is on its way. Opt-in by markup (`[data-direct-upload-error]`): only Admin → Arquivos has it,
  so the comprovante forms keep their current feedback (listed for the owner, not changed). Card,
  list, labels, fields, buttons and modal width unchanged (before/after geometry at 1440 and 390).
  Added scope: `static/js/direct-upload.js`, `templates/admin_arquivos.html`,
  `static/css/components/form.css` and `auth-alert.css` (placement rules only, no colour),
  `docs/design-system/README.md`. Evidence: `tests/test_admin_file_formats_browser.py` (DOCX upload,
  macro refusal by verification, unsupported format, storage failure, retry; alert colours equal the
  alert tokens; negative control: the previous client fails both admin tests). Focused TEP batches
  (logging plugin on): catalogue 197, upload UI 81, S3-A 69, reclassification 35, storage / DS /
  alert 286 -- all pass. The one browser failure of the first focused run
  (`test_request_reclassification.py::test_a_student_corrects_the_activity_on_the_real_edit_form`,
  `document.body` read during the redirect, under memory pressure) is class C: the test is unchanged
  since `f559e3d`, passed 5/5 alone and in its file; recorded, not changed.
- Process deviation (recorded, not hidden) — `docs/OPERATING_MODEL.md` §8 requires the R2
  independent review BEFORE the risky slice lands. Slice 1 (`71b5896`, schema v20) was pushed to
  the development branch before the review ran; the review then found two MATERIAL defects, fixed
  before any deployment. No production or DEV state was affected. Remedy for later phases: the R2
  review runs on the local commit before `git push`.

## 13. Closure

```
DELTA-QUALIFIED
against:      T5 71b5896 (D:\SGAA_tmp\admin_files01\t5_junit.xml: 7104 passed, 12 class B fixed in
              af44ba7, 165 opt-in skips, no class D)
delta:        070db93, d4a9aad, 1154d77 (validator hardening, A1), 90218db (A2: legacy deferred, v20
              contract amended), af44ba7 (class-B pins), ba750ab (A3: upload failure feedback)
reran:        delta lane on af44ba7 (D:\SGAA_tmp\admin_files01\delta_junit.xml: 3142 passed, 0 failed,
              25 skipped; schema v20 on SQLite and real PostgreSQL, storage, ARQUIVOS, comprovantes,
              version pins); A3 focused batches (D:\SGAA_tmp\admin_files_feedback\batches: 197 + 81 +
              69 + 35 + 286 passed, logging plugin on); local PG17 rehearsal of v19 -> v20 at 90218db
              (D:\SGAA_CUTOVER\gf1_v20_prep\REHEARSAL.json)
invalidators: none (A3 changes the upload client and its CSS only: no schema, dependency, route or
              server validation; its risk class -- the upload UI suites -- was rerun)
```

- Commits: `9ac2970` (freeze), `71b5896` (feature, schema v20), `070db93`, `d4a9aad`, `1154d77`
  (A1), `90218db` (A2), `af44ba7` (class B), `ba750ab` (A3), this close.
- Independent R2 review: FAIL on `71b5896` (A1) -> targeted recheck PASS on `d4a9aad`; the later
  commits are owner-decided narrowing (A2), test pins and presentation (A3). Process deviation above.
- Production: GF1-V20 (`D:\SGAA_CUTOVER\gf1_v20_prep`), owner terminal only, after owner
  authorization; the candidate also carries UI-B50 (accepted 2026-12-02).
- Residuals for the owner: legacy DOC / XLS / PPT deferred (D5); the comprovante forms keep the
  in-row failure message and "Aguarde" after a failure (same defect A3 fixed in Novo Arquivo; not
  changed, awaiting a decision).
- 2026-12-03: owner visual acceptance PASS of the A3 upload feedback (evidence
  `D:\SGAA_tmp\admin_files_feedback\after`); owner GF1-V20 authorization GRANTED for
  `111977083d1675ce8102bd27c0c8c22d8fda2028` (ADMIN-FILES-01 with A3, the accepted UI-B50, schema
  v19 -> v20). Read-only preflight PREFLIGHT_OK 2026-12-03T10:35 (PROD exact v19, bucket without a MIME
  allowlist and within the size limit, ledger C13 chain OK, newest generation seq 299 VERIFIED,
  public = `e314a24`, zero writes). The run itself is the owner's, from their terminal.
- 2026-12-04: PRODUCTION CLOSURE. GF1-V20 COMMITTED: deployment `dpl_88HNizUF7oD2frjvjXJdVjHZUyvi`
  (code `88cd6e93…`) promoted 2026-12-04T11:43:57Z; PROD schema v20 (contract `4de40017…`, catalog
  `46b6355b…`, identity VERIFIED); hosted_smoke PASS 10/10; public proof VERIFIED; ledger C13, 310
  entries, chain OK, head `85b696f0…`, unresolved operation none, cadence exception not breached (C14
  window intact). Ledger: 300 pre-migration generation (preserved), 301 drill VERIFIED, 302 grant, 303
  post-migration v20 generation, 304 daily v20 generation (task repinned to `gf1_v20` on 2026-12-03),
  305-310 deployment, authorize-code and promotion. Two operational interruptions (overlapping runs
  leaving an abandoned backup lock; a blocked console defeating the daily-task wait) were recovered
  without repeating a stage; recorded as PD-1 / PD-2 in `PROJECT_STATE.md` (Known procedural
  deficiencies). Pending: authenticated smoke (`SMOKE_V20.md`) and the comprovante feedback decision.
