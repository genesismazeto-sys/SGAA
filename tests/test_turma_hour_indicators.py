"""Admin -> Turmas -> Detalhes da turma: Total AAC / Total AE progress indicators.

Each cell keeps the student's approved-hours total (the number is never
capped) and, when the student's effective Matrix requires a positive number of
hours for the axis, draws a compact meter behind it, filled approved/required
and capped at 100%. A requirement of 0 reads "NA" with no meter. When the
requirement is unknown -- no effective Matrix, or a positive target on an axis
the Matrix offers no activity of -- the number stands alone: never NA, never
progress. The requirement comes from app.student_hour_progress (Matrix through
app.student_matrix); the totals from the approved request history. Sorting and
the Status filter keep working on the same numbers. Fictitious data only.
"""
from __future__ import annotations

import html as html_lib
import re

import pytest

import main
from app.student_hour_progress import (
    AXIS_AAC,
    AXIS_AEU,
    INDICATOR_NA,
    INDICATOR_PLAIN,
    INDICATOR_PROGRESS,
    axis_indicator,
    read_student_hour_progress,
    read_students_hour_progress,
)
from tests.canonical_matrix_test_support import login_admin
from tests.canonical_request_test_support import create_admin_request, student_identity
from tests.versioned_test_support import isolated_versioned_app_env

#: Turma A (Matriz PPA: 160 h AAC, 80 h AE), one student per acceptance value.
TURMA_A = [
    ("Ana Beatriz Moura", "Ativo", 0, 0),
    ("Bruno Henrique Lima", "Ativo", 35, 20),
    ("Carla Fernandes Rocha", "Ativo", 116, 40),
    ("Daniel Souza Prado", "Ativo", 150, 80),
    ("Eduarda Martins Pires", "Ativo", 160, 95),
    ("Felipe Andrade Costa", "Inativo", 183, 0),
]
#: Turma B (Matriz PPA AAC: 160 h AAC, 0 h AE, no AE activity).
TURMA_B = [
    ("Gabriela Nunes Teixeira", "Ativo", 48, 0),
    ("Heitor Campos Vieira", "Ativo", 172.5, 0),
]
#: Turma C: no Matrix assigned.
TURMA_C = [
    ("Isabela Ramos Duarte", "Ativo", 60, 12),
]


def _matrix_versions(conn, matriz_id, eixo):
    return [row[0] for row in conn.execute(
        """SELECT v.id FROM matriz_atividade_versao_item i
             JOIN atividade_versao v ON v.id=i.atividade_versao_id
            WHERE i.matriz_id=? AND v.eixo=? ORDER BY v.id""", (matriz_id, eixo),
    ).fetchall()]


def _clone_matrix(conn, source_id, name, aac, aeu, eixos):
    columns = [row[1] for row in conn.execute("PRAGMA table_info(matrizes_atividades)") if row[1] != "id"]
    select = ", ".join("?" if c in ("nome", "horas_aac_obrigatorias", "horas_extensao_obrigatorias") else c
                       for c in columns)
    values = [{"nome": name, "horas_aac_obrigatorias": aac, "horas_extensao_obrigatorias": aeu}[c]
              for c in columns if c in ("nome", "horas_aac_obrigatorias", "horas_extensao_obrigatorias")]
    matriz_id = conn.execute(
        f"INSERT INTO matrizes_atividades ({', '.join(columns)}) SELECT {select}"
        " FROM matrizes_atividades WHERE id=? RETURNING id", (*values, source_id),
    ).fetchone()[0]
    item_columns = [row[1] for row in conn.execute("PRAGMA table_info(matriz_atividade_versao_item)")
                    if row[1] not in ("id", "matriz_id")]
    conn.execute(
        f"""INSERT INTO matriz_atividade_versao_item (matriz_id, {', '.join(item_columns)})
            SELECT ?, {', '.join('i.' + c for c in item_columns)}
              FROM matriz_atividade_versao_item i JOIN atividade_versao v ON v.id=i.atividade_versao_id
             WHERE i.matriz_id=? AND v.eixo IN ({', '.join('?' for _ in eixos)})""",
        (matriz_id, source_id, *eixos),
    )
    return matriz_id


def _clone_turma(conn, source_id, numero, matriz_id):
    columns = [row[1] for row in conn.execute("PRAGMA table_info(turmas)") if row[1] != "id"]
    override = {"nome": f"PPA-T{numero}", "codigo": f"PPA-T{numero}", "numero": numero, "matriz_id": matriz_id}
    select = ", ".join("?" if c in override else c for c in columns)
    return conn.execute(
        f"INSERT INTO turmas ({', '.join(columns)}) SELECT {select} FROM turmas WHERE id=? RETURNING id",
        (*[override[c] for c in columns if c in override], source_id),
    ).fetchone()[0]


def _add_student(conn, turma_id, index, name, status):
    email = f"aluno.indicador.{index}@example.test"
    usuario_id = conn.execute(
        "INSERT INTO usuarios (nome, email, senha, tipo) VALUES (?, ?, 'x', 'aluno') RETURNING id",
        (name, email),
    ).fetchone()[0]
    return conn.execute(
        "INSERT INTO alunos (usuario_id, nome, matricula, email, turma_id, status)"
        " VALUES (?, ?, ?, ?, ?, ?) RETURNING id",
        (usuario_id, name, f"PPA.IND.{index:04d}", email, turma_id, status),
    ).fetchone()[0]


def _approve(conn, template_row, aluno_id, hours):
    if not hours:
        return
    columns = [c for c in template_row if c not in ("id",)]
    values = dict(template_row, aluno_id=aluno_id, status="Deferida",
                  horas_solicitadas=hours, horas_deferidas=hours)
    conn.execute(
        f"INSERT INTO requisicoes ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
        [values[c] for c in columns],
    )


def seed_indicator_turmas(client):
    """Three Turmas of fictitious students; returns {"A": id, "B": id, "C": id}."""
    identity = student_identity()
    with main.app.app_context():
        conn = main.get_db_connection()
        turma_a, matriz_a = conn.execute(
            "SELECT t.id, t.matriz_id FROM alunos a JOIN turmas t ON t.id=a.turma_id WHERE a.id=?",
            (identity["aluno_id"],),
        ).fetchone()
        aac_version = _matrix_versions(conn, matriz_a, "AAC")[0]
        aeu_version = _matrix_versions(conn, matriz_a, "AEU")[0]
    templates = {}
    for eixo, version in (("AAC", aac_version), ("AEU", aeu_version)):
        _response, row = create_admin_request(client, name=f"Modelo {eixo}", version_id=version)
        assert row is not None, eixo
        templates[eixo] = row
    with main.app.app_context():
        conn = main.get_db_connection()
        conn.execute("DELETE FROM requisicoes WHERE nome_evento LIKE 'Modelo %'")
        conn.execute(
            "UPDATE matrizes_atividades SET horas_aac_obrigatorias=160, horas_extensao_obrigatorias=80 WHERE id=?",
            (matriz_a,),
        )
        # The base student leaves the list so each row is one acceptance value.
        conn.execute("UPDATE alunos SET turma_id=NULL WHERE id=?", (identity["aluno_id"],))
        matriz_b = _clone_matrix(conn, matriz_a, "Matriz PPA AAC", 160, 0, ("AAC",))
        turma_b = _clone_turma(conn, turma_a, 12, matriz_b)
        turma_c = _clone_turma(conn, turma_a, 13, None)
        index = 0
        for turma_id, students in ((turma_a, TURMA_A), (turma_b, TURMA_B), (turma_c, TURMA_C)):
            for name, status, aac, aeu in students:
                index += 1
                aluno_id = _add_student(conn, turma_id, index, name, status)
                _approve(conn, templates["AAC"], aluno_id, aac)
                _approve(conn, templates["AEU"], aluno_id, aeu)
        conn.commit()
    return {"A": turma_a, "B": turma_b, "C": turma_c, "matriz_a": matriz_a, "matriz_b": matriz_b}


@pytest.fixture
def env(tmp_path):
    with isolated_versioned_app_env(tmp_path, "turma-hour-indicators.db") as environment:
        login_admin(environment["client"])
        environment["turmas"] = seed_indicator_turmas(environment["client"])
        yield environment


def _cells(page):
    """{student name: (Total AAC cell HTML, Total AE cell HTML)} in row order."""
    rows = {}
    for row in re.findall(r'<div class="impresso-card " role="listitem".*?</div>\s*</div>', page, re.S):
        cells = re.findall(r'<div class="cell [^"]*">(.*?)</div>', row, re.S)
        name = html_lib.unescape(re.sub(r"<[^>]+>", "", cells[1]).strip())
        rows[name] = (cells[4].strip(), cells[5].strip())
    return rows


def _read(cell):
    """A cell as (visible text, meter fill or None, aria-valuetext or None)."""
    text = html_lib.unescape(re.sub(r"<[^>]+>", "", cell)).strip()
    fill = re.search(r'--inline-progress:([0-9.]+)%', cell)
    label = re.search(r'aria-valuetext="([^"]*)"', cell)
    return text, (float(fill.group(1)) if fill else None), (html_lib.unescape(label.group(1)) if label else None)


def _page(client, turma_id, query=""):
    response = client.get(f"/admin/turma/{turma_id}{query}")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_positive_requirement_fills_proportionally_and_caps_the_bar_not_the_hours(env):
    cells = _cells(_page(env["client"], env["turmas"]["A"]))
    aac = {name: _read(pair[0]) for name, pair in cells.items()}
    assert aac["Ana Beatriz Moura"] == ("0", 0.0, "0 h aprovadas de 160 h exigidas")
    assert aac["Bruno Henrique Lima"] == ("35", 21.88, "35 h aprovadas de 160 h exigidas")
    assert aac["Carla Fernandes Rocha"] == ("116", 72.5, "116 h aprovadas de 160 h exigidas")
    assert aac["Daniel Souza Prado"] == ("150", 93.75, "150 h aprovadas de 160 h exigidas")
    assert aac["Eduarda Martins Pires"] == ("160", 100.0, "160 h aprovadas de 160 h exigidas")
    # Above the requirement: full bar, the real total is still shown.
    assert aac["Felipe Andrade Costa"] == ("183", 100.0, "183 h aprovadas de 160 h exigidas")

    ae = {name: _read(pair[1]) for name, pair in cells.items()}
    # A positive AE requirement with nothing approved is 0 on an empty track.
    assert ae["Ana Beatriz Moura"] == ("0", 0.0, "0 h aprovadas de 80 h exigidas")
    assert ae["Carla Fernandes Rocha"] == ("40", 50.0, "40 h aprovadas de 80 h exigidas")
    assert ae["Eduarda Martins Pires"] == ("95", 100.0, "95 h aprovadas de 80 h exigidas")


def test_meter_markup_is_accessible_and_keeps_the_row_text(env):
    page = _page(env["client"], env["turmas"]["A"])
    cell = _cells(page)["Carla Fernandes Rocha"][0]
    assert 'role="meter"' in cell
    assert 'aria-valuemin="0"' in cell and 'aria-valuemax="160.0"' in cell
    assert 'aria-valuenow="116.0"' in cell
    over = _cells(page)["Felipe Andrade Costa"][0]
    assert 'aria-valuenow="160.0"' in over  # never above aria-valuemax
    # No hidden text: the row text the list search reads is still the number.
    assert "sr-only" not in cell
    assert "css/components/inline-progress.css" in page


def test_zero_requirement_reads_na_without_a_meter(env):
    cells = _cells(_page(env["client"], env["turmas"]["B"]))
    assert _read(cells["Gabriela Nunes Teixeira"][0]) == ("48", 30.0, "48 h aprovadas de 160 h exigidas")
    assert _read(cells["Heitor Campos Vieira"][0])[:2] == ("172,5", 100.0)
    for name in ("Gabriela Nunes Teixeira", "Heitor Campos Vieira"):
        ae = cells[name][1]
        assert _read(ae) == ("NA", None, None)
        assert "inline-progress" not in ae and 'role="meter"' not in ae


def test_missing_matrix_shows_the_hours_without_progress_or_na(env):
    cells = _cells(_page(env["client"], env["turmas"]["C"]))
    for cell, hours in zip(cells["Isabela Ramos Duarte"], ("60", "12")):
        assert _read(cell) == (hours, None, None)
        assert "inline-progress" not in cell and "NA" not in cell
        assert "matriz não definida" in cell


def test_target_on_an_axis_without_activities_is_not_progress_nor_na(env):
    with main.app.app_context():
        conn = main.get_db_connection()
        conn.execute("UPDATE matrizes_atividades SET horas_extensao_obrigatorias=40 WHERE id=?",
                     (env["turmas"]["matriz_b"],))
        conn.commit()
    cells = _cells(_page(env["client"], env["turmas"]["B"]))
    ae = cells["Gabriela Nunes Teixeira"][1]
    assert _read(ae) == ("0", None, None)
    assert "não oferece atividades" in ae


def test_sorting_and_status_filter_still_use_the_approved_hours(env):
    def order(query):
        return list(_cells(_page(env["client"], env["turmas"]["A"], query)))

    assert order("?s=total_aac&dir=desc") == [
        "Felipe Andrade Costa", "Eduarda Martins Pires", "Daniel Souza Prado",
        "Carla Fernandes Rocha", "Bruno Henrique Lima", "Ana Beatriz Moura",
    ]
    assert order("?s=total_ae&dir=asc")[-1] == "Eduarda Martins Pires"
    active = order("?status=ativo&s=total_aac&dir=desc")
    assert "Felipe Andrade Costa" not in active and active[0] == "Eduarda Martins Pires"


def test_batch_reader_matches_the_single_student_authority(env):
    with main.app.app_context():
        conn = main.get_db_connection()
        ids = [row[0] for row in conn.execute("SELECT id FROM alunos WHERE turma_id IS NOT NULL")]
        completed = {aluno_id: (aluno_id * 7.0, aluno_id * 3.0) for aluno_id in ids}
        batch = read_students_hour_progress(conn, completed)
        for aluno_id in ids:
            single = read_student_hour_progress(
                conn, aluno_id, completed_aac=completed[aluno_id][0], completed_aeu=completed[aluno_id][1]
            )
            assert batch[aluno_id] == single


def test_indicator_rule_per_state(env):
    with main.app.app_context():
        conn = main.get_db_connection()
        by_name = dict(conn.execute("SELECT nome, id FROM alunos").fetchall())

        def indicator(name, axis, approved):
            progress = read_student_hour_progress(conn, by_name[name], completed_aac=approved, completed_aeu=approved)
            return axis_indicator(progress, axis, approved)

        full = indicator("Felipe Andrade Costa", AXIS_AAC, 183)
        assert (full.kind, full.approved, full.required, full.fill_pct) == (INDICATOR_PROGRESS, 183.0, 160.0, 100.0)
        assert indicator("Gabriela Nunes Teixeira", AXIS_AEU, 0).kind == INDICATOR_NA
        missing = indicator("Isabela Ramos Duarte", AXIS_AAC, 60)
        assert (missing.kind, missing.reason) == (INDICATOR_PLAIN, "sem_matriz")
        # An offered axis whose stated requirement is 0 is NA as well, not "complete".
        conn.execute("UPDATE matrizes_atividades SET horas_aac_obrigatorias=0 WHERE id=?",
                     (env["turmas"]["matriz_a"],))
        assert indicator("Carla Fernandes Rocha", AXIS_AAC, 116).kind == INDICATOR_NA
        conn.rollback()
