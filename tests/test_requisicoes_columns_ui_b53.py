"""UI-B53: Admin -> Requisições shows "Nome da atividade" right after Atividade.

The column shows the request's own name (``requisicoes.nome_evento``) on one
line, cut with an ellipsis, the whole text kept as the cell's title. Aluno and
Atividade are narrower, Tipo compact; every other column, its order and the row
data the page's script reads are unchanged. Fictitious data only.
"""
from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

from tests.canonical_matrix_test_support import login_admin
from tests.canonical_request_test_support import create_admin_request
from tests.test_activity_documentation_admin_browser import (
    BINARY,
    Session,
    browser_only,
    workspace,  # noqa: F401  (pytest fixture)
)
from tests.versioned_test_support import isolated_versioned_app_env

ROOT = Path(__file__).resolve().parents[1]
LIST_CSS = (ROOT / "static/css/components/list-cards.css").read_text(encoding="utf-8")
LONG_NAME = ("Seminário internacional de sustentabilidade na aviação regional "
             "e combustíveis renováveis — edição 2026")
HEADERS = ["#", "Solicitação", "Processamento", "Aluno", "Turma", "Tipo", "Grupo",
           "Atividade", "Nome da atividade", "", "Status"]


def _header(html):
    head = re.search(r'<div class="impresso-card header[^"]*"[^>]*>(.*?)</div>\s*(?=<div class="impresso-card )',
                     html, re.S).group(1)
    return [html_lib.unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r'<div class="cell[^"]*">(.*?)</div>', head, re.S)]


def _tracks():
    block = LIST_CSS.split(".imp-req { --imp-cols:")[1].split("};")[0]
    return [line.strip() for line in block.splitlines() if "minmax" in line or "imp-status-col" in line]


def test_the_header_names_the_new_column_right_after_atividade(tmp_path):
    with isolated_versioned_app_env(tmp_path, "uib53.db") as env:
        login_admin(env["client"])
        create_admin_request(env["client"], name=LONG_NAME)
        html = env["client"].get("/admin/requisicoes").get_data(as_text=True)
    assert _header(html) == HEADERS


def test_the_cell_shows_the_request_name_with_its_full_text_as_title(tmp_path):
    with isolated_versioned_app_env(tmp_path, "uib53-cell.db") as env:
        login_admin(env["client"])
        _response, row = create_admin_request(env["client"], name=LONG_NAME)
        html = env["client"].get("/admin/requisicoes").get_data(as_text=True)
    span = re.search(r'<div class="cell left req-nome-evento-cell">\s*<span class="req-atividade-name '
                     r'req-nome-evento" title="([^"]*)">([^<]*)</span>', html)
    assert span, "the Nome da atividade cell"
    assert html_lib.unescape(span.group(1)) == LONG_NAME == html_lib.unescape(span.group(2))
    # The row keeps the data the page's script reads (the modal is filled from it).
    assert f'data-req-id="{row["id"]}"' in html and "data-nome-evento=" in html


def test_the_grid_narrows_aluno_and_atividade_and_compacts_tipo():
    tracks = _tracks()
    assert len(tracks) == 11
    by_name = {re.search(r"/\*\s*([^(*]+?)\s*(?:\(|\*/)", t).group(1): t for t in tracks}
    # Minimums lowered so the list fits 1440 px (ACAD-PROGRESS-03); maximums as UI-B53.
    assert by_name["Aluno"].startswith("minmax(128px, 240px)")
    assert by_name["Tipo"].startswith("minmax(40px, 48px)")
    assert by_name["Atividade"].startswith("minmax(124px, 340px)")
    assert by_name["Nome da atividade"].startswith("minmax(124px, 340px)")
    order = [re.search(r"/\*\s*([^(*]+?)\s*(?:\(|\*/)", t).group(1) for t in tracks]
    assert order.index("Nome da atividade") == order.index("Atividade") + 1


GEOMETRY = r"""
(() => {
  const row = document.querySelector('#requisicoes-list .impresso-card:not(.header)');
  const cells = Array.from(row.querySelectorAll(':scope > .cell'));
  const head = Array.from(document.querySelectorAll('#requisicoes-list .impresso-card.header > .cell'));
  const span = row.querySelector('.req-nome-evento');
  const cs = getComputedStyle(span);
  return {
    widths: cells.map(c => Math.round(c.getBoundingClientRect().width)),
    headLefts: head.map(c => Math.round(c.getBoundingClientRect().left)),
    cellLefts: cells.map(c => Math.round(c.getBoundingClientRect().left)),
    spanHeight: span.getBoundingClientRect().height, lineHeight: parseFloat(cs.lineHeight) || 16,
    clipped: span.scrollWidth > span.clientWidth, overflow: cs.textOverflow, wrap: cs.whiteSpace,
    // The DS tooltip (static/js/ui-tooltips.js) takes a native title over as
    // data-ui-tooltip; the cell's own text stays whole for assistive tech.
    title: span.title || span.dataset.uiTooltip || '', text: span.textContent,
    sideways: (s => s.scrollWidth - s.clientWidth)(row.closest('.impressoes-cards-scroll')),
    pageSideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  };
})()
"""


@browser_only
def test_the_name_is_one_line_with_an_ellipsis_in_a_real_browser(workspace):
    client = workspace["client"]
    login_admin(client)
    create_admin_request(client, name=LONG_NAME)
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    try:
        for width, height in ((1440, 900), (390, 844)):
            session.call("Emulation.setDeviceMetricsOverride",
                         {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 768})
            session.goto("/admin/requisicoes")
            session.pump(0.3)
            geo = session.evaluate(GEOMETRY)
            assert geo["wrap"] == "nowrap" and geo["overflow"] == "ellipsis", geo
            assert geo["clipped"] and geo["title"] == LONG_NAME == geo["text"], geo
            assert geo["spanHeight"] <= 20, geo
            assert geo["headLefts"] == geo["cellLefts"], geo  # header and row share the grid
            assert 124 <= geo["widths"][8] <= 340, geo
            assert 128 <= geo["widths"][3] <= 240 and 40 <= geo["widths"][5] <= 48, geo
            assert geo["pageSideways"] <= 0, geo
            if width == 1440:  # ACAD-PROGRESS-03: every column in view, nothing to scroll
                assert geo["sideways"] <= 0, geo
    finally:
        session.close()
