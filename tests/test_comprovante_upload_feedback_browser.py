"""HOTFIX-UPLOAD-01 in a real Chromium: a student's comprovante upload, end to end.

- A 12 MP phone photo (the JPEG production refused as malformed) is verified and
  the request is sent with it.
- A failed upload ends its wait: the row reads "Não enviado", the reason is the DS
  danger alert, "Aguarde" is gone; retry recovers a transient failure; a final
  refusal offers remove only; the other fields and the verified files are kept.
- A session that ended while the form was open (the production report of
  2026-12-08: CSRF refused the upload with a page, "The CSRF session token is
  missing") is told as such, with no retry and no wait.
- The request detail page and the administrator's Requisições modal tell a
  failure the same way.

The pages are served by a live local server on an isolated database; the browser's
signed-TUS upload goes to the synthetic storage host (``_TusSession``) and into the
in-memory canonical store -- no real host, key, account or document. The photo is
synthetic noise.
"""
from __future__ import annotations

import contextlib
from io import BytesIO

import pytest

from PIL import Image

import main
from tests.canonical_matrix_test_support import login_admin
from tests.canonical_request_test_support import create_admin_request, login_student
from tests.test_activity_documentation_admin_browser import (
    BINARY,
    _type,
    browser_only,
    workspace,  # noqa: F401  (pytest fixture)
)
from tests.test_activity_documentation_student_browser import _choose, _seed_student_catalogue
from tests.test_admin_file_formats_browser import _FailingStorage, _storage
from tests.test_comprovantes_google_drive import PDF, FakeStorage
from tests.test_mobile_shell_browser import _evidence, _open, _viewport

INTERRUPTED = "O envio foi interrompido. Tente novamente."
MALFORMED = "O arquivo está vazio, protegido ou malformado."
WAIT = "Aguarde a conclusão do envio dos comprovantes."
SESSION = ("A sessão expirou ou a página ficou desatualizada. "
           "Recarregue a página e, se preciso, entre novamente.")

FEEDBACK_JS = """(() => {
  const form = document.querySelector(%r);
  const rows = Array.from(form.querySelectorAll('[data-direct-upload-list] li')).map(li => ({
    state: li.dataset.state,
    filename: li.querySelector('.file-list-filename')?.textContent,
    word: li.querySelector('.file-list-state')?.textContent,
    text: li.innerText,
    retry: !li.querySelector('.file-list-action').hidden,
    remove: !!li.querySelector('.file-list-remove'),
  }));
  const box = form.querySelector('[data-direct-upload-error]');
  const alert = box && box.querySelector('.auth-alert');
  const style = alert ? getComputedStyle(alert) : null;
  const probe = document.createElement('i');
  document.body.appendChild(probe);
  const token = name => { probe.style.color = `var(${name})`; return getComputedStyle(probe).color; };
  const submit = Array.from(form.querySelectorAll('button[type=submit]'))
    .concat(form.id ? Array.from(document.querySelectorAll(`button[type=submit][form="${form.id}"]`)) : []);
  const out = {
    rows,
    status: form.querySelector('[data-direct-upload-status]').textContent,
    alert: box && !box.hidden && getComputedStyle(box).display !== 'none' ? alert.innerText.trim() : null,
    role: alert ? alert.getAttribute('role') : null,
    alertColours: style ? [style.backgroundColor, style.borderTopColor, style.color] : null,
    red: [token('--alert-red-bg'), token('--alert-red-border'), token('--alert-text')],
    submitDisabled: submit.length > 0 && submit.every(b => b.disabled),
    intents: form.querySelectorAll('input[name=comprovantes_intent_ids]').length,
  };
  probe.remove();
  return out;
})()"""

STUDENT_FORM = "form[data-direct-upload]"


def _phone_photo() -> bytes:
    """A 4032 x 3024 camera-sized JPEG of 1-6 MiB: the size band production refused."""
    buffer = BytesIO()
    Image.effect_noise((4032, 3024), 10).convert("RGB").save(buffer, "JPEG", quality=80)
    content = buffer.getvalue()
    assert 1024 * 1024 <= len(content) < 6 * 1024 * 1024, len(content)
    return content


@contextlib.contextmanager
def _student_storage():
    original = main.app.extensions.get("comprovante_storage")
    main.app.extensions["comprovante_storage"] = FakeStorage()
    try:
        with _storage() as store:
            yield store
    finally:
        if original is None:
            main.app.extensions.pop("comprovante_storage", None)
        else:
            main.app.extensions["comprovante_storage"] = original


def _shot(session, name, form=STUDENT_FORM):
    """Opt-in evidence of the upload area: the card, its rows, the status line and the alert in view."""
    session.evaluate(f"document.querySelector('{form} [data-direct-upload-list]')"
                     ".scrollIntoView({block: 'center'}); true")
    session.pump(0.2)
    _evidence(session, name)


def _feedback(session, form=STUDENT_FORM):
    return session.evaluate(FEEDBACK_JS % form)


def _settle(session, count, form=STUDENT_FORM):
    """Wait until ``count`` rows exist and none is still on its way."""
    session.wait_for(
        f"(() => {{ const rows = document.querySelectorAll('{form} [data-direct-upload-list] li');"
        f" return rows.length === {count} && Array.from(rows).every(li => ['verified','error']"
        ".includes(li.dataset.state)); })()", timeout=40)
    return _feedback(session, form)


def _assert_failed(feedback, row, message, *, retry):
    """A failure: no wait, the bare filename + "Não enviado", the reason in the DS danger alert."""
    assert row["state"] == "error" and row["word"] == "Não enviado", row
    assert message not in row["text"], row
    assert (row["retry"], row["remove"]) == (retry, True), row
    assert feedback["status"] == "", feedback
    assert feedback["alert"] == message and feedback["role"] == "alert", feedback
    assert feedback["alertColours"] == feedback["red"], feedback
    assert feedback["submitDisabled"] is True, feedback


def _submit(session):
    assert session.evaluate("window.__errors") == []
    session.evaluate("window.__leaving = true; true")
    session.click_in_view(f"{STUDENT_FORM} button[type='submit']")
    session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=30)
    assert "Requisição enviada com sucesso." in session.evaluate("document.body.innerText")


def _attachments(name):
    with main.app.app_context():
        conn = main.get_db_connection()
        request = conn.execute("SELECT id, status FROM requisicoes WHERE nome_evento = ?", (name,)).fetchone()
        rows = conn.execute("SELECT mime_type FROM requisicao_arquivos WHERE requisicao_id = ? ORDER BY id",
                            (request["id"],)).fetchall()
    return request["status"], [row["mime_type"] for row in rows]


def _student_session(workspace, store, width=1440):
    login_student(workspace["client"])
    session = _FailingStorage(workspace["client"], BINARY, workspace["downloads"], workspace["base_url"], store=store)
    session.fail = False
    _viewport(session, width, 900 if width > 600 else 844)
    return session


@browser_only
def test_a_phone_photo_is_verified_and_the_request_is_sent_with_it(workspace):
    catalogue = _seed_student_catalogue()
    photo = _phone_photo()
    path = workspace["files"] / "IMG_20261203_101500.jpg"
    path.write_bytes(photo)
    with _student_storage() as store:
        session = _student_session(workspace, store)
        try:
            _open(session, "/aluno/nova-requisicao")
            _choose(session, catalogue["group"], catalogue["with_docs"]["id"])
            session.set_files("#comprovantes_files", path)
            done = _settle(session, 1)
            [row] = done["rows"]
            assert (row["state"], row["filename"], row["word"]) == ("verified", path.name, "Enviado"), done
            assert (done["status"], done["alert"], done["submitDisabled"], done["intents"]) == ("", None, False, 1)
            _shot(session, "aluno-foto-12mp-enviada-1440")
            _type(session, "input[name='nome_evento']", "Palestra com foto do certificado")
            _type(session, "input[name='horas_solicitadas']", "2")
            _type(session, "input[name='data_evento']", "2026-09-06")
            _submit(session)
        finally:
            session.close()
        assert _attachments("Palestra com foto do certificado") == ("Pendente", ["image/jpeg"])
        assert [content for content, _mime in store.objects.values()] == [photo]


@browser_only
def test_a_failed_upload_ends_its_wait_and_a_retry_sends_the_request(workspace):
    catalogue = _seed_student_catalogue()
    pdf = workspace["files"] / "certificado.pdf"
    pdf.write_bytes(PDF)
    photo = workspace["files"] / "foto do certificado.jpg"
    photo.write_bytes(_phone_photo())
    with _student_storage() as store:
        session = _student_session(workspace, store)
        try:
            _open(session, "/aluno/nova-requisicao")
            _choose(session, catalogue["group"], catalogue["with_docs"]["id"])
            _type(session, "input[name='nome_evento']", "Curso com envio interrompido")
            _type(session, "input[name='horas_solicitadas']", "3")
            _type(session, "input[name='data_evento']", "2026-09-06")
            session.set_files("#comprovantes_files", pdf)
            assert _settle(session, 1)["rows"][0]["state"] == "verified"

            session.fail = True  # the storage host refuses the next upload
            session.set_files("#comprovantes_files", photo)
            failed = _settle(session, 2)
            assert failed["rows"][0]["state"] == "verified", failed  # the verified file is kept
            _assert_failed(failed, failed["rows"][1], INTERRUPTED, retry=True)
            assert WAIT not in session.evaluate("document.body.innerText")
            _shot(session, "aluno-envio-interrompido-1440")

            session.fail = False
            session.evaluate(f"document.querySelectorAll('{STUDENT_FORM} .file-list-action')[1].click(); true")
            recovered = _settle(session, 2)
            assert [r["word"] for r in recovered["rows"]] == ["Enviado", "Enviado"], recovered
            assert (recovered["alert"], recovered["status"], recovered["submitDisabled"], recovered["intents"]) == (
                None, "", False, 2)
            # The fields typed before the failure are still there.
            assert session.evaluate("document.querySelector(\"input[name='nome_evento']\").value") == (
                "Curso com envio interrompido")
            _shot(session, "aluno-envio-recuperado-1440")
            _submit(session)
        finally:
            session.close()
        assert _attachments("Curso com envio interrompido") == ("Pendente", ["application/pdf", "image/jpeg"])


@browser_only
def test_a_refused_file_offers_remove_only_and_the_request_still_goes(workspace):
    catalogue = _seed_student_catalogue()
    pdf = workspace["files"] / "certificado.pdf"
    pdf.write_bytes(PDF)
    broken = workspace["files"] / "foto corrompida.jpg"
    broken.write_bytes(_phone_photo()[: 512 * 1024])  # a JPEG cut short: the server's verification refuses it
    with _student_storage() as store:
        for width in (1440, 390):
            session = _student_session(workspace, store, width)
            try:
                _open(session, "/aluno/nova-requisicao")
                _choose(session, catalogue["group"], catalogue["with_docs"]["id"])
                session.set_files("#comprovantes_files", pdf)
                _settle(session, 1)
                session.set_files("#comprovantes_files", broken)
                refused = _settle(session, 2)
                _assert_failed(refused, refused["rows"][1], MALFORMED, retry=False)
                assert not session.evaluate("document.documentElement.scrollWidth > innerWidth")
                _shot(session, f"aluno-arquivo-recusado-{width}")
                if width == 390:
                    break
                session.evaluate(f"document.querySelectorAll('{STUDENT_FORM} .file-list-remove')[1].click(); true")
                cleared = _feedback(session)
                assert [r["word"] for r in cleared["rows"]] == ["Enviado"], cleared
                assert (cleared["alert"], cleared["status"], cleared["submitDisabled"]) == (None, "", False), cleared
                _type(session, "input[name='nome_evento']", "Oficina sem a foto corrompida")
                _type(session, "input[name='horas_solicitadas']", "2")
                _type(session, "input[name='data_evento']", "2026-09-06")
                _submit(session)
            finally:
                session.close()
        assert _attachments("Oficina sem a foto corrompida") == ("Pendente", ["application/pdf"])


@browser_only
@pytest.mark.parametrize("csrf,ending", [(True, "cookie"), (False, "cookie"), (True, "credential")],
                         ids=["csrf-page-400", "json-401", "credential-changed-302"])
def test_a_session_that_ended_while_the_form_was_open_is_told_as_such(workspace, csrf, ending):
    """As in production: CSRF on, the session gone before the upload. The issue request is refused
    before the upload code -- an HTML 400 page with CSRF on, the JSON 401 without it, or, when the
    account's credential changed elsewhere, the session guard's redirect to the login page."""
    catalogue = _seed_student_catalogue()
    path = workspace["files"] / "certificado.jpeg"
    path.write_bytes(_phone_photo())
    original = main.app.config["WTF_CSRF_ENABLED"]
    with _student_storage() as store:
        session = _student_session(workspace, store)
        try:
            main.app.config["WTF_CSRF_ENABLED"] = csrf
            _open(session, "/aluno/nova-requisicao")
            _choose(session, catalogue["group"], catalogue["with_docs"]["id"])
            if ending == "cookie":
                session.call("Network.clearBrowserCookies")  # signed out elsewhere, or the session ended
            else:  # a password reset or first access elsewhere: the stamped auth version is stale
                with main.app.app_context():
                    conn = main.get_db_connection()
                    conn.execute("UPDATE usuario_credenciais SET auth_version = auth_version + 1")
                    conn.commit()
            session.set_files("#comprovantes_files", path)
            failed = _settle(session, 1)
            _assert_failed(failed, failed["rows"][0], SESSION, retry=False)
            assert WAIT not in session.evaluate("document.body.innerText")
            assert session.tus == [] and not store.objects
            with main.app.app_context():  # refused before the upload code: no intent exists
                assert main.get_db_connection().execute("SELECT count(*) FROM storage_upload_intents").fetchone()[0] == 0
            _shot(session, f"aluno-sessao-encerrada-{ending}-{'csrf' if csrf else '401'}-1440")
        finally:
            main.app.config["WTF_CSRF_ENABLED"] = original
            session.close()


@browser_only
def test_the_detail_page_and_the_admin_modal_tell_a_failure_the_same_way(workspace):
    photo = workspace["files"] / "foto.jpg"
    photo.write_bytes(_phone_photo())
    login_admin(workspace["client"])
    _response, pending = create_admin_request(workspace["client"], "Pendente com comprovante")
    with _student_storage() as store:
        login_student(workspace["client"])
        session = _FailingStorage(workspace["client"], BINARY, workspace["downloads"], workspace["base_url"],
                                  store=store)
        try:
            _viewport(session, 1440, 900)
            _open(session, f"/aluno/requisicoes/{pending['id']}")
            session.set_files("form[data-direct-upload] input[type=file]", photo)
            failed = _settle(session, 1)
            _assert_failed(failed, failed["rows"][0], INTERRUPTED, retry=True)
            _shot(session, "aluno-detalhe-envio-interrompido-1440")
        finally:
            session.close()

        login_admin(workspace["client"])
        session = _FailingStorage(workspace["client"], BINARY, workspace["downloads"], workspace["base_url"],
                                  store=store)
        try:
            _viewport(session, 1440, 900)
            _open(session, "/admin/requisicoes")
            session.wait_for("!!window.__openAdminNewReqModal")
            session.evaluate("window.__openAdminNewReqModal(); true")
            session.pump(0.8)
            session.set_files("#m_comprovantes_files", photo)
            failed = _settle(session, 1, "#req-form")
            _assert_failed(failed, failed["rows"][0], INTERRUPTED, retry=True)
            _shot(session, "admin-requisicoes-envio-interrompido-1440", "#req-form")
            # Outside Criar/Editar the alert leaves with the upload row.
            session.evaluate("document.getElementById('m_upload_row').hidden = true; true")
            assert _feedback(session, "#req-form")["alert"] is None
        finally:
            session.close()
