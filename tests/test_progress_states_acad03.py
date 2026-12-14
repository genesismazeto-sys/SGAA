"""ACAD-PROGRESS-03 items 2 and 3.

- The students' effective Matrices are resolved in batches (the single-student
  rule, unchanged): the queries grow with the Matrices, not the roster.
- NA, unknown (no Matrix) and inconsistent (a requirement on an axis the
  Matrix offers no activity of) stay apart on the admin dashboard as they do
  on Detalhes da turma, Ver Aluno and the student dashboard.

Fictitious data only.
"""
from __future__ import annotations

import main
from app.student_hour_progress import (
    APLICAVEL,
    INCONSISTENTE,
    INDEFINIDO,
    NAO_APLICAVEL,
    read_matrix_hour_progress,
    read_students_hour_progress,
)
from app.student_matrix import get_effective_matrices_for_students, get_effective_matrix_for_student
from tests.test_turma_hour_indicators import env  # noqa: F401  (pytest fixture)

UNKNOWN_TITLE = "Sem progresso: matriz não definida ou inconsistente"


class _CountingConnection:
    def __init__(self, conn):
        self._conn = conn
        self.statements = 0

    def execute(self, *args, **kwargs):
        self.statements += 1
        return self._conn.execute(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def _student_ids(conn):
    return [row[0] for row in conn.execute("SELECT id FROM alunos ORDER BY id").fetchall()]


def test_batched_resolution_is_the_single_student_rule(env):
    with main.app.app_context():
        conn = main.get_db_connection()
        ids = _student_ids(conn)
        # A student without a Turma keeps their own assigned Matrix; a Turma-bound
        # one never does (the Turma's Matrix governs) -- and a Turma whose Matrix
        # belongs to another Curso governs with none.
        loose = ids[0]
        conn.execute("UPDATE alunos SET turma_id=NULL, matriz_id=? WHERE id=?", (env["turmas"]["matriz_b"], loose))
        bound = conn.execute("SELECT id FROM alunos WHERE turma_id=? ORDER BY id LIMIT 1",
                             (env["turmas"]["A"],)).fetchone()[0]
        conn.execute("UPDATE alunos SET matriz_id=? WHERE id=?", (env["turmas"]["matriz_b"], bound))
        other_curso = conn.execute("INSERT INTO cursos(nome,codigo,duracao_periodos)"
                                   " VALUES('Curso de outra área','OUT',8) RETURNING id").fetchone()[0]
        foreign = conn.execute("INSERT INTO matrizes_atividades(curso_id,nome)"
                               " VALUES(?,'Matriz de outro curso') RETURNING id", (other_curso,)).fetchone()[0]
        conn.execute("UPDATE turmas SET matriz_id=? WHERE id=?", (foreign, env["turmas"]["C"]))
        conn.commit()
        batched = get_effective_matrices_for_students(conn, ids + [ids[1], 999999])
        assert set(batched) == set(ids) | {999999}
        assert batched[999999] is None
        for aluno_id in ids:
            single = get_effective_matrix_for_student(conn, aluno_id)
            got = batched[aluno_id]
            assert (got["id"] if got else None) == (single["id"] if single else None), aluno_id
        assert batched[loose]["id"] == env["turmas"]["matriz_b"]
        assert batched[bound]["id"] == env["turmas"]["matriz_a"]
        # Turma C's Matrix is of another Curso: its students resolve to none.
        turma_c_students = [row[0] for row in conn.execute(
            "SELECT id FROM alunos WHERE turma_id=?", (env["turmas"]["C"],)).fetchall()]
        assert turma_c_students and all(batched[s] is None for s in turma_c_students)


def test_the_progress_queries_do_not_grow_with_the_roster(env):
    with main.app.app_context():
        conn = main.get_db_connection()
        ids = _student_ids(conn)
        turma_a = [row[0] for row in conn.execute(
            "SELECT id FROM alunos WHERE turma_id=?", (env["turmas"]["A"],)).fetchall()]
        one = _CountingConnection(conn)
        read_students_hour_progress(one, {turma_a[0]: (0, 0)})
        many = _CountingConnection(conn)
        read_students_hour_progress(many, {aluno_id: (10, 5) for aluno_id in turma_a})
        everyone = _CountingConnection(conn)
        result = read_students_hour_progress(everyone, {aluno_id: (10, 5) for aluno_id in ids})
    assert len(turma_a) > 3
    assert many.statements == one.statements  # same Matrix: one batch, one catalogue read
    # Every student: one batch plus one catalogue read per distinct Matrix (A and B).
    assert everyone.statements == one.statements + 1
    assert set(result) == set(ids)


def test_a_matrix_reads_na_unknown_and_inconsistent_apart(env):
    with main.app.app_context():
        conn = main.get_db_connection()
        matriz_a = conn.execute("SELECT * FROM matrizes_atividades WHERE id=?", (env["turmas"]["matriz_a"],)).fetchone()
        matriz_b = conn.execute("SELECT * FROM matrizes_atividades WHERE id=?", (env["turmas"]["matriz_b"],)).fetchone()
        both = read_matrix_hour_progress(conn, matriz_a)
        aac_only = read_matrix_hour_progress(conn, matriz_b)
        none = read_matrix_hour_progress(conn, None)
        conn.execute("UPDATE matrizes_atividades SET horas_extensao_obrigatorias=80 WHERE id=?", (env["turmas"]["matriz_b"],))
        conn.commit()
        matriz_b = conn.execute("SELECT * FROM matrizes_atividades WHERE id=?", (env["turmas"]["matriz_b"],)).fetchone()
        inconsistent = read_matrix_hour_progress(conn, matriz_b)
    assert (both.aac.state, both.aeu.state, both.total.state) == (APLICAVEL, APLICAVEL, APLICAVEL)
    assert (aac_only.aac.state, aac_only.aeu.state, aac_only.total.state) == (APLICAVEL, NAO_APLICAVEL, APLICAVEL)
    assert (none.aac.state, none.aeu.state, none.total.state) == (INDEFINIDO, INDEFINIDO, INDEFINIDO)
    assert (inconsistent.aac.state, inconsistent.aeu.state, inconsistent.total.state) == (
        APLICAVEL, INCONSISTENTE, INCONSISTENTE)


def _dashboard_card(page, label):
    marker = f'<span class="dashboard-turma-title-value">{label}</span>'
    return page.split(marker, 1)[1].split('<section class="dashboard-turma-row">', 1)[0]


def test_the_admin_dashboard_shows_unknown_apart_from_na(env):
    from app.views.admin.dashboard import _build_admin_dashboard_turma_cards

    client, turmas = env["client"], env["turmas"]
    with main.app.app_context():
        conn = main.get_db_connection()
        cards = {c["id"]: c for c in _build_admin_dashboard_turma_cards(conn)[0]}
    a, b, c = cards[turmas["A"]], cards[turmas["B"]], cards[turmas["C"]]
    assert not any(a[f"{k}_unknown"] for k in ("aac", "aeu", "total"))
    # Turma B's Matrix requires no AEU and offers none: NA, not unknown.
    assert (b["aeu_applicable"], b["aeu_unknown"], b["total_unknown"]) == (False, False, False)
    # Turma C has no Matrix: unknown on every line (it read "N/A" before).
    assert (c["aac_unknown"], c["aeu_unknown"], c["total_unknown"]) == (True, True, True)

    page = client.get("/admin/dashboard").get_data(as_text=True)
    card_b, card_c = _dashboard_card(page, "PPA-T12"), _dashboard_card(page, "PPA-T13")
    assert "N/A" in card_b and UNKNOWN_TITLE not in card_b
    assert "N/A" not in card_c and card_c.count(f'<span title="{UNKNOWN_TITLE}">—</span>') == 3
    assert 'class="progress"' not in card_c

    # A requirement on an axis the Matrix offers no activity of: unknown, and so is the total.
    with main.app.app_context():
        conn = main.get_db_connection()
        conn.execute("UPDATE matrizes_atividades SET horas_extensao_obrigatorias=80 WHERE id=?", (turmas["matriz_b"],))
        conn.commit()
    card_b = _dashboard_card(client.get("/admin/dashboard").get_data(as_text=True), "PPA-T12")
    assert card_b.count(f'<span title="{UNKNOWN_TITLE}">—</span>') == 2  # AEU and Total
    assert 'aria-label="Progresso AAC da turma PPA-T12"' in card_b and "N/A" not in card_b


# ---------------------------------------------------- items 5 and 6 (labels)

def test_detalhes_da_turma_says_total_aeu(env):
    page = env["client"].get(f"/admin/turma/{env['turmas']['A']}").get_data(as_text=True)
    assert '<div class="menu-item" data-field="total_ae">Total AEU</div>' in page
    assert '<div class="cell center">Total AEU</div>' in page
    assert "Total AE<" not in page


def test_the_partial_approval_button_takes_the_olive_partial_tone(env):
    import re
    from pathlib import Path


    css = Path(main.app.static_folder, "css", "modern-style.css").read_text(encoding="utf-8")
    assert (".btn.btn-deferir-parcial{ --decision-ink:var(--status-partial-text); "
            "--decision-edge:var(--status-partial-dot); --decision-tint:var(--status-partial-bg); }") in css
    client = env["client"]
    with main.app.app_context():
        req_id = main.get_db_connection().execute("SELECT id FROM requisicoes ORDER BY id LIMIT 1").fetchone()[0]
    listing = client.get("/admin/requisicoes").get_data(as_text=True)
    standalone = client.get(f"/admin/processar_requisicao/{req_id}").get_data(as_text=True)
    partial = re.search(r'<button[^>]*data-action="deferir_parte"[^>]*>', listing).group(0)
    returned = re.search(r'<button[^>]*data-action="devolver"[^>]*>', listing).group(0)
    assert "btn-deferir-parcial" in partial and "btn-parcial" not in partial
    assert "btn-parcial" in returned  # Devolver keeps the caution tone
    page_partial = re.search(r'<button[^>]*data-process-status="Deferida Parcialmente"[^>]*>', standalone).group(0)
    assert "btn-deferir-parcial" in page_partial and "btn-parcial " not in page_partial
