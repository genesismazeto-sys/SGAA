"""Academic attainment (ACAD-PROGRESS-02) and UI-B55 Detalhes da turma metrics and filters.

Every approved hour counts toward its axis -- including hours approved beyond
an activity's semester or total limit, which are only confirmation thresholds
(UI-B51) -- and each student's axis is credited only up to its requirement;
approved hours are never rewritten nor truncated and nothing compensates
between students or axes (app.academic_attainment over the arithmetic of
app.student_hour_progress). Detalhes da turma reads its Pendências AAC / AEU
and Finalizados from that owner over the active students, keeps unknown
requirements apart from NA and from completion, and filters rows by AAC
cumprida / AEU cumprida / AAC e AEU cumpridas. Fictitious data only.
"""
from __future__ import annotations

import html as html_lib
import re

import pytest

import main
from app.academic_attainment import (
    approved_hours_by_axis,
    matches_attainment_filter,
    student_attainment,
    summed_attainment,
    turma_attainment_summary,
)
from app.student_hour_progress import (
    _UNDEFINED,
    AEU_ACTIVITY_TYPE,
    AAC_ACTIVITY_TYPE,
    _progress_for_matrix,
)
from app.versioning.snapshots import prepare_versioned_requisicao_snapshot
from tests.test_turma_hour_indicators import (  # noqa: F401  (pytest fixture)
    _add_student,
    _cells,
    _matrix_versions,
    _page,
    _read,
    env,
)


def _row(hours, *, base=1, eixo="AAC", semestre=None, total=None, data="2026-03-10", status="Deferida"):
    return {"status": status, "eixo": eixo, "atividade_base_id": base, "approved_hours": hours,
            "limite_semestre": semestre, "limite_total": total, "data_evento": data}


# --------------------------------------------------------------- owner: hours

def test_every_approved_hour_counts_even_beyond_the_activity_limits():
    rows = [_row(55, semestre=40), _row(50, semestre=40, data="2026-09-10"),  # 2026/1 and 2026/2
            _row(70, base=2, total=60), _row(30, base=3, semestre=20, data=None)]
    assert approved_hours_by_axis(rows) == {"AAC": 205.0, "AEU": 0.0}


def test_only_approved_requests_count_and_axes_do_not_mix():
    rows = [_row(20), _row(15, status="Deferida Parcialmente"), _row(99, status="Pendente"),
            _row(50, status="Indeferida"), _row(30, eixo="AEU", semestre=10)]
    assert approved_hours_by_axis(rows) == {"AAC": 35.0, "AEU": 30.0}


# ---------------------------------------------------------- owner: attainment

_MATRIX = {"horas_aac_obrigatorias": 160, "horas_extensao_obrigatorias": 80}
_BOTH = {AAC_ACTIVITY_TYPE, AEU_ACTIVITY_TYPE}


def _att(aac=0.0, aeu=0.0, *, matrix=_MATRIX, offered=_BOTH):
    """A student's attainment through the real arithmetic; ``matrix=None``: no Matrix."""
    progress = _UNDEFINED if matrix is None else _progress_for_matrix(matrix, offered, aac, aeu)
    return student_attainment(progress, {"AAC": aac, "AEU": aeu})


def test_each_axis_is_credited_up_to_its_requirement_and_shows_every_approved_hour():
    att = _att(aac=200, aeu=80)
    assert (att.aac.approved, att.aac.credited, att.aac.met) == (200, 160, True)
    assert att.aeu.met is True and att.complete is True and att.overall_pct == 100
    short = _att(aac=150, aeu=80)
    assert short.aac.met is False and short.complete is False
    assert short.overall_pct == (150 + 80) * 100 // 240  # 95


def test_no_compensation_between_axes():
    # 100 h above the AAC requirement never make up for a short AEU.
    att = _att(aac=260, aeu=40)
    assert att.aac.met is True and att.aeu.met is False and att.complete is False
    assert att.overall_pct == (160 + 40) * 100 // 240  # 83, not 100
    assert att.progress.total.completed == 300  # the hours shown stay the approved ones


def test_zero_target_or_not_offered_is_na_and_unknown_is_never_na_nor_complete():
    na = _att(aac=160, matrix={"horas_aac_obrigatorias": 160, "horas_extensao_obrigatorias": 0})
    assert na.aeu.not_applicable and not na.aeu.applies and na.complete is True and na.overall_pct == 100
    nothing_required = _att(matrix={"horas_aac_obrigatorias": 0, "horas_extensao_obrigatorias": 0},
                            offered={AAC_ACTIVITY_TYPE})
    assert nothing_required.complete is True and nothing_required.overall_pct is None
    no_matrix = _att(aac=300, matrix=None)
    assert no_matrix.complete is None and no_matrix.overall_pct is None
    assert no_matrix.aac.unknown and not no_matrix.aac.not_applicable
    inconsistent = _att(aac=160, offered={AAC_ACTIVITY_TYPE})  # AEU 80 h required, not offered
    assert inconsistent.aeu.unknown and not inconsistent.aeu.not_applicable
    assert inconsistent.complete is None and inconsistent.overall_pct is None


def test_class_summary_counts_active_students_and_keeps_unknown_apart():
    students = [
        _att(aac=160, aeu=80),     # complete
        _att(aac=120, aeu=80),     # AAC pending
        _att(),                    # both pending
        _att(matrix=None),         # unknown
    ]
    summary = turma_attainment_summary(students)
    assert summary.pendencias == {"AAC": 2, "AEU": 1}
    assert (summary.finalizados, summary.determinaveis, summary.indeterminados) == (1, 3, 1)
    assert summary.finalizados_pct == 33


def test_class_sums_credit_each_student_and_keep_unknown_out_of_the_total():
    students = [
        _att(aac=320, aeu=80),                      # 320 h AAC credit 160, never another's
        _att(aac=0, aeu=0),
        _att(aac=100, offered={AAC_ACTIVITY_TYPE}),  # AEU unknown (inconsistent Matrix)
        _att(aac=500, matrix=None),                 # no Matrix: nothing applies
    ]
    assert summed_attainment(students, ("AAC",)) == (160 + 0 + 100, 3 * 160)
    assert summed_attainment(students, ("AEU",)) == (80, 2 * 80)
    # A total counts only students whose requirement is known.
    assert summed_attainment(students, ("AAC", "AEU")) == (160 + 80, 2 * 240)


def test_class_summary_na_and_no_determinable_student():
    aac_only = {"horas_aac_obrigatorias": 160, "horas_extensao_obrigatorias": 0}
    summary = turma_attainment_summary([_att(aac=160, matrix=aac_only), _att(matrix=aac_only)])
    assert summary.pendencias == {"AAC": 1, "AEU": None} and summary.finalizados_pct == 50
    unknown = turma_attainment_summary([_att(matrix=None)])
    assert unknown.determinaveis == 0 and unknown.finalizados_pct is None and unknown.indeterminados == 1
    assert turma_attainment_summary([]).finalizados_pct is None


def test_filters_require_the_axis_to_apply_and_both_for_the_combined_option():
    both = _att(aac=160, aeu=80)
    aac_na_aeu = _att(aac=160, matrix={"horas_aac_obrigatorias": 160, "horas_extensao_obrigatorias": 0})
    short = _att(aac=150, aeu=80)
    assert [matches_attainment_filter(both, o) for o in ("aac", "aeu", "ambos")] == [True, True, True]
    assert [matches_attainment_filter(aac_na_aeu, o) for o in ("aac", "aeu", "ambos")] == [True, False, False]
    assert [matches_attainment_filter(short, o) for o in ("aac", "aeu", "ambos")] == [False, True, False]
    assert matches_attainment_filter(both, "outro") is False


# ------------------------------------------------------------------ the page

def _header(page):
    blocks = {}
    for label, body in re.findall(
        r'<span class="turma-meta-label">([^<]*)</span>(.*?)(?=<div class="turma-meta-block">|</div>\s*</div>\s*<div class="toolbar)',
        page, re.S,
    ):
        values = re.findall(r'<span class="meta-value"[^>]*>([^<]*)</span>', body)
        note = re.search(r'<span class="turma-meta-note"[^>]*>([^<]*)</span>', body)
        blocks[html_lib.unescape(label)] = (html_lib.unescape(values[0]).strip() if values else None,
                                            note.group(1).strip() if note else None)
    return blocks


def _metrics(page):
    head = _header(page)
    return tuple(head[k] for k in ("Pendências AAC", "Pendências AEU", "Finalizados"))


def test_turma_header_reads_pendencias_and_finalizados_over_active_students(env):
    turmas = env["turmas"]
    # Turma A (160 / 80): Eduarda is the only active student with both met;
    # Felipe is inactive and stays out of the header.
    assert _metrics(_page(env["client"], turmas["A"])) == (("4", None), ("3", None), ("20%", None))
    # Turma B (AAC 160, AEU 0): AEU is NA.
    assert _metrics(_page(env["client"], turmas["B"])) == (("1", None), ("NA", None), ("50%", None))
    # Turma C (no Matrix): unknown, never NA nor 0 %.
    assert _metrics(_page(env["client"], turmas["C"])) == (("—", None), ("—", None), ("—", "1 indefinido"))


def test_header_ignores_the_list_filters(env):
    page = _page(env["client"], env["turmas"]["A"], "?status=Inativo&cumprimento=ambos")
    assert _metrics(page) == (("4", None), ("3", None), ("20%", None))


def _names(page):
    return list(_cells(page))


def test_completion_filters_select_rows(env):
    turma_a, turma_b = env["turmas"]["A"], env["turmas"]["B"]
    client = env["client"]
    assert sorted(_names(_page(client, turma_a, "?cumprimento=aac"))) == ["Eduarda Martins Pires", "Felipe Andrade Costa"]
    assert sorted(_names(_page(client, turma_a, "?cumprimento=aeu"))) == ["Daniel Souza Prado", "Eduarda Martins Pires"]
    assert _names(_page(client, turma_a, "?cumprimento=ambos")) == ["Eduarda Martins Pires"]
    assert _names(_page(client, turma_a, "?cumprimento=aac&status=Ativo")) == ["Eduarda Martins Pires"]
    # AEU is NA in Turma B: nobody has "AAC e AEU cumpridas" there.
    assert _names(_page(client, turma_b, "?cumprimento=ambos")) == []
    assert _names(_page(client, turma_b, "?cumprimento=aac")) == ["Heitor Campos Vieira"]
    schema = re.search(r'<script id="filter-schema-data" type="application/json">(.*?)</script>',
                       _page(client, turma_a), re.S).group(1)
    assert '"cumprimento"' in schema and "AAC e AEU cumpridas" in html_lib.unescape(schema)


def test_hours_beyond_an_activity_limit_count_toward_the_meter_and_completion(env):
    """A student over a semester limit: every approved hour counts, the meter
    fills up to the requirement and the axis reads met."""
    turma_a, matriz_a = env["turmas"]["A"], env["turmas"]["matriz_a"]
    with main.app.app_context():
        conn = main.get_db_connection()
        version = _matrix_versions(conn, matriz_a, "AAC")[1]
        conn.execute("UPDATE atividade_versao SET limite_semestre=40, limite_total=NULL WHERE id=?", (version,))
        aluno_id = _add_student(conn, turma_a, 90, "Gustavo Lopes Martins", "Ativo")
        for data, horas in (("2026-02-10", 120.0), ("2026-08-10", 50.0)):
            snap = prepare_versioned_requisicao_snapshot(
                conn, flow_origin="aluno_create", aluno_id=aluno_id, atividade_versao_id=version
            )
            conn.execute(
                """INSERT INTO requisicoes (aluno_id, atividade_versao_id, data_solicitacao, data_evento,
                       horas_solicitadas, horas_deferidas, nome_evento, status, regra_snapshot_json)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (aluno_id, version, f"{data} 10:00:00", data, horas, horas,
                 "Curso de prevenção de incêndios em hangares", "Deferida", snap.snapshot_json),
            )
        conn.commit()
    page = _page(env["client"], turma_a)
    cells = _cells(page)
    text, fill, label = _read(cells["Gustavo Lopes Martins"][0])
    # 170 h approved of 160 required: met, the meter full (a per-activity cap
    # would leave 40 + 40 = 80 h, 50 %).
    assert text == "170" and fill == 100.0
    assert label == "170 h aprovadas de 160 h exigidas"
    assert "inline-progress--met" in cells["Gustavo Lopes Martins"][0]
    assert "dentro dos limites" not in page
    # The stored hours are untouched.
    with main.app.app_context():
        stored = main.get_db_connection().execute(
            "SELECT SUM(horas_deferidas) FROM requisicoes r JOIN alunos a ON a.id=r.aluno_id WHERE a.nome=?",
            ("Gustavo Lopes Martins",),
        ).fetchone()[0]
    assert float(stored) == 170.0


@pytest.mark.parametrize("query", ["?cumprimento=nada", "?cumprimento="])
def test_unknown_completion_values_are_ignored(env, query):
    assert len(_names(_page(env["client"], env["turmas"]["A"], query))) == 6


# ------------------------------------------------- header geometry (browser)

from tests.test_activity_documentation_admin_browser import (  # noqa: E402
    BINARY,
    Session,
    browser_only,
    workspace,  # noqa: F401,E402  (pytest fixture)
)
from tests.canonical_matrix_test_support import login_admin  # noqa: E402
from tests.canonical_request_test_support import student_identity  # noqa: E402

HEADER_GEOMETRY = r"""
(() => {
  const labels = [...document.querySelectorAll('.turma-meta-label')].map(l => {
    const b = l.getBoundingClientRect();
    return {text: l.textContent.trim(), left: b.left, right: b.left + l.scrollWidth, top: b.top, width: b.width};
  });
  const strip = document.querySelector('.turma-header-strip').getBoundingClientRect();
  return {labels, stripRight: strip.right, pageOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth};
})()
"""


@browser_only
def test_the_header_labels_never_overlap_from_phone_to_desktop(workspace):
    client = workspace["client"]
    login_admin(client)
    with main.app.app_context():
        turma_id = main.get_db_connection().execute(
            "SELECT turma_id FROM alunos WHERE id=?", (student_identity()["aluno_id"],)
        ).fetchone()[0]
    session = Session(client, BINARY, workspace["downloads"], workspace["base_url"])
    try:
        for width, height in ((1440, 900), (1024, 768), (768, 1024), (390, 844), (320, 640)):
            session.call("Emulation.setDeviceMetricsOverride",
                         {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": width < 768})
            session.goto(f"/admin/turma/{turma_id}")
            session.pump(0.3)
            geo = session.evaluate(HEADER_GEOMETRY)
            labels = geo["labels"]
            assert [l["text"] for l in labels][-3:] == ["Pendências AAC", "Pendências AEU", "Finalizados"]
            assert all(l["width"] >= 30 for l in labels), (width, labels)
            rows = {}
            for label in labels:
                rows.setdefault(round(label["top"]), []).append(label)
            for row in rows.values():
                row.sort(key=lambda l: l["left"])
                for left, right in zip(row, row[1:]):
                    assert left["right"] <= right["left"] + 0.5, (width, left, right)
            assert geo["pageOverflow"] <= 0, (width, geo)
    finally:
        session.close()


def test_admin_dashboard_credits_each_student_per_axis(env):
    """The dashboard's class percentages and distribution read the same
    attainment: a student's surplus never covers another's shortfall, nor one
    axis the other's; the hours shown stay the approved ones."""
    from app.views.admin.dashboard import _build_admin_dashboard_turma_cards

    turma_a = env["turmas"]["A"]
    with main.app.app_context():
        conn = main.get_db_connection()
        template = dict(conn.execute(
            "SELECT r.* FROM requisicoes r JOIN alunos a ON a.id=r.aluno_id"
            " WHERE a.nome='Daniel Souza Prado' AND r.atividade_versao_id IN"
            " (SELECT id FROM atividade_versao WHERE eixo='AAC') LIMIT 1").fetchone())
        aluno_id = _add_student(conn, turma_a, 91, "Gustavo Lopes Martins", "Ativo")
        columns = [c for c in template if c != "id"]
        values = dict(template, aluno_id=aluno_id, horas_solicitadas=240, horas_deferidas=240)
        conn.execute(f"INSERT INTO requisicoes ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
                     [values[c] for c in columns])
        conn.commit()
        cards, total_geral, _stats = _build_admin_dashboard_turma_cards(conn)
    card = {c["id"]: c for c in cards}[turma_a]
    # AAC credited 0+35+116+150+160+160(183)+160(240) = 781 of 7 x 160; AEU 220 of 7 x 80.
    assert (card["aac_pct"], card["aeu_pct"], card["total_pct"]) == (69, 39, 59)  # pooled: 78, 41, 66
    assert (card["aac_hours_fmt"], card["aeu_hours_fmt"]) == ("884", "235")
    # Active students by overall %: Eduarda 100; Daniel 95; Carla 65, Gustavo 66 (not 100); Ana 0, Bruno 22.
    assert [b["count"] for b in card["attainment_buckets"]] == [1, 1, 2, 0, 2]
    card_b = {c["id"]: c for c in cards}[env["turmas"]["B"]]
    assert card_b["aac_pct"] == (48 + 160) * 100 // 320  # 65; pooled 68
