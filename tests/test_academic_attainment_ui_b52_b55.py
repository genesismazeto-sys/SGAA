"""UI-B52 effective attainment and UI-B55 Detalhes da turma metrics and filters.

Effective hours count each approved request only up to its frozen activity
rule's semester and total limits, and each axis only up to its requirement;
approved hours are never rewritten and nothing compensates between students or
axes (app.academic_attainment). Detalhes da turma reads its Pendências AAC /
AEU and Finalizados from that owner over the active students, keeps unknown
requirements apart from NA and from completion, and filters rows by AAC
cumprida / AEU cumprida / AAC e AEU cumpridas. Fictitious data only.
"""
from __future__ import annotations

import html as html_lib
import re

import pytest

import main
from app.academic_attainment import (
    AxisHours,
    effective_hours_by_axis,
    matches_attainment_filter,
    student_attainment,
    turma_attainment_summary,
)
from app.student_hour_progress import (
    APLICAVEL,
    INDEFINIDO,
    NAO_APLICAVEL,
    AxisProgress,
    HourProgress,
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

def test_each_semester_is_capped_at_the_semester_limit():
    rows = [_row(30, semestre=40, data="2026-02-01"), _row(25, semestre=40, data="2026-05-01"),
            _row(50, semestre=40, data="2026-09-01")]
    hours = effective_hours_by_axis(rows)["AAC"]
    assert hours == AxisHours(approved=105.0, effective=80.0)  # 2026/1: 55->40; 2026/2: 50->40


def test_the_semesters_together_are_capped_at_the_total_limit():
    rows = [_row(40, semestre=40, total=60, data="2025-03-01"), _row(40, semestre=40, total=60, data="2025-08-01")]
    assert effective_hours_by_axis(rows)["AAC"] == AxisHours(approved=80.0, effective=60.0)


def test_requests_without_an_event_date_form_one_capped_bucket():
    rows = [_row(30, semestre=40, data=None), _row(30, semestre=40, data="sem data"),
            _row(10, semestre=40, data="2026-03-01")]
    assert effective_hours_by_axis(rows)["AAC"] == AxisHours(approved=70.0, effective=50.0)


def test_rules_are_capped_separately_and_unlimited_rules_count_whole():
    rows = [_row(50, base=1, total=40), _row(50, base=2, total=40), _row(70, base=3)]
    assert effective_hours_by_axis(rows)["AAC"] == AxisHours(approved=170.0, effective=150.0)


def test_a_different_frozen_rule_of_the_same_activity_keeps_its_own_cap():
    rows = [_row(40, base=1, total=40), _row(40, base=1, total=60)]
    assert effective_hours_by_axis(rows)["AAC"].effective == 80.0


def test_only_approved_requests_count_and_axes_do_not_mix():
    rows = [_row(20), _row(15, status="Deferida Parcialmente"), _row(99, status="Pendente"),
            _row(99, status="Indeferida"), _row(30, eixo="AEU", total=10)]
    hours = effective_hours_by_axis(rows)
    assert hours["AAC"] == AxisHours(approved=35.0, effective=35.0)
    assert hours["AEU"] == AxisHours(approved=30.0, effective=10.0)


# ---------------------------------------------------------- owner: attainment

def _progress(aac=(APLICAVEL, 160.0), aeu=(APLICAVEL, 80.0), inconsistencies=()):
    def axis(spec):
        state, target = spec
        return AxisProgress(state=state, target=target if state == APLICAVEL else None)
    return HourProgress(aac=axis(aac), aeu=axis(aeu), total=AxisProgress(state=APLICAVEL),
                        inconsistencies=tuple(inconsistencies))


def _att(progress, aac=(0, 0), aeu=(0, 0)):
    return student_attainment(progress, {"AAC": AxisHours(*aac), "AEU": AxisHours(*aeu)})


def test_effective_hours_decide_met_and_overall_not_the_approved_hours():
    att = _att(_progress(), aac=(200, 150), aeu=(80, 80))
    assert att.aac.approved == 200 and att.aac.effective == 150 and att.aac.met is False
    assert att.aeu.met is True and att.complete is False
    # credited: min(150,160) + min(80,80) = 230 of 240 -> 95 %
    assert att.overall_pct == 95


def test_no_compensation_between_axes():
    # 100 h above the AAC requirement never make up for a short AEU.
    att = _att(_progress(), aac=(260, 260), aeu=(40, 40))
    assert att.aac.met is True and att.aeu.met is False and att.complete is False
    assert att.overall_pct == (160 + 40) * 100 // 240  # 83, not 100


def test_zero_target_or_not_offered_is_na_and_unknown_is_never_na_nor_complete():
    na = _att(_progress(aeu=(APLICAVEL, 0.0)), aac=(160, 160))
    assert na.aeu.not_applicable and not na.aeu.applies and na.complete is True and na.overall_pct == 100
    nothing_required = _att(_progress(aac=(APLICAVEL, 0.0), aeu=(NAO_APLICAVEL, None)))
    assert nothing_required.complete is True and nothing_required.overall_pct is None
    no_matrix = _att(_progress(aac=(INDEFINIDO, None), aeu=(INDEFINIDO, None)), aac=(300, 300))
    assert no_matrix.complete is None and no_matrix.overall_pct is None
    assert no_matrix.aac.unknown and not no_matrix.aac.not_applicable
    inconsistent = _att(_progress(aeu=(NAO_APLICAVEL, None), inconsistencies=("AEU",)), aac=(160, 160))
    assert inconsistent.aeu.unknown and not inconsistent.aeu.not_applicable
    assert inconsistent.complete is None


def test_class_summary_counts_active_students_and_keeps_unknown_apart():
    p = _progress()
    students = [
        _att(p, aac=(160, 160), aeu=(80, 80)),     # complete
        _att(p, aac=(200, 120), aeu=(80, 80)),     # AAC pending (capped)
        _att(p, aac=(0, 0), aeu=(0, 0)),           # both pending
        _att(_progress(aac=(INDEFINIDO, None), aeu=(INDEFINIDO, None))),  # unknown
    ]
    summary = turma_attainment_summary(students)
    assert summary.pendencias == {"AAC": 2, "AEU": 1}
    assert (summary.finalizados, summary.determinaveis, summary.indeterminados) == (1, 3, 1)
    assert summary.finalizados_pct == 33


def test_class_summary_na_and_no_determinable_student():
    aac_only = _progress(aeu=(APLICAVEL, 0.0))
    summary = turma_attainment_summary([_att(aac_only, aac=(160, 160)), _att(aac_only)])
    assert summary.pendencias == {"AAC": 1, "AEU": None} and summary.finalizados_pct == 50
    unknown = turma_attainment_summary([_att(_progress(aac=(INDEFINIDO, None), aeu=(INDEFINIDO, None)))])
    assert unknown.determinaveis == 0 and unknown.finalizados_pct is None and unknown.indeterminados == 1
    assert turma_attainment_summary([]).finalizados_pct is None


def test_filters_require_the_axis_to_apply_and_both_for_the_combined_option():
    both = _att(_progress(), aac=(160, 160), aeu=(80, 80))
    aac_na_aeu = _att(_progress(aeu=(APLICAVEL, 0.0)), aac=(160, 160))
    capped = _att(_progress(), aac=(200, 150), aeu=(80, 80))
    assert [matches_attainment_filter(both, o) for o in ("aac", "aeu", "ambos")] == [True, True, True]
    assert [matches_attainment_filter(aac_na_aeu, o) for o in ("aac", "aeu", "ambos")] == [True, False, False]
    assert [matches_attainment_filter(capped, o) for o in ("aac", "aeu", "ambos")] == [False, True, False]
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


def test_meter_fills_with_effective_hours_and_keeps_the_approved_number(env):
    """A student over a semester limit: the cell shows the approved hours, the
    meter and the "met" state follow the hours within the limit."""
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
    cells = _cells(_page(env["client"], turma_a))
    text, fill, label = _read(cells["Gustavo Lopes Martins"][0])
    # 170 h approved; 40 + 40 within the semester limit -> 80 of 160 = 50 %.
    assert text == "170" and fill == 50.0
    assert label == "170 h aprovadas, 80 h dentro dos limites, de 160 h exigidas"
    assert "inline-progress--met" not in cells["Gustavo Lopes Martins"][0]
    # Without the cap the bar would be full (mutation probe: approved fills it).
    assert fill < min(100.0, 170 * 100 / 160)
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
