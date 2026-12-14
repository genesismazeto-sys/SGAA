"""Activity-limit enforcement audit (final review, item 1).

Evidence only: this module pins where SGAA enforces an activity's semester /
total limit and where it does not. The canonical counting authority is
``app/versioning/request_limits.py``; ``app/request_limit_assessment.py``
assesses one request against it. Since UI-B51 (ACAD-PROGRESS-01) nothing is
refused for being over a limit: the student's submit / edit and the
administrator's approval (``admin_processar_requisicao``, reached by the
standalone page and the Requisições modal) record nothing until the figures
are confirmed, and then record the hours as confirmed -- never truncated.

Matrix 1 fixture rules (frozen into each request's snapshot):
  version 3 -- Participação em eventos técnico-científicos, 20h per semester
  version 2 -- Visitas técnicas ou culturais, 100h in total
  version 4 -- Monitoria acadêmica supervisionada, no limit
"""
from __future__ import annotations

import io
import json
import re

import openpyxl
import pytest

import main
from tests.canonical_request_test_support import login_admin
from tests.test_atividade_limits_canonical import (
    _approve_direct,
    _create_request,
    _current_semester_date,
    _login_student,
    _other_past_semester_date,
    _process,
    _status,
    _student_in_matrix1,
)
from tests.versioned_test_support import isolated_versioned_app_env

SEMESTER_V, TOTAL_V, FREE_V = 3, 2, 4


@pytest.fixture()
def env(tmp_path):
    with isolated_versioned_app_env(tmp_path, "limit-audit.db") as value:
        login_admin(value["client"])
        yield value


def _row(nome):
    with main.app.app_context():
        row = main.get_db_connection().execute(
            "SELECT * FROM requisicoes WHERE nome_evento=?", (nome,)
        ).fetchone()
    return dict(row) if row else None


def _student_submit(client, student, version_id, nome, data_evento, horas):
    _login_student(client, student["usuario_id"])
    response = client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(version_id), "nome_evento": nome,
        "data_evento": data_evento, "horas_solicitadas": str(horas),
    })
    login_admin(client)
    return response


def _flash_after(response, client):
    assert response.status_code == 302
    return client.get(response.headers["Location"]).get_data(as_text=True)


def _page_confirmation(response):
    """The over-limit figures a 409 page embeds for its confirmation dialog."""
    assert response.status_code == 409
    match = re.search(
        r'<script id="limit-confirmation-json" type="application/json">(.*?)</script>',
        response.get_data(as_text=True), re.S,
    )
    assert match, "confirmation figures missing"
    return json.loads(match.group(1))


def _line(confirmation, kind):
    return next(line for line in confirmation["lines"] if line["kind"] == kind)


def _student_submit_confirmed(client, student, version_id, nome, data_evento, horas):
    """Submit, get the figures back, confirm them: the student's two steps."""
    _login_student(client, student["usuario_id"])
    data = {"atividade_versao_id": str(version_id), "nome_evento": nome,
            "data_evento": data_evento, "horas_solicitadas": str(horas)}
    asked = client.post("/aluno/nova-requisicao", data=data)
    confirmation = _page_confirmation(asked)
    response = client.post("/aluno/nova-requisicao", data={**data, "confirmacao_limite": confirmation["fingerprint"]})
    login_admin(client)
    return confirmation, response


def _process_confirmed(client, req_id, *, status="Deferida", horas=None):
    asked = _process(client, req_id, status=status, horas=horas)
    confirmation = _page_confirmation(asked)
    data = {"status": status, "confirmacao_limite": confirmation["fingerprint"]}
    if horas is not None:
        data["horas_deferidas"] = str(horas)
    return confirmation, client.post(f"/admin/processar_requisicao/{req_id}", data=data)


# ------------------------------------------------- student creation / editing


def test_student_creation_accepts_an_over_semester_limit_request_as_pendente(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Hist 15h", today, 15)["id"])

    # 15h already approved in the event's semester + 10h requested > 20h limit,
    # and a single 25h request alone exceeds it: unconfirmed, nothing is
    # stored; confirmed, both are stored with the hours asked, no truncation.
    for nome, horas in (("Over sem 10h", 10), ("Over sem 25h", 25)):
        unconfirmed = _student_submit(client, student, SEMESTER_V, nome, today, horas)
        assert unconfirmed.status_code == 409 and _row(nome) is None
        confirmation, response = _student_submit_confirmed(client, student, SEMESTER_V, nome, today, horas)
        line = _line(confirmation, "semestral")
        assert (line["limit"], line["approved"], line["requested"], line["projected"], line["excess"]) == (
            20.0, 15.0, float(horas), 15.0 + horas, 15.0 + horas - 20.0)
        assert response.status_code == 302 and response.headers["Location"].endswith("/aluno/dashboard")
        row = _row(nome)
        assert row["status"] == "Pendente" and row["horas_solicitadas"] == horas


def test_student_creation_accepts_an_over_total_limit_request_as_pendente(env):
    client, student = env["client"], _student_in_matrix1()
    _approve_direct(_create_request(
        client, student["aluno_id"], TOTAL_V, "Hist 95h", _other_past_semester_date(), 95)["id"])
    confirmation, response = _student_submit_confirmed(
        client, student, TOTAL_V, "Over total", _current_semester_date(), 20)
    assert (_line(confirmation, "total")["projected"], _line(confirmation, "total")["excess"]) == (115.0, 15.0)
    assert response.status_code == 302
    assert _row("Over total")["status"] == "Pendente"


def test_student_edit_can_raise_hours_past_the_limit(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _student_submit(client, student, SEMESTER_V, "Edit me", today, 5)
    row = _row("Edit me")
    _login_student(client, student["usuario_id"])
    data = {"nome_evento": "Edit me", "data_evento": today, "horas_solicitadas": "50"}
    asked = client.post(f"/aluno/requisicoes/{row['id']}", data=data)
    assert _row("Edit me")["horas_solicitadas"] == 5  # unconfirmed: unchanged
    confirmation = _page_confirmation(asked)
    response = client.post(f"/aluno/requisicoes/{row['id']}",
                           data={**data, "confirmacao_limite": confirmation["fingerprint"]})
    assert response.status_code == 302
    edited = _row("Edit me")
    assert edited["horas_solicitadas"] == 50 and edited["status"] == "Pendente"


def test_student_may_submit_for_a_semester_that_has_already_ended(env):
    client, student = env["client"], _student_in_matrix1()
    past = _other_past_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Past full", past, 20)["id"])
    _, response = _student_submit_confirmed(client, student, SEMESTER_V, "Late past", past, 5)
    assert response.status_code == 302
    late = _row("Late past")
    assert late["status"] == "Pendente" and late["data_evento"] == past
    assert late["data_solicitacao"][:10] > past  # submitted after that semester
    # The deferment counts it against the EVENT semester (already full).
    assert _page_confirmation(_process(client, late["id"]))["exceeded"] is True
    assert _status(late["id"]) == "Pendente"
    current = _create_request(client, student["aluno_id"], SEMESTER_V, "Now ok", _current_semester_date(), 5)
    _process(client, current["id"])
    assert _status(current["id"]) == "Deferida"


def test_admin_creation_also_accepts_an_over_limit_request_as_pendente(env):
    client, student = env["client"], _student_in_matrix1()
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Admin 30h", _current_semester_date(), 30)
    assert row["status"] == "Pendente" and row["horas_solicitadas"] == 30


# ------------------------------------------------------- admin deferment guard


def test_deferment_counts_partial_hours_toward_the_total_limit(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    first = _create_request(client, student["aluno_id"], TOTAL_V, "Tot first", today, 80)
    _process(client, first["id"], status="Deferida Parcialmente", horas=60)
    assert _status(first["id"]) == "Deferida Parcialmente"

    second = _create_request(client, student["aluno_id"], TOTAL_V, "Tot second", today, 50)
    line = _line(_page_confirmation(_process(client, second["id"])), "total")
    assert _status(second["id"]) == "Pendente"  # 60 partial + 50 > 100: asks first
    assert (line["limit"], line["approved"], line["proposed"], line["projected"], line["excess"]) == (
        100.0, 60.0, 50.0, 110.0, 10.0)

    # Reaching the limit exactly asks nothing (only "> limit" does).
    _flash_after(_process(client, second["id"], status="Deferida Parcialmente", horas=40), client)
    assert _status(second["id"]) == "Deferida Parcialmente"
    third = _create_request(client, student["aluno_id"], TOTAL_V, "Tot third", today, 1)
    _process(client, third["id"])
    assert _status(third["id"]) == "Pendente"
    # Confirmed, the full hours are approved: nothing is truncated.
    _, approved = _process_confirmed(client, third["id"])
    assert approved.status_code == 302 and _status(third["id"]) == "Deferida"


def test_deferment_semester_limit_counts_full_and_partial_approvals(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    full = _create_request(client, student["aluno_id"], SEMESTER_V, "Sem full", today, 10)
    _process(client, full["id"])
    partial = _create_request(client, student["aluno_id"], SEMESTER_V, "Sem partial", today, 10)
    _process(client, partial["id"], status="Deferida Parcialmente", horas=6)
    assert (_status(full["id"]), _status(partial["id"])) == ("Deferida", "Deferida Parcialmente")

    over = _create_request(client, student["aluno_id"], SEMESTER_V, "Sem over", today, 5)
    line = _line(_page_confirmation(_process(client, over["id"])), "semestral")
    assert _status(over["id"]) == "Pendente"  # 16 + 5 > 20
    assert (line["limit"], line["approved"], line["projected"], line["excess"]) == (20.0, 16.0, 21.0, 1.0)
    _process(client, over["id"], status="Deferida Parcialmente", horas=4)
    assert _status(over["id"]) == "Deferida Parcialmente"


def test_pending_requests_reserve_no_capacity(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    a = _create_request(client, student["aluno_id"], SEMESTER_V, "Pend A", today, 15)
    b = _create_request(client, student["aluno_id"], SEMESTER_V, "Pend B", today, 15)
    assert (_status(a["id"]), _status(b["id"])) == ("Pendente", "Pendente")
    _process(client, a["id"])
    _process(client, b["id"])
    assert (_status(a["id"]), _status(b["id"])) == ("Deferida", "Pendente")


def test_activity_without_limits_is_never_refused(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    for nome in ("Free 1", "Free 2"):
        row = _create_request(client, student["aluno_id"], FREE_V, nome, today, 500)
        _process(client, row["id"])
        assert _status(row["id"]) == "Deferida"


def test_rejection_is_never_limited(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Fill", today, 20)["id"])
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Reject me", today, 5)
    # A rejection carries its justification (required for Indeferida/Devolvida).
    client.post(
        f"/admin/processar_requisicao/{row['id']}",
        data={"status": "Indeferida", "observacao": "Limite irrelevante para indeferir."},
    )
    assert _status(row["id"]) == "Indeferida"


MODAL_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "X-CSRFToken": "x",
    "X-Requested-With": "XMLHttpRequest",
}


def test_modal_post_reaches_the_same_guard_and_stays_in_the_modal(env):
    """The modal's Confirmar sends exactly this request (admin_requisicoes.html,
    executeConfirmedAction): urlencoded status, X-CSRFToken and
    X-Requested-With headers, no observacao for Deferir. Over a limit it
    answers with the figures as JSON -- no redirect for fetch to follow to
    the standalone page -- and nothing is recorded or flashed."""
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Modal fill", today, 18)["id"])
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Modal over", today, 5)

    refused = client.post(f"/admin/processar_requisicao/{row['id']}", data="status=Deferida", headers=MODAL_HEADERS)
    assert refused.status_code == 409
    payload = refused.get_json()
    assert payload["ok"] is False and set(payload) == {"ok", "limit_confirmation"}
    confirmation = payload["limit_confirmation"]
    assert confirmation["stale"] is False and confirmation["exceeded"] is True
    assert (_line(confirmation, "semestral")["approved"], _line(confirmation, "semestral")["excess"]) == (18.0, 3.0)
    assert _status(row["id"]) == "Pendente"
    # Nothing was flashed for a later page to show out of context.
    assert "Limite semestral" not in client.get("/admin/requisicoes").get_data(as_text=True)

    # Success keeps its redirect to the list, which the modal follows.
    accepted = client.post(f"/admin/processar_requisicao/{row['id']}",
                           data="status=Deferida+Parcialmente&horas_deferidas=2&observacao=ok", headers=MODAL_HEADERS)
    assert accepted.status_code == 302
    assert accepted.headers["Location"].endswith("/admin/requisicoes")
    assert _status(row["id"]) == "Deferida Parcialmente"


def test_full_page_form_over_limit_comes_back_with_the_figures(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Page fill", today, 18)["id"])
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Page over", today, 5)
    refused = client.post(f"/admin/processar_requisicao/{row['id']}", data={"status": "Deferida"})
    confirmation = _page_confirmation(refused)
    assert _line(confirmation, "semestral")["limit"] == 20.0
    assert 'id="limit-confirmation-dialog"' in refused.get_data(as_text=True)
    assert _status(row["id"]) == "Pendente"


def test_modal_refusal_of_an_invalid_event_date_stays_in_the_modal(env):
    client, student = env["client"], _student_in_matrix1()
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Bad date", _current_semester_date(), 5)
    with main.app.app_context():
        conn = main.get_db_connection()
        conn.execute("UPDATE requisicoes SET data_evento=? WHERE id=?", ("sem data", row["id"]))
        conn.commit()
    refused = client.post(f"/admin/processar_requisicao/{row['id']}", data="status=Deferida", headers=MODAL_HEADERS)
    assert refused.status_code == 422
    assert refused.get_json()["message"] == "Informe uma data válida para o evento."
    assert _status(row["id"]) == "Pendente"


@pytest.mark.parametrize("body, status_code, message", [
    ("status=Aprovada", 422, "Status de processamento inválido."),
    ("status=Indeferida", 422, "Informe a justificativa para indeferir ou devolver a requisição."),
    ("status=Deferida+Parcialmente", 422, "Horas deferidas são obrigatórias para status 'Deferida Parcialmente'."),
    ("status=Deferida+Parcialmente&horas_deferidas=-1&observacao=x", 422, "Informe um número válido para horas deferidas."),
    ("status=Deferida&atividade_versao_id_registrada=999999", 409,
     "A atividade desta requisição foi alterada enquanto o formulário estava aberto. "
     "Confira a atividade registrada e salve novamente."),
])
def test_other_modal_refusals_answer_with_their_message(env, body, status_code, message):
    client, student = env["client"], _student_in_matrix1()
    row = _create_request(client, student["aluno_id"], FREE_V, "Other refusal", _current_semester_date(), 5)
    refused = client.post(f"/admin/processar_requisicao/{row['id']}", data=body, headers=MODAL_HEADERS)
    assert refused.status_code == status_code
    assert refused.get_json() == {"ok": False, "message": message}
    assert _status(row["id"]) == "Pendente"


def test_modal_refusal_uses_the_owner_edited_message_text(env):
    """The modal shows what the standalone page would flash: the catalog text,
    including an override saved in Mensagens de sistema."""
    from utils.messages import message_key_for_default, save_message_override

    client, student = env["client"], _student_in_matrix1()
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Override date", _current_semester_date(), 5)
    with main.app.app_context():
        conn = main.get_db_connection()
        conn.execute("UPDATE requisicoes SET data_evento=? WHERE id=?", ("sem data", row["id"]))
        save_message_override(
            conn,
            message_key_for_default("Informe uma data válida para o evento."),
            "A data do evento desta requisição não é válida.",
        )
        conn.commit()
    refused = client.post(f"/admin/processar_requisicao/{row['id']}", data="status=Deferida", headers=MODAL_HEADERS)
    assert refused.get_json() == {"ok": False, "message": "A data do evento desta requisição não é válida."}


# --------------------------------------------------------- spreadsheet import


def test_spreadsheet_import_writes_approved_rows_without_the_limit_guard(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    with main.app.app_context():
        nome = main.get_db_connection().execute(
            "SELECT b.nome_conceito FROM atividade_versao v JOIN atividade_base b"
            " ON b.id=v.atividade_base_id WHERE v.id=?", (SEMESTER_V,)
        ).fetchone()[0]
    with main.app.app_context():
        matricula = main.get_db_connection().execute(
            "SELECT matricula FROM alunos WHERE id=?", (student["aluno_id"],)
        ).fetchone()[0]
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Requisições"
    sheet.append(["Matrícula"] + [""] * 8)
    sheet.append(["header"] + [""] * 8)
    sheet.append([matricula, "", "", "", "", nome, 50, today, "Deferido"])
    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    response = client.post("/admin/importar_requisicoes",
                           data={"arquivo_excel": (buffer, "audit.xlsx")},
                           content_type="multipart/form-data")
    assert response.status_code in (200, 302)
    with main.app.app_context():
        imported = main.get_db_connection().execute(
            "SELECT status, horas_solicitadas, horas_deferidas FROM requisicoes"
            " WHERE aluno_id=? AND observacao LIKE 'Importado da planilha%'", (student["aluno_id"],)
        ).fetchall()
    # 50h approved against a 20h semester limit, with no refusal.
    assert [tuple(r) for r in imported] == [("Deferida", 50.0, 50.0)]
