"""ACAD-PROGRESS-03 item 1: a request's hours are a finite number >= 0 on
every path that writes them (app.request_hours).

NaN compares false against every limit and passes as "within"; ``inf`` (or an
overflow such as ``1e309``) would be stored as hours. Each path refuses them
with its own message and writes nothing. Fictitious data only.
"""
from __future__ import annotations

from io import BytesIO

import openpyxl
import pytest

import main
from app.request_hours import requested_hours
from tests.test_atividade_limits_canonical import (
    _create_request,
    _current_semester_date,
    _login_student,
    _student_in_matrix1,
)
from tests.test_request_limit_confirmation_ui_b51 import (  # noqa: F401  (env is a fixture)
    FREE_V,
    MODAL_HEADERS,
    _by_name,
    _flashes,
    _row,
    env,
)
from tests.canonical_request_test_support import login_admin

REFUSED = ("inf", "-inf", "Infinity", "nan", "1e309", "-1", "abc")
HOURS_MESSAGE = "Informe um valor válido para horas solicitadas."


@pytest.mark.parametrize("raw, expected", [
    ("12", 12.0), (" 7.5 ", 7.5), ("0", 0.0), (3, 3.0), (2.25, 2.25),
    ("inf", None), ("-inf", None), ("Infinity", None), ("nan", None), ("1e309", None),
    (float("nan"), None), (float("inf"), None), ("-1", None), ("abc", None), ("", None),
    (None, None), (True, None),
])
def test_requested_hours_accepts_only_a_finite_number_of_zero_or_more(raw, expected):
    assert requested_hours(raw) == expected


def test_the_administrator_create_refuses_every_non_finite_count(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    for raw in REFUSED:
        with client.session_transaction() as session:
            session.pop("_flashes", None)
        response = client.post("/admin/requisicoes/nova", data={
            "aluno_id": str(student["aluno_id"]), "atividade_versao_id": str(FREE_V),
            "nome_evento": f"Oficina de horas {raw}", "data_evento": today, "horas_solicitadas": raw})
        assert response.status_code == 302, raw
        assert ("error", HOURS_MESSAGE) in _flashes(client), raw
        assert _by_name(f"Oficina de horas {raw}") is None, raw


def test_the_administrator_edit_refuses_and_keeps_the_stored_hours(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    row = _create_request(client, student["aluno_id"], FREE_V, "Palestra de segurança de voo", today, 5)
    for raw in REFUSED:
        with client.session_transaction() as session:
            session.pop("_flashes", None)
        client.post(f"/admin/requisicoes/{row['id']}/editar", data={
            "edit_target_id": str(row["id"]), "atividade_versao_id": str(FREE_V),
            "nome_evento": "Palestra de segurança de voo",
            "data_evento": today, "horas_solicitadas": raw})
        assert ("error", HOURS_MESSAGE) in _flashes(client), raw
        assert _row(row["id"])["horas_solicitadas"] == 5.0, raw


def test_a_partial_approval_refuses_every_non_finite_count(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    row = _create_request(client, student["aluno_id"], FREE_V, "Seminário de meteorologia", today, 8)
    for raw in REFUSED:
        refused = client.post(f"/admin/processar_requisicao/{row['id']}",
                              data=f"status=Deferida+Parcialmente&horas_deferidas={raw}&observacao=x",
                              headers=MODAL_HEADERS)
        assert refused.status_code == 422, raw
        assert refused.get_json()["message"] == "Informe um número válido para horas deferidas.", raw
    stored = _row(row["id"])
    assert stored["status"] == "Pendente" and stored["horas_deferidas"] is None


def test_the_student_create_refuses_with_the_form_back(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _login_student(client, student["usuario_id"])
    for raw in REFUSED + ("",):
        name = f"Curso de navegação aérea {raw}"
        response = client.post("/aluno/nova-requisicao", data={
            "atividade_versao_id": str(FREE_V), "nome_evento": name, "data_evento": today,
            "horas_solicitadas": raw})
        assert response.status_code == 422, raw
        page = response.get_data(as_text=True)
        assert HOURS_MESSAGE in page and name in page, raw  # the typed values come back
        assert _by_name(name) is None, raw


def test_the_student_edit_refuses_a_submitted_value_and_keeps_an_omitted_one(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _login_student(client, student["usuario_id"])
    client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(FREE_V), "nome_evento": "Visita ao centro de controle",
        "data_evento": today, "horas_solicitadas": "3"})
    mine = _by_name("Visita ao centro de controle")
    for raw in REFUSED:
        edited = client.post(f"/aluno/requisicoes/{mine['id']}", data={
            "nome_evento": "Visita ao centro de controle", "data_evento": today, "horas_solicitadas": raw})
        assert edited.status_code == 422, raw
        assert HOURS_MESSAGE in edited.get_data(as_text=True), raw
        assert _row(mine["id"])["horas_solicitadas"] == 3.0, raw
    blank = client.post(f"/aluno/requisicoes/{mine['id']}", data={
        "nome_evento": "Visita ao centro de controle", "data_evento": today, "horas_solicitadas": "  "})
    assert blank.status_code == 422 and _row(mine["id"])["horas_solicitadas"] == 3.0
    for omitted in ({}, {"horas_solicitadas": ""}):
        kept = client.post(f"/aluno/requisicoes/{mine['id']}", data={
            "nome_evento": "Visita ao centro de controle", "data_evento": today, **omitted})
        assert kept.status_code == 302 and _row(mine["id"])["horas_solicitadas"] == 3.0, omitted


def test_the_import_reads_a_non_finite_cell_as_unreadable_hours(env):
    client = env["client"]
    login_admin(client)
    with main.app.app_context():
        conn = main.get_db_connection()
        activity_name = conn.execute(
            """SELECT b.nome_conceito FROM atividade_versao v
                 JOIN atividade_base b ON b.id=v.atividade_base_id WHERE v.id=?""", (FREE_V,)
        ).fetchone()[0]
        matricula = conn.execute(
            "SELECT matricula FROM alunos WHERE id=?", (_student_in_matrix1()["aluno_id"],)).fetchone()[0]
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Requisições"
    for offset, hours in enumerate(("inf", "nan", "1e309")):
        sheet.cell(row=3 + offset, column=1, value=matricula)
        sheet.cell(row=3 + offset, column=6, value=activity_name)
        sheet.cell(row=3 + offset, column=7, value=hours)
        sheet.cell(row=3 + offset, column=8, value="2026-05-10")
    payload = BytesIO()
    workbook.save(payload)
    payload.seek(0)
    client.post("/admin/importar_requisicoes", data={"arquivo_excel": (payload, "horas.xlsx")},
                content_type="multipart/form-data")
    with main.app.app_context():
        hours = [row[0] for row in main.get_db_connection().execute(
            "SELECT horas_solicitadas FROM requisicoes WHERE observacao LIKE 'Importado da planilha linha %'"
            " ORDER BY id").fetchall()]
    # Unreadable hours have always imported as 0 with a warning; non-finite ones now do too.
    assert hours == [0.0, 0.0, 0.0]
