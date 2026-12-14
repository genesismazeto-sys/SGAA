"""UI-B51 (ACAD-PROGRESS-01): over-limit submissions and approvals after confirmation.

Owner: ``app/request_limit_assessment.py`` (figures + fingerprint); callers:
``admin_processar_requisicao`` (modal JSON / standalone page) and the student
create / edit handlers with their preflight ``POST /aluno/requisicoes/limites``.
Nothing is ever truncated; a confirmation made against other figures is
refused by the server and nothing is written.

Matrix 1 fixture rules (frozen into each request's snapshot):
  version 3 -- 20h per semester; version 2 -- 100h in total; version 4 -- no limit.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

import main
from app.request_limit_assessment import (
    assess_request_hours,
    confirmation_matches,
    needs_confirmation,
)
from app.versioning.request_limits import SEMESTRAL, TOTAL
from tests.canonical_request_test_support import login_admin
from tests.test_atividade_limits_canonical import (
    _approve_direct,
    _create_request,
    _current_semester_date,
    _login_student,
    _other_past_semester_date,
    _status,
    _student_in_matrix1,
)
from tests.versioned_test_support import isolated_versioned_app_env

SEMESTER_V, TOTAL_V, FREE_V = 3, 2, 4
MODAL_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "X-CSRFToken": "x",
    "X-Requested-With": "XMLHttpRequest",
}

# ------------------------------------------------------------------ owner unit


def _rule(semestre=None, total=None, base=70):
    return SimpleNamespace(atividade_base_id=base, atividade_versao_id=base * 10, eixo="AAC",
                           limite_semestre=semestre, limite_total=total)


def _approved(request_id, horas, data="2026-03-10", base=70, semestre=20, total=None):
    return SimpleNamespace(request_id=request_id, aluno_id=1, atividade_base_id=base, eixo="AAC",
                           limite_semestre=semestre, limite_total=total, data_evento=data,
                           status="Deferida", approved_hours=float(horas))


def _assess(history, rule, horas, proposed=None, data="2026-04-01", exclude=99):
    return assess_request_hours(history, rule, data_evento=data, horas_solicitadas=horas,
                                horas_propostas=horas if proposed is None else proposed,
                                exclude_request_id=exclude)


def test_an_activity_without_limits_has_nothing_to_confirm():
    assessment = _assess([_approved(1, 500, semestre=None)], _rule(), 50)
    assert assessment.lines == () and assessment.exceeded is False
    assert needs_confirmation(assessment, "") is False


def test_semester_line_counts_only_the_event_semester_and_excludes_the_request():
    rule = _rule(semestre=20)
    history = [_approved(1, 12), _approved(2, 30, data="2025-09-10"), _approved(99, 15)]
    line, = _assess(history, rule, 10).lines
    assert (line.kind, line.semester, line.limit, line.approved) == (SEMESTRAL, "2026/1", 20.0, 12.0)
    assert (line.requested, line.proposed, line.projected, line.excess, line.exceeded) == (
        10.0, 10.0, 22.0, 2.0, True)
    assert line.as_dict()["semester_label"] == "1S/2026"


def test_reaching_a_limit_exactly_asks_nothing():
    assessment = _assess([_approved(1, 12)], _rule(semestre=20), 8)
    assert assessment.exceeded is False and assessment.lines[0].excess == 0.0
    assert needs_confirmation(assessment, None) is False


def test_both_limits_are_assessed_and_the_proposed_hours_drive_the_projection():
    rule = _rule(semestre=40, total=60)
    history = [_approved(1, 30, semestre=40, total=60), _approved(2, 25, data="2025-09-01", semestre=40, total=60)]
    semester, total = _assess(history, rule, 20, proposed=5).lines
    assert (semester.kind, semester.approved, semester.projected, semester.exceeded) == (SEMESTRAL, 30.0, 35.0, False)
    assert (total.kind, total.approved, total.requested, total.proposed) == (TOTAL, 55.0, 20.0, 5.0)
    assert (total.projected, total.excess, total.exceeded) == (60.0, 0.0, False)
    over = _assess(history, rule, 20, proposed=6)
    assert over.exceeded and [line.exceeded for line in over.lines] == [False, True]


def test_an_unknown_event_semester_is_reported_not_guessed():
    assessment = _assess([_approved(1, 30)], _rule(semestre=20, total=100), 5, data="sem data")
    assert assessment.semester_unknown is True
    assert [line.kind for line in assessment.lines] == [TOTAL]


def test_the_fingerprint_ties_the_confirmation_to_every_figure():
    rule = _rule(semestre=20, total=100)
    history = [_approved(1, 15, semestre=20, total=100)]
    base = _assess(history, rule, 10)
    assert base.exceeded and len(base.fingerprint) == 64
    assert _assess(history, rule, 10).fingerprint == base.fingerprint  # deterministic
    assert confirmation_matches(base, base.fingerprint) and not needs_confirmation(base, base.fingerprint)
    variants = [
        _assess(history + [_approved(2, 1, semestre=20, total=100)], rule, 10),  # approved changed
        _assess(history, rule, 11),  # hours changed
        _assess(history, rule, 10, proposed=9),  # proposed changed
        _assess(history, rule, 10, data="2026-09-01"),  # semester changed
        _assess(history, _rule(semestre=20, total=100, base=71), 10),  # rule changed
        _assess(history, _rule(semestre=21, total=100), 10),  # limit changed
        _assess(history, rule, 10, exclude=98),  # another request
    ]
    for variant in variants:
        assert variant.fingerprint != base.fingerprint
        assert not confirmation_matches(variant, base.fingerprint)
    assert not confirmation_matches(base, "") and not confirmation_matches(base, None)
    assert not confirmation_matches(base, base.fingerprint[:-1] + "0")


# ------------------------------------------------------------------ app routes


@pytest.fixture()
def env(tmp_path):
    with isolated_versioned_app_env(tmp_path, "limit-confirmation.db") as value:
        login_admin(value["client"])
        yield value


def _row(req_id):
    with main.app.app_context():
        return dict(main.get_db_connection().execute(
            "SELECT * FROM requisicoes WHERE id=?", (req_id,)).fetchone())


def _by_name(nome):
    with main.app.app_context():
        row = main.get_db_connection().execute(
            "SELECT * FROM requisicoes WHERE nome_evento=?", (nome,)).fetchone()
    return dict(row) if row else None


def _decide(client, req_id, body):
    return client.post(f"/admin/processar_requisicao/{req_id}", data=body, headers=MODAL_HEADERS)


def test_admin_full_approval_over_the_limit_records_the_full_hours_once_confirmed(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Fill 18", today, 18)["id"])
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Over 6", today, 6)

    asked = _decide(client, row["id"], "status=Deferida")
    confirmation = asked.get_json()["limit_confirmation"]
    assert asked.status_code == 409 and _row(row["id"])["status"] == "Pendente"
    line = confirmation["lines"][0]
    assert (line["limit"], line["approved"], line["requested"], line["proposed"], line["projected"], line["excess"]) == (
        20.0, 18.0, 6.0, 6.0, 24.0, 4.0)

    done = _decide(client, row["id"], f"status=Deferida&confirmacao_limite={confirmation['fingerprint']}")
    assert done.status_code == 302 and done.headers["Location"].endswith("/admin/requisicoes")
    stored = _row(row["id"])
    # Full approval: no truncation to the 2h left -- the request's 6h count.
    assert (stored["status"], stored["horas_deferidas"], stored["horas_solicitadas"]) == ("Deferida", None, 6.0)


def test_admin_partial_approval_over_the_limit_records_the_confirmed_hours(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], TOTAL_V, "Tot 90", today, 90)["id"])
    row = _create_request(client, student["aluno_id"], TOTAL_V, "Tot 30", today, 30)
    body = "status=Deferida+Parcialmente&horas_deferidas=25&observacao=Parcial"
    confirmation = _decide(client, row["id"], body).get_json()["limit_confirmation"]
    line = confirmation["lines"][0]
    assert (line["kind"], line["requested"], line["proposed"], line["projected"], line["excess"]) == (
        "total", 30.0, 25.0, 115.0, 15.0)
    # A confirmation is for those hours only: 26h is other figures.
    other = _decide(client, row["id"], body.replace("=25", "=26") + f"&confirmacao_limite={confirmation['fingerprint']}")
    assert other.status_code == 409 and other.get_json()["limit_confirmation"]["stale"] is True
    assert _row(row["id"])["status"] == "Pendente"
    done = _decide(client, row["id"], body + f"&confirmacao_limite={confirmation['fingerprint']}")
    assert done.status_code == 302
    stored = _row(row["id"])
    assert (stored["status"], stored["horas_deferidas"]) == ("Deferida Parcialmente", 25.0)


def test_a_confirmation_made_before_another_approval_is_stale(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Base 16", today, 16)["id"])
    first = _create_request(client, student["aluno_id"], SEMESTER_V, "First 6", today, 6)
    second = _create_request(client, student["aluno_id"], SEMESTER_V, "Second 5", today, 5)
    seen = _decide(client, second["id"], "status=Deferida").get_json()["limit_confirmation"]

    # Meanwhile another approval of the same student and rule is recorded.
    first_seen = _decide(client, first["id"], "status=Deferida").get_json()["limit_confirmation"]
    assert _decide(client, first["id"], f"status=Deferida&confirmacao_limite={first_seen['fingerprint']}").status_code == 302

    stale = _decide(client, second["id"], f"status=Deferida&confirmacao_limite={seen['fingerprint']}")
    payload = stale.get_json()["limit_confirmation"]
    assert stale.status_code == 409 and payload["stale"] is True
    assert payload["lines"][0]["approved"] == 22.0 and payload["fingerprint"] != seen["fingerprint"]
    stored = _row(second["id"])
    assert (stored["status"], stored["data_processamento"], stored["admin_id"]) == ("Pendente", None, None)


def test_a_confirmation_never_transfers_to_another_request(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Fill 20", today, 20)["id"])
    a = _create_request(client, student["aluno_id"], SEMESTER_V, "Twin A", today, 4)
    b = _create_request(client, student["aluno_id"], SEMESTER_V, "Twin B", today, 4)
    fingerprint = _decide(client, a["id"], "status=Deferida").get_json()["limit_confirmation"]["fingerprint"]
    refused = _decide(client, b["id"], f"status=Deferida&confirmacao_limite={fingerprint}")
    assert refused.status_code == 409 and _row(b["id"])["status"] == "Pendente"


def test_within_the_limit_and_without_limits_nothing_is_asked(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    within = _create_request(client, student["aluno_id"], SEMESTER_V, "Within 20", today, 20)
    free = _create_request(client, student["aluno_id"], FREE_V, "Free 500", today, 500)
    for row in (within, free):
        assert _decide(client, row["id"], "status=Deferida").status_code == 302
        assert _status(row["id"]) == "Deferida"


def test_rejections_and_returns_never_ask(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Full", today, 20)["id"])
    for status in ("Indeferida", "Devolvida"):
        row = _create_request(client, student["aluno_id"], SEMESTER_V, f"No ask {status}", today, 5)
        assert _decide(client, row["id"], f"status={status}&observacao=Motivo").status_code == 302
        assert _status(row["id"]) == status


def test_the_standalone_page_comes_back_with_the_decision_and_the_dialog(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], TOTAL_V, "Page 95", today, 95)["id"])
    row = _create_request(client, student["aluno_id"], TOTAL_V, "Page 20", today, 20)
    page = client.post(f"/admin/processar_requisicao/{row['id']}", data={
        "status": "Deferida Parcialmente", "horas_deferidas": "10", "observacao": "Texto digitado",
    })
    html = page.get_data(as_text=True)
    assert page.status_code == 409
    assert 'id="limit-confirmation-dialog"' in html and 'data-limit-actor="admin"' in html
    assert 'name="confirmacao_limite"' in html and "Texto digitado</textarea>" in html
    assert '"horas_deferidas": "10"' in html and '"status": "Deferida Parcialmente"' in html
    confirmation = json.loads(re.search(
        r'<script id="limit-confirmation-json" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert confirmation["lines"][0]["excess"] == 5.0 and confirmation["stale"] is False
    assert _status(row["id"]) == "Pendente"


# ------------------------------------------------------------- student side


def _preflight(client, **payload):
    return client.post("/aluno/requisicoes/limites", json=payload)


def test_preflight_reports_the_same_figures_the_post_requires(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Hist 15", today, 15)["id"])
    _login_student(client, student["usuario_id"])

    within = _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=today, horas_solicitadas="5")
    assert within.status_code == 200 and within.get_json()["exceeded"] is False

    over = _preflight(client, atividade_versao_id=str(SEMESTER_V), data_evento=today, horas_solicitadas="8")
    payload = over.get_json()
    assert payload["ok"] and payload["exceeded"] and payload["lines"][0]["projected"] == 23.0

    form = {"atividade_versao_id": str(SEMESTER_V), "nome_evento": "Palestra de extensão",
            "data_evento": today, "horas_solicitadas": "8", "observacao": "Certificado anexo"}
    refused = client.post("/aluno/nova-requisicao", data=form)
    html = refused.get_data(as_text=True)
    assert refused.status_code == 409 and _by_name("Palestra de extensão") is None
    # UI-B27: the typed values come back with the dialog.
    assert "Palestra de extensão" in html and 'data-limit-actor="aluno"' in html
    accepted = client.post("/aluno/nova-requisicao", data={**form, "confirmacao_limite": payload["fingerprint"]})
    assert accepted.status_code == 302
    stored = _by_name("Palestra de extensão")
    assert (stored["status"], stored["horas_solicitadas"]) == ("Pendente", 8.0)


def test_preflight_refuses_what_the_student_could_not_submit(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    other = _create_request(client, student["aluno_id"], SEMESTER_V, "Mine", today, 5)
    _login_student(client, student["usuario_id"])
    assert _preflight(client, atividade_versao_id=999, data_evento=today, horas_solicitadas="5").status_code == 422
    assert _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=today, horas_solicitadas="x").status_code == 422
    assert _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=today, horas_solicitadas="-1").status_code == 422
    assert _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=today, horas_solicitadas="5",
                      requisicao_id=other["id"] + 1000).status_code == 404
    assert _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=today, horas_solicitadas="5",
                      requisicao_id=other["id"]).status_code == 200


def test_preflight_is_for_students_only(env):
    client = env["client"]  # logged in as administrator
    response = client.post("/aluno/requisicoes/limites", json={"atividade_versao_id": SEMESTER_V})
    assert response.status_code in (302, 403)


def test_a_student_confirmation_made_before_an_approval_is_stale(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    pending = _create_request(client, student["aluno_id"], SEMESTER_V, "Pending 15", today, 15)
    _login_student(client, student["usuario_id"])
    form = {"atividade_versao_id": str(SEMESTER_V), "nome_evento": "Semana acadêmica",
            "data_evento": today, "horas_solicitadas": "21"}
    seen = _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=today, horas_solicitadas="21").get_json()
    _approve_direct(pending["id"])  # the administrator approves meanwhile
    refused = client.post("/aluno/nova-requisicao", data={**form, "confirmacao_limite": seen["fingerprint"]})
    assert refused.status_code == 409 and _by_name("Semana acadêmica") is None
    html = refused.get_data(as_text=True)
    confirmation = json.loads(re.search(
        r'<script id="limit-confirmation-json" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert confirmation["stale"] is True and confirmation["lines"][0]["approved"] == 15.0


def test_editing_into_another_limited_activity_uses_that_activity_rule(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], TOTAL_V, "Tot 95", today, 95)["id"])
    _login_student(client, student["usuario_id"])
    client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(FREE_V), "nome_evento": "Monitoria de cálculo",
        "data_evento": today, "horas_solicitadas": "10"})
    row = _by_name("Monitoria de cálculo")
    assert row is not None and row["atividade_versao_id"] == FREE_V
    form = {"atividade_versao_id": str(TOTAL_V), "atividade_versao_id_registrada": str(FREE_V),
            "tipo_atividade": "Acadêmica Complementar", "nome_evento": "Monitoria de cálculo",
            "data_evento": today, "horas_solicitadas": "10"}
    preflight = _preflight(client, atividade_versao_id=TOTAL_V, data_evento=today, horas_solicitadas="10",
                           requisicao_id=row["id"]).get_json()
    assert preflight["exceeded"] and preflight["lines"][0]["kind"] == "total"
    refused = client.post(f"/aluno/requisicoes/{row['id']}", data=form)
    assert refused.status_code == 409 and _row(row["id"])["atividade_versao_id"] == FREE_V
    accepted = client.post(f"/aluno/requisicoes/{row['id']}",
                           data={**form, "confirmacao_limite": preflight["fingerprint"]})
    assert accepted.status_code == 302 and _row(row["id"])["atividade_versao_id"] == TOTAL_V


def test_the_read_only_view_offers_no_limit_check(env):
    client, student = env["client"], _student_in_matrix1()
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Read only", _other_past_semester_date(), 5)
    _login_student(client, student["usuario_id"])
    html = client.get(f"/aluno/requisicoes/{row['id']}?view=1").get_data(as_text=True)
    assert "data-limit-check" not in html and 'id="limit-confirmation-dialog"' not in html


def test_the_dialog_notes_say_confirmed_hours_count_up_to_the_axis_requirement():
    """ACAD-PROGRESS-02: activity limits only ask; every approved hour counts
    toward the student's progress, which credits each axis up to its requirement."""
    with main.app.test_request_context():
        macro = main.app.jinja_env.get_template("components/limit_confirmation_dialog.html").module
        admin, aluno = str(macro.limit_confirmation_dialog("admin")), str(macro.limit_confirmation_dialog("aluno"))
    assert "contam no progresso do aluno até a carga horária exigida em cada eixo" in admin
    assert "a coordenação decide quantas horas deferir." in aluno
    for text in (admin, aluno):
        assert "dentro dos limites" not in text and "considera apenas" not in text


# ------------------------------------------------ R2 review repairs (S1-S4)


def _flashes(client):
    with client.session_transaction() as session:
        return list(session.get("_flashes") or [])


def test_a_full_approval_counts_the_hours_as_they_are_when_it_is_written(env, monkeypatch):
    """S1: the handler read 2h (within 18 + 2 = 20); the student's edit to 10h
    lands before the lock. The approval is assessed on 10h and asks first."""
    from app import request_limit_assessment as owner

    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Fill 18h", today, 18)["id"])
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Edited before the lock", today, 2)
    original = owner.lock_student_requests

    def edit_lands_first(conn, aluno_id):
        conn.execute("UPDATE requisicoes SET horas_solicitadas=10 WHERE id=?", (row["id"],))
        return original(conn, aluno_id)

    monkeypatch.setattr(owner, "lock_student_requests", edit_lands_first)
    asked = _decide(client, row["id"], "status=Deferida")
    assert asked.status_code == 409
    line = asked.get_json()["limit_confirmation"]["lines"][0]
    assert (line["requested"], line["proposed"], line["projected"]) == (10.0, 10.0, 28.0)
    stored = _row(row["id"])
    assert (stored["status"], stored["horas_solicitadas"]) == ("Pendente", 2.0)  # rolled back


def test_an_edit_between_assessment_and_write_matches_no_row(env, monkeypatch):
    """S1: the UPDATE is guarded on the hours and date assessed."""
    from app import request_limit_assessment as owner
    from app.views.admin import requisicoes as view

    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Racing edit", today, 5)
    original = owner.assess_approval_under_lock

    def edited_meanwhile(conn, **kwargs):
        locked = original(conn, **kwargs)
        conn.execute("UPDATE requisicoes SET horas_solicitadas=19 WHERE id=?", (row["id"],))
        return locked

    monkeypatch.setattr(view, "assess_approval_under_lock", edited_meanwhile)
    refused = _decide(client, row["id"], "status=Deferida")
    assert refused.status_code == 409
    assert refused.get_json()["message"] == (
        "Esta requisição foi alterada enquanto o formulário estava aberto. "
        "Reabra a requisição e confira os dados antes de salvar.")
    stored = _row(row["id"])
    assert (stored["status"], stored["horas_solicitadas"], stored["data_processamento"]) == ("Pendente", 5.0, None)


@pytest.mark.parametrize("typed", ["", "sem data", "dd/mm/yyyy"])
def test_an_edit_is_assessed_on_the_date_it_will_save(env, typed):
    """S2: empty or unreadable keeps the stored date; dd/mm/yyyy is that date."""
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    year, month, day = today.split("-")
    typed_date = f"{day}/{month}/{year}" if typed == "dd/mm/yyyy" else typed
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Base 15h", today, 15)["id"])
    _login_student(client, student["usuario_id"])
    client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(SEMESTER_V), "nome_evento": "Mesa-redonda sobre ética",
        "data_evento": today, "horas_solicitadas": "4"})
    row = _by_name("Mesa-redonda sobre ética")
    data = {"nome_evento": "Mesa-redonda sobre ética", "data_evento": typed_date, "horas_solicitadas": "50"}
    refused = client.post(f"/aluno/requisicoes/{row['id']}", data=data)
    assert refused.status_code == 409 and _row(row["id"])["horas_solicitadas"] == 4.0
    preflight = _preflight(client, atividade_versao_id=SEMESTER_V, data_evento=typed_date,
                           horas_solicitadas="50", requisicao_id=row["id"]).get_json()
    assert preflight["exceeded"] and preflight["lines"][0]["semester"] is not None
    accepted = client.post(f"/aluno/requisicoes/{row['id']}",
                           data={**data, "confirmacao_limite": preflight["fingerprint"]})
    assert accepted.status_code == 302
    stored = _row(row["id"])
    assert (stored["horas_solicitadas"], stored["data_evento"]) == (50.0, today)


def test_an_edit_to_an_impossible_date_under_a_semester_limit_is_refused(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _login_student(client, student["usuario_id"])
    client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(SEMESTER_V), "nome_evento": "Palestra impossível",
        "data_evento": today, "horas_solicitadas": "4"})
    row = _by_name("Palestra impossível")
    refused = client.post(f"/aluno/requisicoes/{row['id']}", data={
        "nome_evento": "Palestra impossível", "data_evento": "31/02/2026", "horas_solicitadas": "50"})
    assert refused.status_code == 422
    assert "Informe uma data válida para o evento." in refused.get_data(as_text=True)
    stored = _row(row["id"])
    assert (stored["horas_solicitadas"], stored["data_evento"]) == (4.0, today)


def test_a_new_request_with_an_unreadable_date_under_a_semester_limit_is_refused(env):
    """S2: no semester to count in is never 'within the limit'."""
    client, student = env["client"], _student_in_matrix1()
    _login_student(client, student["usuario_id"])
    refused = client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(SEMESTER_V), "nome_evento": "Jornada sem data",
        "data_evento": "sem data", "horas_solicitadas": "50"})
    assert refused.status_code == 422 and _by_name("Jornada sem data") is None
    assert "Informe uma data válida para o evento." in refused.get_data(as_text=True)


def test_non_finite_hours_never_pass_as_within_the_limit(env):
    client, student = env["client"], _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], TOTAL_V, "Tot 95h", today, 95)["id"])
    row = _create_request(client, student["aluno_id"], TOTAL_V, "Partial nan", today, 20)
    for value in ("nan", "inf"):
        refused = _decide(client, row["id"], f"status=Deferida+Parcialmente&horas_deferidas={value}&observacao=x")
        assert refused.status_code == 422
        assert refused.get_json()["message"] == "Informe um número válido para horas deferidas."
    assert _status(row["id"]) == "Pendente"
    with pytest.raises(ValueError):
        _assess([], _rule(total=10), float("nan"))

    _login_student(client, student["usuario_id"])
    assert _preflight(client, atividade_versao_id=TOTAL_V, data_evento=today, horas_solicitadas="nan").status_code == 422
    client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(TOTAL_V), "nome_evento": "Horas nan", "data_evento": today,
        "horas_solicitadas": "nan"})
    assert _by_name("Horas nan") is None
    client.post("/aluno/nova-requisicao", data={
        "atividade_versao_id": str(FREE_V), "nome_evento": "Editar nan", "data_evento": today,
        "horas_solicitadas": "3"})
    mine = _by_name("Editar nan")
    edited = client.post(f"/aluno/requisicoes/{mine['id']}", data={
        "nome_evento": "Editar nan", "data_evento": today, "horas_solicitadas": "nan"})
    assert edited.status_code == 422 and _row(mine["id"])["horas_solicitadas"] == 3.0


def test_the_preflight_refuses_a_body_that_is_not_an_object(env):
    client, student = env["client"], _student_in_matrix1()
    _login_student(client, student["usuario_id"])
    for body in ([SEMESTER_V], "5", 5):
        response = client.post("/aluno/requisicoes/limites", json=body)
        assert response.status_code == 422 and response.get_json() == {"ok": False}


def test_the_preflight_requires_the_csrf_token(env, monkeypatch):
    """S4: negative control -- the route is CSRF-protected like every POST."""
    client, student = env["client"], _student_in_matrix1()
    _login_student(client, student["usuario_id"])
    monkeypatch.setitem(main.app.config, "WTF_CSRF_ENABLED", True)
    monkeypatch.setitem(main.app.config, "WTF_CSRF_CHECK_DEFAULT", True)
    body = {"atividade_versao_id": SEMESTER_V, "data_evento": _current_semester_date(), "horas_solicitadas": "5"}
    for headers in ({}, {"X-CSRFToken": "forged"}):
        assert client.post("/aluno/requisicoes/limites", json=body, headers=headers).status_code == 400
    page = client.get("/aluno/nova-requisicao").get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', page) or re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"', page)
    response = client.post("/aluno/requisicoes/limites", json=body, headers={"X-CSRFToken": token.group(1)})
    assert response.status_code == 200 and response.get_json()["ok"] is True


# ------------------------------------------------------------ real browser

from tests.test_activity_documentation_admin_browser import (  # noqa: E402
    BINARY,
    Session,
    browser_only,
    workspace,  # noqa: F401,E402  (pytest fixture)
)

DIALOG_OPEN = "!document.getElementById('limit-confirmation-dialog').hidden"
DIALOG_GEOMETRY = r"""
(() => {
  const card = document.querySelector('#limit-confirmation-dialog .modal-card').getBoundingClientRect();
  const blocks = [...document.querySelectorAll('#limit-confirmation-dialog .limit-line')].map(b => {
    const r = b.getBoundingClientRect();
    const rows = new Set([...b.querySelectorAll('.limit-figures > div')].map(d => Math.round(d.getBoundingClientRect().top)));
    return {left: r.left, right: r.right, scroll: b.scrollWidth - b.clientWidth, rows: rows.size,
            text: b.innerText.replace(/\s+/g, ' ').trim()};
  });
  const buttons = [...document.querySelectorAll('#limit-confirmation-dialog [data-limit-choice]')].map(b => {
    const r = b.getBoundingClientRect(); return {text: b.textContent.trim(), left: r.left, right: r.right, top: r.top};
  });
  return {card: {left: card.left, right: card.right, top: card.top, bottom: card.bottom},
          viewport: {w: innerWidth, h: innerHeight}, blocks, buttons,
          focused: document.activeElement && document.activeElement.getAttribute('data-limit-choice')};
})()
"""


def _key_escape(session):
    for kind in ("rawKeyDown", "keyUp"):
        session.call("Input.dispatchKeyEvent", {"type": kind, "key": "Escape", "code": "Escape",
                                                "windowsVirtualKeyCode": 27})
    session.pump(0.2)


def _assert_dialog_fits(geo, width):
    assert geo["card"]["left"] >= 0 and geo["card"]["right"] <= geo["viewport"]["w"], (width, geo)
    assert geo["card"]["bottom"] <= geo["viewport"]["h"] + 0.5, (width, geo)
    for block in geo["blocks"]:
        assert block["scroll"] <= 0 and block["right"] <= geo["card"]["right"], (width, block)
        # Desktop: every figure of a limit on one row; a phone wraps them.
        assert block["rows"] == 1 if width >= 768 else block["rows"] >= 2, (width, block)
    texts = [b["text"] for b in geo["buttons"]]
    assert texts[0] == "Cancelar" and geo["buttons"][-1]["right"] >= geo["buttons"][0]["right"], geo
    assert geo["focused"] == "cancel"


@browser_only
def test_admin_modal_asks_cancels_and_confirms_in_a_real_browser(workspace):
    client = workspace["client"]
    login_admin(client)
    student = _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Oficina de leitura", today, 18)["id"])
    row = _create_request(client, student["aluno_id"], SEMESTER_V, "Seminário de pesquisa", today, 6)
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    try:
        for width, height in ((1440, 900), (390, 844)):
            session.call("Emulation.setDeviceMetricsOverride",
                         {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 768})
            session.goto("/admin/requisicoes")
            session.evaluate(f"window.__openExistingReqModal('{row['id']}', 'process'); true")
            session.wait_for("document.getElementById('req-modal').getAttribute('data-mode') === 'process'")
            session.pump(0.4)
            session.evaluate("document.querySelector('#req-modal [data-action=\"deferir\"]').click(); true")
            session.pump(0.2)
            session.evaluate("document.getElementById('m_footer_confirm').click(); true")
            session.wait_for(DIALOG_OPEN, timeout=10)
            session.pump(0.3)
            geo = session.evaluate(DIALOG_GEOMETRY)
            _assert_dialog_fits(geo, width)
            block = geo["blocks"][0]["text"]
            assert "Limite semestral (" in block and "20 h" in block
            assert "Já aprovadas 18 h" in block and "A deferir 6 h" in block and "Excedente 4 h" in block
            session.capture_viewport(f"uib51_admin_modal_{width}")
            # Escape closes the dialog only; the request modal stays open.
            _key_escape(session)
            assert session.evaluate(f"!({DIALOG_OPEN}) && !document.getElementById('req-modal').hidden") is True
            assert _status(row["id"]) == "Pendente"
        # Cancelar sends nothing; Confirmar records the decision.
        session.evaluate("document.getElementById('m_footer_confirm').click(); true")
        session.wait_for(DIALOG_OPEN, timeout=10)
        session.evaluate("document.querySelector('[data-limit-choice=\"cancel\"]').click(); true")
        session.pump(0.3)
        assert _status(row["id"]) == "Pendente"
        session.evaluate("document.getElementById('m_footer_confirm').click(); true")
        session.wait_for(DIALOG_OPEN, timeout=10)
        session.evaluate("window.__leaving = true; document.querySelector('[data-limit-choice=\"confirm\"]').click(); true")
        session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=20)
        assert _status(row["id"]) == "Deferida"
        assert _row(row["id"])["horas_deferidas"] is None  # the full 6h, not the 2h left
    finally:
        session.close()


@browser_only
def test_student_form_asks_cancel_keeps_everything_confirm_sends(workspace):
    client = workspace["client"]
    login_admin(client)
    student = _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Congresso regional", today, 15)["id"])
    _login_student(client, student["usuario_id"])
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    fill = (
        "(() => { const f = document.querySelector('form[data-limit-check]');"
        " const set = (n, v) => { const el = f.elements[n]; el.value = v;"
        "   el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); };"
        " set('tipo_atividade', 'Acadêmica Complementar');"
        " const option = f.querySelector('#atividade_versao_id_select option[value=\"%d\"]');"
        " const grupo = document.getElementById('grupo_num');"
        " grupo.value = [...grupo.options].find(o => o.value && option.getAttribute('data-grupo').startsWith(o.value)).value;"
        " grupo.dispatchEvent(new Event('change', {bubbles: true}));"
        " set('atividade_versao_id', option.value);"
        " set('nome_evento', 'Jornada de iniciação científica'); set('data_evento', '%s'); set('horas_solicitadas', '9');"
        " return [f.elements['atividade_versao_id'].value, f.elements['atividade_versao_id'].disabled]; })()"
        % (SEMESTER_V, today)
    )
    values = ("(() => { const f = document.querySelector('form[data-limit-check]');"
              " return ['atividade_versao_id','nome_evento','data_evento','horas_solicitadas'].map(n => f.elements[n].value); })()")
    try:
        for width, height in ((1440, 900), (390, 844)):
            session.call("Emulation.setDeviceMetricsOverride",
                         {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 768})
            session.goto("/aluno/nova-requisicao")
            assert session.evaluate(fill) == [str(SEMESTER_V), False]
            session.evaluate("document.querySelector('form[data-limit-check] button.primary[type=submit]').click(); true")
            session.wait_for(DIALOG_OPEN, timeout=10)
            session.pump(0.3)
            geo = session.evaluate(DIALOG_GEOMETRY)
            _assert_dialog_fits(geo, width)
            block = geo["blocks"][0]["text"]
            assert "Solicitadas 9 h" in block and "Total projetado 24 h" in block and "Excedente 4 h" in block
            assert "A deferir" not in block
            assert geo["buttons"][-1]["text"] == "Confirmar e enviar"
            session.capture_viewport(f"uib51_student_{width}")
            session.evaluate("document.querySelector('[data-limit-choice=\"cancel\"]').click(); true")
            session.pump(0.4)
            assert session.evaluate(f"!({DIALOG_OPEN}) && location.pathname") == "/aluno/nova-requisicao"
            assert session.evaluate(values) == [str(SEMESTER_V), "Jornada de iniciação científica", today, "9"]
            assert _by_name("Jornada de iniciação científica") is None
        session.evaluate("document.querySelector('form[data-limit-check] button.primary[type=submit]').click(); true")
        session.wait_for(DIALOG_OPEN, timeout=10)
        session.evaluate("window.__leaving = true; document.querySelector('[data-limit-choice=\"confirm\"]').click(); true")
        session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=20)
        assert session.evaluate("location.pathname") == "/aluno/dashboard", session.evaluate(
            "(document.querySelector('.flash, .auth-alert, [role=alert]') || {innerText: ''}).innerText"
            " + ' | json=' + !!document.getElementById('limit-confirmation-json')"
            " + ' | dlg=' + !document.getElementById('limit-confirmation-dialog').hidden")
        stored = _by_name("Jornada de iniciação científica")
        assert (stored["status"], stored["horas_solicitadas"]) == ("Pendente", 9.0)
    finally:
        session.close()


@browser_only
def test_a_server_refusal_re_renders_and_confirmar_never_sends_by_itself(workspace):
    """S3: the re-rendered form starts without attachments, so its dialog's
    Confirmar only records the confirmation; Enviar sends."""
    client = workspace["client"]
    login_admin(client)
    student = _student_in_matrix1()
    today = _current_semester_date()
    _approve_direct(_create_request(client, student["aluno_id"], SEMESTER_V, "Simpósio de extensão", today, 15)["id"])
    _login_student(client, student["usuario_id"])
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    fill = (
        "(() => { const f = document.querySelector('form[data-limit-check]');"
        " const set = (n, v) => { const el = f.elements[n]; el.value = v;"
        "   el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); };"
        " set('tipo_atividade', 'Acadêmica Complementar');"
        " const option = f.querySelector('#atividade_versao_id_select option[value=\"%d\"]');"
        " const grupo = document.getElementById('grupo_num');"
        " grupo.value = [...grupo.options].find(o => o.value && option.getAttribute('data-grupo').startsWith(o.value)).value;"
        " grupo.dispatchEvent(new Event('change', {bubbles: true}));"
        " set('atividade_versao_id', option.value);"
        " set('nome_evento', 'Encontro de grupos de pesquisa'); set('data_evento', '%s'); set('horas_solicitadas', '8');"
        " return true; })()" % (SEMESTER_V, today)
    )
    try:
        session.call("Emulation.setDeviceMetricsOverride",
                     {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        session.goto("/aluno/nova-requisicao")
        assert session.evaluate(fill) is True
        # The preflight cannot answer: the submit goes on and the server decides.
        session.evaluate(
            "const realFetch = window.fetch; window.fetch = (url, opts) => String(url).includes('/limites')"
            " ? Promise.reject(new TypeError('offline')) : realFetch(url, opts); window.__leaving = true;"
            " document.querySelector('form[data-limit-check] button.primary[type=submit]').click(); true")
        session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=20)
        session.wait_for(DIALOG_OPEN, timeout=10)
        assert _by_name("Encontro de grupos de pesquisa") is None
        geo = session.evaluate(DIALOG_GEOMETRY)
        assert [b["text"] for b in geo["buttons"]] == ["Cancelar", "Confirmar"]
        assert "Excedente 3 h" in geo["blocks"][0]["text"]
        session.evaluate("window.__stayed = true;"
                         " document.querySelector('[data-limit-choice=\"confirm\"]').click(); true")
        session.pump(1.5)
        assert session.evaluate(f"window.__stayed === true && !({DIALOG_OPEN})") is True
        assert _by_name("Encontro de grupos de pesquisa") is None
        assert session.evaluate(
            "document.querySelector('form[data-limit-check] [name=confirmacao_limite]').value.length") == 64
        session.evaluate("window.__leaving = true;"
                         " document.querySelector('form[data-limit-check] button.primary[type=submit]').click(); true")
        session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=20)
        assert session.evaluate("location.pathname") == "/aluno/dashboard"
        stored = _by_name("Encontro de grupos de pesquisa")
        assert (stored["status"], stored["horas_solicitadas"]) == ("Pendente", 8.0)
    finally:
        session.close()
