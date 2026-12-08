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
from app.admin_file_formats import DOCX, REJECTION_MESSAGES, UNSUPPORTED_MESSAGE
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


FEEDBACK_JS = """(() => {
  const form = document.getElementById('admin-arquivo-form');
  const li = form.querySelector('[data-direct-upload-list] li');
  const box = form.querySelector('[data-direct-upload-error]');
  const alert = box.querySelector('.auth-alert');
  const style = alert ? getComputedStyle(alert) : null;
  const probe = document.createElement('i');
  document.body.appendChild(probe);
  const token = name => { probe.style.color = `var(${name})`; return getComputedStyle(probe).color; };
  const out = {
    state: li ? li.dataset.state : null,
    filename: li ? li.querySelector('.file-list-filename')?.textContent : null,
    word: li ? li.querySelector('.file-list-state')?.textContent : null,
    text: li ? li.innerText : null,
    status: form.querySelector('[data-direct-upload-status]').textContent,
    alert: box.hidden ? null : alert.innerText.trim(),
    role: alert ? alert.getAttribute('role') : null,
    icon: !!(alert && alert.querySelector('svg.icon-tabler-alert-circle')),
    alertBg: style && style.backgroundColor, alertBorder: style && style.borderTopColor,
    alertText: style && style.color,
    red: [token('--alert-red-bg'), token('--alert-red-border'), token('--alert-text')],
    retry: li ? !li.querySelector('.file-list-action').hidden : null,
    remove: !!(li && li.querySelector('.file-list-remove')),
    submit: document.querySelector("button[form='admin-arquivo-form']").disabled,
  };
  probe.remove();
  return out;
})()"""


def _pick(session, path):
    session.set_files("#admin-arquivo-input", path)
    session.wait_for(
        "['verified','error'].includes(document.querySelector('#admin-arquivo-form [data-direct-upload-list] li')"
        "?.dataset.state)", timeout=30)
    return session.evaluate(FEEDBACK_JS)


def _assert_failed(feedback, name, message, *, retry):
    """A failure: the row keeps the bare filename, the reason is the DS danger alert, nothing says "Aguarde".
    Remove is always there; retry only where it can help (not after a final refusal)."""
    assert feedback["state"] == "error", feedback
    assert (feedback["filename"], feedback["word"]) == (name, "Não enviado"), feedback
    assert message not in feedback["text"], feedback
    assert feedback["alert"] == message, feedback
    assert (feedback["role"], feedback["icon"]) == ("alert", True), feedback
    assert [feedback["alertBg"], feedback["alertBorder"], feedback["alertText"]] == feedback["red"], feedback
    assert feedback["status"] == "", feedback
    assert (feedback["retry"], feedback["remove"], feedback["submit"]) == (retry, True, True), feedback


class _FailingStorage(_TusSession):
    """The synthetic storage host refusing the upload itself (HTTP 403: tus does not retry it)."""

    fail = True

    def _serve(self, params):
        if self.fail and params["request"]["method"] == "POST":
            self.tus.append("POST")
            self.send("Fetch.fulfillRequest", {"requestId": params["requestId"], "responseCode": 403,
                                               "responseHeaders": [
                                                   {"name": "Access-Control-Allow-Origin", "value": self.base_url}],
                                               "body": ""})
            return
        super()._serve(params)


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
        _assert_failed(refused, "Com macro.docx", REJECTION_MESSAGES["ACTIVE_CONTENT"], retry=False)
        _evidence(session, "admin-arquivos-macro-recusado")
        session.evaluate("document.querySelector('#admin-arquivo-form [data-direct-upload-list] li .file-list-remove')"
                         ".click(); true")
        assert session.evaluate(FEEDBACK_JS)["alert"] is None
        accepted = _pick(session, docx)
        assert accepted["state"] == "verified", accepted
        assert (accepted["filename"], accepted["word"], accepted["alert"], accepted["status"],
                accepted["submit"]) == ("Anexo 3 - Leitura de livro.docx", "Enviado", None, "", False), accepted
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
        alert = session.evaluate("document.querySelector('form[data-direct-upload] [data-direct-upload-error]')"
                                 ".innerText.trim()")
        # HOTFIX-UPLOAD-01: the comprovante forms tell it like Novo Arquivo (A3).
        assert text.split("\n") == ["comprovante.docx", "Não enviado"], text
        assert alert == "Envie somente arquivos PDF, PNG ou JPEG.", alert
        assert session.tus == [] and not store.objects

    with _storage() as store:
        _as(workspace, store, login_student, body)


@browser_only
def test_novo_arquivo_tells_an_unsupported_format_and_a_failed_upload_apart_from_the_file(workspace):
    text = workspace["files"] / "notas.txt"
    text.write_bytes(b"notas")
    docx = workspace["files"] / "Anexo 3 - Leitura de livro.docx"
    docx.write_bytes(DOCUMENT)

    with _storage() as store:
        login_admin(workspace["client"])
        session = _FailingStorage(workspace["client"], BINARY, workspace["downloads"], workspace["base_url"],
                                  store=store)
        try:
            _viewport(session, 1440, 900)
            _open(session, "/admin/arquivos")
            unsupported = _pick(session, text)
            _assert_failed(unsupported, "notas.txt", UNSUPPORTED_MESSAGE, retry=False)
            assert session.tus == []
            _evidence(session, "admin-arquivos-formato-recusado")

            failed = _pick(session, docx)
            _assert_failed(failed, "Anexo 3 - Leitura de livro.docx", "O envio foi interrompido. Tente novamente.",
                           retry=True)
            assert session.tus == ["OPTIONS", "POST"] and not store.objects
            _evidence(session, "admin-arquivos-envio-falhou")

            # Retry: the same row goes back through sending and verification; the alert leaves.
            session.fail = False
            session.evaluate("document.querySelector('#admin-arquivo-form .file-list-action').click(); true")
            session.wait_for("document.querySelector('#admin-arquivo-form [data-direct-upload-list] li')"
                             "?.dataset.state === 'verified'", timeout=30)
            retried = session.evaluate(FEEDBACK_JS)
            assert (retried["word"], retried["alert"], retried["status"], retried["retry"], retried["submit"]) == (
                "Enviado", None, "", False, False), retried
            assert [content for content, _mime in store.objects.values()] == [DOCUMENT]
            assert session.evaluate("window.__errors") == []
        finally:
            session.close()
