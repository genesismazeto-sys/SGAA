# SPEC HOTFIX-UPLOAD-01 — Student attachment upload failure

Status: CLOSED 2026-12-08; IN PRODUCTION 2026-12-08 (GF1-6, `4d51b0b`, dpl_7wLu8yGe5r6TYeSfvp7rApDD4Hjq, schema v20)
Charter: "HOTFIX: Student attachment upload failure" (owner, 2026-12-08, URGENT, active production
incident). Restore reliable comprovante uploads; terminate a failed upload's pending state; extend the
accepted ADMIN-FILES-01 A3 failure feedback to the comprovante forms. Local/DEV verification;
sanitized read-only PROD diagnostics; FF push to the development branch; isolated governed release
candidate prepared; PROD promotion HOLD.
Risk tier: R2 (charter floor). No binding R3 trigger: no authorization, RBAC, route, CSRF, schema or
data change; no PROD action by the executor; the content-validation guarantees are kept (§8).

## 1. Outcome

- A session that ended while the form was open is told as such ("A sessão expirou ou a página ficou
  desatualizada. Recarregue a página e, se preciso, entre novamente."), with no useless retry and no
  wait -- the failure the owner reported (A1).
- A student attaches an ordinary phone photo (JPEG, 12-50 MP, within the documented 16 MiB) as a
  comprovante and it is verified and submitted with the request; PDF and PNG keep working.
- A failed upload ends its pending state: its row reads "Não enviado", the reason is the DS danger
  alert, and "Aguarde" shows only while a file is being prepared, sent or verified.
- Retry is offered only where it can help; remove is always offered; the form's other fields and the
  already verified attachments are kept.

## 2. Current facts (at `f4a226e`, PROD `1119770`)

- PROD (aggregate read of `storage_upload_intents`, no row, name or content read): every comprovante
  JPEG of 1 MiB or more was rejected `MALFORMED_FILE` (5 intents, 4 distinct files, 2026-12-03/04);
  every JPEG under 1 MiB was verified (21); PNG and PDF up to 4 MiB were verified. Separately, 7 PDF
  rejections are 2 distinct files retried (2026-10-30 / 11-28) -- not this defect (§15).
- `app/file_validation.py` `MAX_IMAGE_PIXELS = 8_000_000` (since 2026-09-06): `_valid_image` returns
  False above 8 MP, so `detect_supported_mime` returns None and
  `app/storage/request_documents.py::_verify_stored_object` rejects `MALFORMED_FILE` -- a final 422.
  A 4032 x 3024 (12.2 MP) camera JPEG is refused; 3264 x 2448 (8.0 MP) passes (reproduced locally).
  The cap is not documented to users; the documented constraint is PDF / PNG / JPEG up to 16 MiB.
- `static/js/direct-upload.js::refresh`: without the opt-in `[data-direct-upload-error]` alert
  (only Admin → Arquivos has it, ADMIN-FILES-01 A3), a failed entry counts as unresolved, so
  "Aguarde a conclusão do envio dos comprovantes." stays under the failed row.
- `direct-upload.js::start`: `sha256()` calls `file.arrayBuffer()` synchronously; a synchronous
  throw escapes the promise chain and leaves the row "preparing" forever.
- Comprovante forms: `templates/aluno_nova_requisicao.html`, `templates/aluno_requisicao_detalhe.html`,
  `templates/admin_requisicoes.html` (modal; its upload feedback is hidden with the upload row).
- Measured decode cost (`detect_supported_mime`, full decode): 12 MP +48 MiB / 0.16 s; 24 MP +92 MiB /
  0.26 s; 50 MP baseline RGB +192 MiB / 0.5 s; worst case at the cap (R2 review): progressive RGB +334 MiB
  / 0.42 s, progressive CMYK +573 MiB / 1.28 s. The hosted function has 2 GB and a 60 s limit: one
  worst-case verification fits; two or three concurrent ones in one instance approach the limit (§15).

## 3. Target design

- `app/file_validation.py` (owner of the validated-file primitives): `MAX_IMAGE_PIXELS` 50 MP and
  `MAX_DECODED_IMAGE_BYTES` raised so that a 4-band image at the cap passes the existing
  `pixels × bands × 2` bound. Unchanged: signature check, Pillow format check, the bomb warning as
  an error, `verify()` then a full `load()`, the edge limit, the 16 MiB byte limit.
- `static/js/direct-upload.js`: the A3 presentation for every form (row = filename + state word;
  reason in the form's alert when present; "Aguarde" only while an entry is in flight; retry only for
  a non-final failure). The in-row message branch it replaces is deleted. Hashing starts inside the
  promise chain, so every exception ends in a failure state.
- The three comprovante forms carry the A3 alert (`components/auth_alert.html` `auth_feedback`) after
  their status line and link `components/auth-alert.css`. In the Requisições modal the alert follows
  the upload row's visibility.
- `static/css/components/form.css`: the obsolete in-row failure-message rule goes; the A3 rules
  become the only row presentation.

## 4. Decisions

- D1 — 50 MP covers every mainstream phone camera at default and full-resolution modes (48/50 MP)
  with bounded memory; 108/200 MP modes produce files normally above the 16 MiB limit. Rejected:
  Pillow's default (89 MP, ~270 MiB decode), reduced-scale JPEG decoding (changes the decode guarantee).
- D2 — The A3 contract (accepted by the owner 2026-12-03) is reused as is; no new wording, colour or
  component. Charter-decided.
- D3 — Final refusals keep the existing server messages; no new rejection code (no catalogue change).

Open decisions: none.

## 5. Phase invariants

- Bytes are never trusted by name or browser type; only Pillow / pypdf proof verifies a file.
- A comprovante remains PDF / PNG / JPEG at every layer; the 16 MiB limit is unchanged.
- The submit stays blocked while any selected file is unresolved (in flight or failed and not removed).

## 6. Scope

- Allowed: `app/file_validation.py`, `static/js/direct-upload.js`, `static/css/components/form.css`,
  `static/css/components/auth-alert.css` (comment only), the three templates of §2,
  `templates/base.html` / `templates/base_aluno.html` (`static_asset_version` only, so browsers fetch
  the new client),
  `docs/design-system/README.md` (A3 scope line), tests, this SPEC, `docs/specs/README.md`,
  `PROJECT_STATE.md`.
- Protected: routes, RBAC, CSRF, schema, storage owners, intent state machine, message catalogue.
- Out of scope: academic progress, redesign, backup tooling, the PDF rejections (§15).

## 7. Data & schema

No schema change. Rejected intents stay rejected (terminal); the student re-selects the file. No data
migration, no PROD write.

## 8. Security & RBAC

No route or RBAC change. The image decode bound widens from 8 to 50 MP; decompression bombs are still
refused before allocation (Pillow warning as error, edge and pixel caps), and a full decode still
proves the content. Worst-case memory per verification is measured (§2).

## 9. Compatibility / rollout

Code-only release on schema v20 under a GF1 (owner authorization; PROMOTION HOLD). Rollback: forward
fix only after C13 (PROJECT_STATE).

## 10. External boundaries / environment permissions

PROD: sanitized aggregate SELECTs only (done, §2). DEV: none needed (the browser lane uses the
synthetic storage host). GF1 deployment: owner gate, not executed by this phase.

## 11. Evidence plan

- T1: validator accepts 12 / 24 / 50 MP JPEG and a 12 MP PNG; refuses above the cap before decoding;
  negative control: the 8 MP constant refuses the 12 MP photo. Finalize of a 12 MP JPEG intent
  verifies.
- E-UI (real Chromium, synthetic storage host): student new request -- 12 MP JPEG verified and the
  request submitted with it; storage failure → "Não enviado" + alert + no "Aguarde" → retry →
  verified; final refusal (malformed JPEG) → no retry, remove, submit; fields and the verified
  attachment kept. Detail page and admin modal: failure feedback. Negative control: the previous client
  keeps "Aguarde" after a failure.
- T2/T3: upload UI, storage S3-A/S3-B, comprovante validation, A3 browser and DS alert suites.
- T4: catalogue / DS guards touching the changed templates and CSS.
- T5: none expected (§5.1: no trigger -- narrow validator constant plus one client domain). The GF1
  candidate is DELTA-QUALIFIED against the ADMIN-FILES-01 T5 `71b5896` chain.
- Review: R2 independent fresh-context review on the local commits before push.

## 12. Slices

| # | Goal | Paths | Exit evidence | Status |
|---|---|---|---|---|
| 1 | Phone-photo JPEG verified; failure ends pending state on comprovante forms | §6 | §11 | |
| 2 | Close: record, release candidate prepared (outside the repository) | governance | §11 | |

## 13. Acceptance criteria

- AC1 — A 12 MP JPEG comprovante is verified and submitted in the browser; 24 / 50 MP pass the validator.
- AC2a — A session that ended while the form was open is told as such, final, no wait (A1).
- AC2 — After any failure, no "Aguarde"; the DS danger alert gives the reason; the row reads "Não enviado".
- AC3 — Retry recovers a transient failure; a final refusal offers remove only; fields and verified
  attachments are kept and the request submits.
- AC4 — Existing validation guarantees hold (bomb, malformed, mismatched type, size, unsupported).
- AC5 — `docs/ENGINEERING_STANDARDS.md` self-audit (§13) passes.

## 14. Phase-specific hard stops

- Any PROD write, configuration change or deployment (owner gate).

## 15. Deferred / known non-blockers

- Two PDF comprovantes rejected `MALFORMED_FILE` repeatedly (2026-10-30, 11-28). Their bytes are
  personal data and were not read. A protected PDF is refused by design ("protegido"); whether a
  restriction-only (empty user password) PDF should pass is a product decision for the owner.
- Memory headroom: a worst-case 50 MP progressive CMYK JPEG decodes at about +573 MiB; concurrent
  verifications in one function instance share its 2 GB. Not observed; a future bound could serialize
  or scale-decode verification.
- Why the reporting student's session ended is unknown (Vercel Hobby keeps one hour of logs; one
  request retained). A sign-out, a password reset / first access elsewhere (auth version bump) or the
  8 h "Lembrar-me" expiry all end it. Reloading after a new sign-in loses the typed fields; a form that
  survives a lost session would be a separate change.
- An image above 50 MP is still told "vazio, protegido ou malformado" (no dedicated message, D3).

## 16. Amendments

- A1 (2026-12-08, owner screenshot of the reported failure; non-material: same scope, same files) --
  The reported message, "certificado.jpeg — Não foi possível preparar o envio." with "Aguarde" under
  it, is the client's fallback at ISSUE, not a verification refusal. PROD request log (read-only, the
  one retained hour; identity, referrer and agent redacted): `POST /storage/upload-intents` 400 at
  2026-12-08T17:30:59Z on `dpl_88HN…`, `CSRFError: The CSRF session token is missing.`, empty session
  (no user id), page `/aluno/nova_requisicao`, Chrome on Windows. The session had ended while the
  form was open; CSRF refused before the view with an HTML page; `postJson` read it as `{}`, so the
  row showed the generic text, offered a retry that cannot succeed and the form kept "Aguarde". Why
  the session ended (sign-out or credential change in another tab, expiry) is not determinable from
  the retained evidence (§15). Fix in `static/js/direct-upload.js`: a 401, or a 400 / 403 answered
  with a page instead of JSON, at issue or finalize is a session refusal -- final, with the message
  above; a JSON 403 (expired form, foreign target) is final too. Evidence:
  `test_a_session_that_ended_while_the_form_was_open_is_told_as_such` (CSRF on as in PROD, cookies
  cleared after the page loaded: the HTML 400; CSRF off: the JSON 401); negative control: the
  production client fails it and the failure test with a persistent "Aguarde". The 8 MP cap (§2) is a
  second, independent production defect and stays fixed.
- A2 (2026-12-08, R2 review FAIL M1; non-material: completes A1 in the same file) -- A credential
  changed elsewhere (password reset, first access) leaves a valid CSRF token, so the session guard
  (`app/session_auth.py`) answers 302 to /login; `fetch` follows it and the client saw a 200 page and
  offered a retry. A redirected non-JSON answer is now a session refusal too. Evidence:
  `test_a_session_that_ended_while_the_form_was_open_is_told_as_such[credential-changed-302]` (RED on
  the A1 client: retry offered). Review N1-N4 handled: scope line (§6), worst-case memory (§2, §15),
  two dead CSS declarations removed, the relaxed `clipped` guard limited to the comprovante surfaces'
  long filename. Not re-tested: focus staying on retry after a retry fails again at once -- every
  synchronous failure is now final, so no retry is offered there.

## 17. Closure

```
DELTA-QUALIFIED
against:      T5 71b5896 (ADMIN-FILES-01; 7104 passed) as carried by GF1-V20 1119770 (delta lane
              af44ba7 3142 passed; A3 upload-UI batches)
delta:        56ca75e, 4d51b0b -- app/file_validation.py (three constants), static/js/direct-upload.js,
              static/css/components/{form,auth-alert}.css, three comprovante templates, base.html /
              base_aluno.html (asset version only), tests
reran:        impact set on 56ca75e (D:\SGAA_tmp\hotfix_upload\evidence\run3_junit.xml: 477 passed, 0
              failed; validator, comprovante routes, S3-A / S3-B, Arquivos, every upload-UI browser
              suite, request flows, CSRF e2e, CSRF and route inventories); upload-UI consumers on
              4d51b0b (run4_junit.xml: 208 passed, 0 failed); real Chromium; RED controls recorded (§16)
invalidators: none (no schema, dependency, route, RBAC, CSRF or fixture change; the validator keeps
              every check and only admits larger images, covered by its owner tests and the route test)
```

- Commits: `56c5809` (freeze), `56ca75e` (fix: 50 MP cap, session refusal, A3 on comprovante forms),
  `4d51b0b` (A2: credential changed elsewhere, review N1-N4), this close.
- Independent R2 review (fresh context, before push): FAIL on `56ca75e` (M1, a redirected session
  refusal still retryable) -> targeted recheck PASS on `4d51b0b`. Published by fast-forward push of
  `4d51b0b` to the development branch (local = origin = ls-remote, 0/0).
- AC: AC1 phone photos (12-50 MP JPEG, PNG) verified and attached -- validator and route tests,
  browser `test_a_phone_photo_is_verified_and_the_request_is_sent_with_it`; AC2 / AC2a failures end
  their wait, the reason in the DS danger alert, retry only where it can help, a lost session told as
  such (CSRF page, JSON 401, credential-changed redirect); AC3 the form keeps its fields and verified
  files and the request goes after a retry; three surfaces (Nova Requisição, request detail, admin
  Requisições modal) and 1440 / 390 px. Evidence: `D:\SGAA_tmp\hotfix_upload\EVIDENCE.md`, screenshots
  in `evidence\shots`.
- Production: NOT DEPLOYED, promotion HOLD. Code-only release candidate prepared in
  `D:\SGAA_CUTOVER\gf1_4d51b0b` (worktree `D:\SGAA_wt\gf1_4d51b0b`; audited export CLEAN, tree
  `d52fc1f7…`, code `710811de…`; schema v20 unchanged; runner derived from `gf1_e314a24` with a
  -PENDING grant guard). Read-only preflight 2026-12-08 stopped `DAILY_TASK_NOT_OPERATIONAL`: the
  2026-12-07 daily run recorded its generation (seq 314) but its process ended before the RESULT line
  (task result 0x8007042B); outside this charter (backup tooling), the gate was not bypassed.
- 2026-12-08: the preflight's daily-task refusal was reconciled read-only (seq 314 VERIFIED; the 12-07 task
  was stopped by its stop-on-battery setting after its generation was recorded); the owner ran the task on
  demand (seq 315 VERIFIED, result 0x0) and the preflight passed (PREFLIGHT_OK 17:07, zero writes).
- 2026-12-08: PRODUCTION CLOSURE. GF1-6 COMMITTED 2026-12-08 (owner authorization in chat, reference
  `owner-gf1-hotfix-upload-2026-12-08`): deployment `dpl_7wLu8yGe5r6TYeSfvp7rApDD4Hjq` (code `710811de…`,
  deploy tree `d52fc1f7…`) promoted 2026-12-08T20:55:26Z; code-only, PROD schema v20 unchanged (identity
  VERIFIED, contract `4de40017…`, catalog `46b6355b…`), no migration; hosted_smoke PASS; public proof
  VERIFIED with this release's static features (the served `direct-upload.js` is the commit's bytes);
  backup seq 315 VERIFIED (no additional generation needed); ledger seq 316 grant, 317-318 deployment,
  319-320 authorize-code COMMITTED, 321-322 promotion COMMITTED, 322 entries, chain OK, head `58fd8df7…`,
  cadence exception not breached (C14 window intact).
  Record: `D:\SGAA_CUTOVER\gf1_4d51b0b\` (`execution.log`, `final-report.json`, README). Pending:
  authenticated smoke of a comprovante upload in production and the owner's check with the student.
- Residuals for the owner: why the reporting student's session ended (§15); the form's typed fields are
  lost on the reload a lost session needs; long filenames ellipsize in comprovante rows (A3 contract);
  the two repeatedly refused PDFs (protected-PDF policy, §15); memory headroom at the 50 MP worst case.
