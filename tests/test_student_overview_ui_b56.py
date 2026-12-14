"""UI-B56: Admin -> Alunos -> Ver is an academic overview of the student.

Name, Turma, effective Matrix, turno, status, overall / AAC / AEU attainment
(approved hours credited per axis; NA and unknown kept apart), the student's requests with
their displayed statuses, and the activity x semester breakdown the student
sees on Progresso (one owner, app.student_progress_breakdown). URL, endpoint
and RBAC (alunos:view) unchanged; Editar unchanged. Fictitious data only.
"""
from __future__ import annotations

import html as html_lib
import re

import main
from app.student_overview import read_student_overview
from tests.test_academic_attainment_ui_b52_b55 import HEADER_GEOMETRY
from tests.test_activity_documentation_admin_browser import (
    BINARY,
    Session,
    browser_only,
    workspace,  # noqa: F401  (pytest fixture)
)
from tests.test_turma_hour_indicators import env  # noqa: F401  (pytest fixture)
from tests.test_ver_routes_require_view_ui_c04 import _create_actor, _login


def _usuario_id(name):
    with main.app.app_context():
        return main.get_db_connection().execute(
            "SELECT usuario_id FROM alunos WHERE nome=?", (name,)
        ).fetchone()[0]


def _page(client, name):
    response = client.get(f"/admin/visualizar_aluno/{_usuario_id(name)}")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _strip(page):
    blocks = {}
    for label, body in re.findall(
        r'<span class="turma-meta-label">([^<]*)</span>\s*<div class="turma-meta-card">(.*?)</div>', page, re.S
    ):
        blocks[html_lib.unescape(label)] = html_lib.unescape(re.sub(r"<[^>]+>", "", body)).strip()
    return blocks


def _request_rows(page):
    return re.findall(r'<tr data-req-id="(\d+)"', page)


def test_the_overview_shows_identity_class_matrix_and_attainment(env):
    page = _page(env["client"], "Eduarda Martins Pires")
    strip = _strip(page)
    assert strip["Aluno"] == "Eduarda Martins Pires"
    assert strip["Turma"] == "PPA-T11" or strip["Turma"].startswith("PPA-T")
    assert strip["Matriz"] and strip["Matriz"] != "Sem matriz"
    assert strip["Status"] == "Ativo"
    # 160 / 160 AAC and 95 / 80 AEU -> every requirement met, 100 %.
    assert strip["Geral"] == "100%" and strip["AAC"] == "160" and strip["AEU"] == "95"
    assert 'class="main-title detail-header__title">Ver Aluno</h1>' in page


def test_na_and_unknown_read_apart(env):
    turma_b = _strip(_page(env["client"], "Heitor Campos Vieira"))  # AAC-only Matrix
    assert turma_b["AEU"] == "NA" and turma_b["Geral"] == "100%"
    no_matrix = _strip(_page(env["client"], "Isabela Ramos Duarte"))  # Turma without Matrix
    assert no_matrix["Matriz"] == "Sem matriz" and no_matrix["Geral"] == "—"
    assert no_matrix["AAC"] == "60" and no_matrix["AEU"] == "12"


def test_requests_table_in_the_breakdown_style_opening_the_requisicoes_window(env):
    page = _page(env["client"], "Bruno Henrique Lima")
    rows = _request_rows(page)
    assert len(rows) == 2
    # The Progresso por atividade table: same shell, header and rows.
    assert '<table class="table-progresso aluno-req-table">' in page
    # A row, and its status pill, open the request in the Requisições window.
    for req_id in rows:
        target = f"/admin/requisicoes?req_id={req_id}&amp;open_view=1"
        assert f'<tr data-req-id="{req_id}" data-href="{target}" tabindex="0" title="Ver requisição">' in page
        assert re.search(rf'<a href="{re.escape(target)}" class="badge status-badge status-pill '
                         r'status-positive">Deferida</a>', page), req_id
    assert "/admin/requisicao/" not in page


def test_the_breakdown_is_the_student_progress_breakdown(env):
    from app.student_progress_breakdown import build_student_progress_breakdown
    name = "Carla Fernandes Rocha"
    with main.app.app_context():
        conn = main.get_db_connection()
        overview = read_student_overview(conn, _usuario_id(name))
        expected = build_student_progress_breakdown(conn, overview.aluno_id)
    assert overview.breakdown == expected
    assert [s["titulo"] for s in overview.breakdown_sections] == ["Acadêmicas Complementares", "Extensão Universitária"]
    page = _page(env["client"], name)
    assert page.count('<table class="table-progresso">') == 2
    assert 'class="cfg-section-label">Progresso por atividade</span>' in page


def test_rbac_and_editar_unchanged(env):
    client = env["client"]
    usuario_id = _usuario_id("Bruno Henrique Lima")
    no_requests = _create_actor("consultivo", deny_resources=("requisicoes",))
    _login(client, no_requests)
    page = client.get(f"/admin/visualizar_aluno/{usuario_id}").get_data(as_text=True)
    assert len(_request_rows(page)) == 2 and "?req_id=" not in page and ' data-href="' not in page
    denied = _create_actor("consultivo", deny_resources=("alunos",))
    _login(client, denied)
    response = client.get(f"/admin/visualizar_aluno/{usuario_id}")
    assert response.status_code == 302 and response.headers["Location"].endswith("/admin/dashboard")
    editor = _create_actor("administrativo")
    _login(client, editor)
    edit = client.get(f"/admin/editar_aluno/{usuario_id}").get_data(as_text=True)
    assert 'type="submit"' in edit and 'name="nome"' in edit


def test_unknown_student_redirects(env):
    response = env["client"].get("/admin/visualizar_aluno/999999")
    assert response.status_code == 302 and response.headers["Location"].endswith("/admin/alunos")


@browser_only
def test_the_overview_holds_from_phone_to_desktop(workspace):
    client = workspace["client"]
    from tests.canonical_matrix_test_support import login_admin
    from tests.canonical_request_test_support import create_admin_request, student_identity
    login_admin(client)
    create_admin_request(client, name="Seminário de segurança operacional em aeródromos regionais")
    usuario_id = student_identity()["usuario_id"]
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    try:
        for width, height in ((1440, 900), (1024, 768), (390, 844)):
            session.call("Emulation.setDeviceMetricsOverride",
                         {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 768})
            session.goto(f"/admin/visualizar_aluno/{usuario_id}")
            session.pump(0.3)
            geo = session.evaluate(HEADER_GEOMETRY)
            labels = geo["labels"]
            assert [l["text"] for l in labels] == ["Aluno", "Matrícula", "Turma", "Matriz", "Turno", "Status",
                                                   "Geral", "AAC", "AEU"]
            assert all(l["width"] >= 30 for l in labels), (width, labels)
            rows = {}
            for label in labels:
                rows.setdefault(round(label["top"]), []).append(label)
            for row in rows.values():
                row.sort(key=lambda l: l["left"])
                for left, right in zip(row, row[1:]):
                    assert left["right"] <= right["left"] + 0.5, (width, left, right)
            assert geo["pageOverflow"] <= 0, (width, geo)
        assert session.evaluate("window.__errors || []") == []
    finally:
        session.close()


@browser_only
def test_a_request_row_opens_that_request_in_the_requisicoes_window(workspace):
    client = workspace["client"]
    from tests.canonical_matrix_test_support import login_admin
    from tests.canonical_request_test_support import create_admin_request, student_identity
    login_admin(client)
    create_admin_request(client, name="Seminário de segurança operacional em aeródromos regionais")
    usuario_id = student_identity()["usuario_id"]
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    try:
        session.goto(f"/admin/visualizar_aluno/{usuario_id}")
        req_id = session.evaluate("document.querySelector('.aluno-req-table tbody tr').getAttribute('data-req-id')")
        session.evaluate("window.__leaving = true; "
                         "document.querySelector('.aluno-req-table tbody tr td:nth-child(4)').click(); true")
        session.wait_for("!window.__leaving && document.readyState === 'complete'", timeout=20)
        session.wait_for("document.getElementById('req-modal')?.getAttribute('data-mode') === 'view'"
                         " && getComputedStyle(document.getElementById('req-modal')).display !== 'none'", timeout=15)
        assert session.evaluate("location.pathname + location.search") == "/admin/requisicoes"
        assert session.evaluate("document.getElementById('req-modal').dataset.reqId") == req_id
        assert session.evaluate("document.querySelector('#req-modal input[name=nome_evento]').value") == (
            "Seminário de segurança operacional em aeródromos regionais")
        assert session.evaluate("window.__errors || []") == []
    finally:
        session.close()
