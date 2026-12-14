# Phase SPECs

A SPEC is the execution contract of one macro-phase (`docs/OPERATING_MODEL.md`
§3–§6). Write it from [`TEMPLATE.md`](TEMPLATE.md) as
`docs/specs/MP-<n>-<slug>.md`. A closed SPEC is immutable and stays at its
path. The roadmap and the active phase live in `PROJECT_STATE.md`; this file
indexes SPECs only.

| ID | Title | Tier | Status | SPEC |
|---|---|---|---|---|
| MP-0 | Spec-driven governance transition | R1 | CLOSED | none — executed under the pre-MP-0 protocol by supervisor instruction; the record is its Git commit |
| MP-1 | Storage convergence | R2 | CLOSED | [`MP-1-storage-convergence.md`](MP-1-storage-convergence.md) |
| MP-2 | Hosting readiness | R2 | CLOSED | [`MP-2-hosting-readiness.md`](MP-2-hosting-readiness.md) |
| MP-3 | Production integration and cutover | R3 | FROZEN, acknowledged with binding amendments 2026-10-10; amended through A19; C13 (PONR) recorded 2026-10-12; production reopened via GF1 (user reconciliation 2026-10-13) | [`MP-3-production-integration.md`](MP-3-production-integration.md) |
| MP-3 A20 | Automated hosted backup execution | R3 | PROD deployed 2026-10-15; first triggered due backup complete on both drives; scheduled due-wake evidence pending before close | [`MP-3-A20-hosted-backup-automation.md`](MP-3-A20-hosted-backup-automation.md) |
| MP-3 A22 | Correcting the activity of an editable request (schema v17) | R3 | FROZEN 2026-10-19; slice 1 implemented; PROD upgrade and deploy (G1) executed 2026-10-19; closure not recorded | [`MP-3-A22-request-reclassification.md`](MP-3-A22-request-reclassification.md) |
| OPS-LOG-01 | Governed daily backup logging reliability | R2 | CLOSED 2026-11-19; installed 2026-11-21 (local; publication HOLD) | [`OPS-LOG-01-daily-backup-logging.md`](OPS-LOG-01-daily-backup-logging.md) |
| DIAG-500 | Versioned-activity diagnostic lookups | R3 | CLOSED 2026-11-21: retrospective record and A1 accepted by the owner (targeted-recheck exception approved); in PROD since GF1-CONSOLIDATED (`107f63e`) | [`DIAG-500.md`](DIAG-500.md) |
| DS-CONSISTENCY-01 | One section card and one button contract | R1 | CLOSED 2026-11-21: accepted by the owner; in PROD since GF1-CONSOLIDATED (`107f63e`) | [`DS-CONSISTENCY-01.md`](DS-CONSISTENCY-01.md) |
| TECH-CLEANUP-01 | Bounded technical defects after GF1-CONSOLIDATED | R2 | CLOSED 2026-11-21: in PROD since GF1-2 (`227ec51`) | [`TECH-CLEANUP-01.md`](TECH-CLEANUP-01.md) |
| UI-B47 | Manual dismissal of the pending-email flag | R2 | CLOSED 2026-11-21: in PROD since GF1-2 (`227ec51`); owner visual acceptance PASS 2026-11-21 | [`UI-B47.md`](UI-B47.md) |
| UI-B48 | Shared floating action bar below menus and modal layers | R1 | CLOSED 2026-11-21: in PROD since GF1-3 (`502b14f`); owner visual acceptance PASS 2026-11-21 | [`UI-B48.md`](UI-B48.md) |
| UI-B49 | Quick actions on the pending-email icon | R1 | CLOSED 2026-11-21: in PROD since GF1-2 (`227ec51`); owner visual acceptance pending | [`UI-B49.md`](UI-B49.md) |
| UI-B50 | Inline academic progress in Detalhes da turma | R1 | CLOSED 2026-12-01: development branch, not deployed; owner visual acceptance PASS 2026-12-02 (after A1) | [`UI-B50.md`](UI-B50.md) |
| ADMIN-FILES-01 | Editable document formats for Admin → Arquivos (schema v20) | R2 | CLOSED 2026-12-02: development branch, not deployed; GF1-V20 prepared, PRODUCTION HOLD | [`ADMIN-FILES-01.md`](ADMIN-FILES-01.md) |
| HOTFIX-UPLOAD-01 | Student attachment upload failure (phone-photo JPEG, failure feedback) | R2 | CLOSED 2026-12-08; IN PRODUCTION 2026-12-08 (GF1-6, `4d51b0b`) | [`HOTFIX-UPLOAD-01.md`](HOTFIX-UPLOAD-01.md) |
| OPS-WORKSPACE-01 | Permanent SGAA workspace consolidation | R3 | CLOSED 2026-12-11: operational relocation abandoned as disproportionate; SEC-1 containment completed; operational paths unchanged | [`OPS-WORKSPACE-01-permanent-workspace-consolidation.md`](OPS-WORKSPACE-01-permanent-workspace-consolidation.md) |
| ACAD-PROGRESS-01 | Academic progress and request management (UI-B51…B56) | R2 | CLOSED 2026-12-14: development branch (`53451eb` + close), not deployed; owner functional and visual acceptance PASS 2026-12-14 | [`ACAD-PROGRESS-01.md`](ACAD-PROGRESS-01.md) |
| ACAD-PROGRESS-02 | Attainment capped per student and axis (follow-up decision to ACAD-PROGRESS-01 UI-B52) | R1 | CLOSED 2026-12-14: development branch (`c0596ff` + close), not deployed; owner functional and visual acceptance PASS 2026-12-14 | [`ACAD-PROGRESS-02.md`](ACAD-PROGRESS-02.md) |
| ACAD-PROGRESS-03 | Pre-release corrections after owner acceptance of UI-B51..B56 | R2 | CLOSED 2026-12-14: development branch (`0c8e2cc` + close), not deployed; PROD HOLD | [`ACAD-PROGRESS-03.md`](ACAD-PROGRESS-03.md) |
