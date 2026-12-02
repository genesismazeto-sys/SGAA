"""ADMIN-FILES-01 in a real Chromium: a DOCX published through Admin -> Arquivos ->
Novo Arquivo, listed as DOCX and downloaded intact by a student; a macro document
refused; a DOCX still refused as a comprovante.

The pages are served by a live local server on an isolated database (the harness
of tests/test_activity_documentation_admin_browser.py); the browser's signed-TUS
upload goes to the synthetic storage host answered by ``_TusSession`` into the
in-memory canonical store (tests/test_mobile_shell_browser.py) -- no real host,
key, account or document.
"""
from __future__ import annotations

import main
from app.admin_file_formats import DOCX
from tests.canonical_matrix_test_support import login_admin
from tests.canonical_request_documents_support import canonical_documents
from tests.canonical_request_test_support import login_student
from tests.office_test_support import make_ooxml
from tests.test_activity_documentation_admin_browser import (
    BINARY,
    _type,
    browser_only,
    workspace,  # noqa: F401  (pytest fixture)
)
from tests.test_activity_documentation_student_browser import _choose, _seed_student_catalogue
from tests.test_mobile_shell_browser import STORAGE_ORIGIN, _evidence, _open, _TusSession, _viewport

TITLE = "Anexo 3 — Leitura de livro/filme"
DOCUMENT = make_ooxml("docx")
ROW_TYPE_JS = (
    "(() => { const row = [...document.querySelectorAll('#arquivos-list [data-arquivo-id]')]"
    ".find(r => r.innerText.includes(%r)); return row ? row.innerText : null; })()"
)


import contextlib


@contextlib.contextmanager
def _storage():
    """The synthetic canonical storage for the whole test (one store across sessions)."""
    original_csp = main.app.config["CONTENT_SECURITY_POLICY"]
    try:
        with canonical_documents(main.app) as store:
            # Production composes connect-src with the configured storage origin at startup.
            main.app.config["CONTENT_SECURITY_POLICY"] = original_csp.replace(
                "connect-src 'self'", f"connect-src 'self' {STORAGE_ORIGIN}", 1)
            yield store
    finally:
        main.app.config["CONTENT_SECURITY_POLICY"] = original_csp


def _as(workspace, store, user_login, body):
    user_login(workspace["client"])
    session = _TusSession(workspace["client"], BINARY, workspace["downloads"], workspace["base_url"], store=store)
    try:
        _viewport(session, 1440, 900)
        return body(session, store)
    finally:
        session.close()


def _pick(session, path):
    session.set_files("#admin-arquivo-input", path)
    session.wait_for(
        "['verified','error'].includes(document.querySelector('#admin-arquivo-form [data-direct-upload-list] li')"
        "?.dataset.state)", timeout=20)
    return session.evaluate(
        "(() => { const li = document.querySelector('#admin-arquivo-form [data-direct-upload-list] li');"
        " return {state: li.dataset.state, text: li.innerText}; })()")


@browser_only
def test_a_docx_goes_through_novo_arquivo_and_a_student_gets_it_intact(workspace):
    docx = workspace["files"] / "Anexo 3 - Leitura de livro.docx"
    docx.write_bytes(DOCUMENT)
    macro = workspace["files"] / "Com macro.docx"
    macro.write_bytes(make_ooxml("docx", vba_project=True))

    def admin(session, store):
        _open(session, "/admin/arquivos")
        session.click("#btn-admin-arquivos-adicionar")
        session.pump(0.3)
        refused = _pick(session, macro)
        assert refused["state"] == "error" and "macros" in refused["text"], refused
        session.evaluate("document.querySelector('#admin-arquivo-form [data-direct-upload-list] li button')"
                         "?.click(); true")
        accepted = _pick(session, docx)
        assert accepted["state"] == "verified", accepted
        _type(session, "#admin-arquivo-titulo", TITLE)
        _evidence(session, "admin-arquivos-docx-pronto")
        assert session.evaluate("window.__errors") == []
        session.evaluate("window.__leaving = true; true")
        session.click_in_view("button[type='submit'][form='admin-arquivo-form']")
        session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=20)
        row = session.evaluate(ROW_TYPE_JS % TITLE)
        assert row is not None and "DOCX" in row.split(), row
        _evidence(session, "admin-arquivos-docx-listado")
        stored = [content for content, _mime in store.objects.values()]
        assert stored.count(DOCUMENT) == 1
        with main.app.app_context():
            return dict(main.get_db_connection().execute(
                "SELECT id, mime_type, original_filename, visivel FROM admin_arquivos WHERE titulo=?", (TITLE,)
            ).fetchone())

    def student(session, store, row):
        _open(session, "/aluno/arquivos")
        assert TITLE in session.evaluate("document.body.innerText")
        _evidence(session, "aluno-arquivos-docx")
        response = workspace["client"].get(f"/aluno/arquivos/download/{row['id']}")
        assert response.status_code == 302
        # The signed URL of the in-memory store names the object; its bytes are the published ones.
        bucket, key = response.headers["Location"].removeprefix("memory://download/").split("/", 1)
        assert store.objects[(bucket, key)] == (DOCUMENT, DOCX)

    with _storage() as store:
        row = _as(workspace, store, login_admin, admin)
        _as(workspace, store, login_student, lambda session, store: student(session, store, row))
    assert (row["mime_type"], row["original_filename"], row["visivel"]) == (
        DOCX, "Anexo 3 - Leitura de livro.docx", 1)


@browser_only
def test_a_docx_is_still_refused_as_a_comprovante(workspace):
    catalogue = _seed_student_catalogue()
    docx = workspace["files"] / "comprovante.docx"
    docx.write_bytes(DOCUMENT)

    def body(session, store):
        _open(session, "/aluno/nova-requisicao")
        _choose(session, catalogue["group"], catalogue["with_docs"]["id"])
        session.set_files("#comprovantes_files", docx)
        session.wait_for("document.querySelector('[data-direct-upload-list] li')?.dataset.state === 'error'",
                         timeout=20)
        text = session.evaluate("document.querySelector('[data-direct-upload-list] li').innerText")
        assert "Envie somente arquivos PDF, PNG ou JPEG." in text, text
        assert session.tus == [] and not store.objects

    with _storage() as store:
        _as(workspace, store, login_student, body)
