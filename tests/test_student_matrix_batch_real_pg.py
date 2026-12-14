"""ACAD-PROGRESS-03 E-PG: the batched effective-Matrix resolution on real
PostgreSQL is the single-student rule, and the progress reader's queries do
not grow with the roster. Fictitious data only."""
from __future__ import annotations

import pytest

from app.student_hour_progress import read_students_hour_progress
from app.student_matrix import get_effective_matrices_for_students, get_effective_matrix_for_student
from tests.storage_mp1_pg_support import PG_URL, Registry, adapter

pytestmark = pytest.mark.skipif(not PG_URL, reason="SGAA_PG_TEST_URL is required")


@pytest.fixture(scope="module")
def registry():
    registry = Registry("acad03")
    try:
        registry.provision_template()
        yield registry
    finally:
        assert registry.close() == 0


@pytest.fixture
def conn(registry):
    name, database_url = registry.create(template=registry.template)
    connection = adapter(database_url)
    try:
        # Seed: curso 1, Matriz 1, Turma 1 (Matriz 1), aluno 1 in Turma 1.
        statements = (
            "INSERT INTO cursos(id,nome,codigo,duracao_periodos) VALUES(2,'Outro curso','OUT',8)",
            "INSERT INTO matrizes_atividades(id,curso_id,nome) VALUES(2,1,'Matriz individual')",
            "INSERT INTO matrizes_atividades(id,curso_id,nome) VALUES(3,2,'Matriz de outro curso')",
            "INSERT INTO turmas(id,nome,numero,curso_id,ano_inicio,semestre_inicio,codigo,matriz_id)"
            " VALUES(2,'Turma 2',2,1,2026,1,'T-2026-2',NULL)",
            "INSERT INTO turmas(id,nome,numero,curso_id,ano_inicio,semestre_inicio,codigo,matriz_id)"
            " VALUES(3,'Turma 3',3,1,2026,1,'T-2026-3',3)",
        )
        for sql in statements:
            connection.execute(sql)
        students = (
            (2, None, None),  # Turma 2 has no Matrix
            (3, None, 2),     # no Turma: the assigned Matrix
            (4, 3, None),     # Turma 3 points at another Curso's Matrix: none
            (5, None, None),  # no Turma, no Matrix
            (6, 1, 2),        # Turma-bound: the Turma's Matrix, never alunos.matriz_id
        )
        for aluno_id, turma_id, matriz_id in students:
            turma = 2 if aluno_id == 2 else turma_id
            connection.execute(
                "INSERT INTO usuarios(id,nome,email,senha,tipo) VALUES(?,?,?,'x','aluno')",
                (10 + aluno_id, f"Aluno {aluno_id}", f"acad03.{aluno_id}@example.test"))
            connection.execute(
                "INSERT INTO alunos(id,usuario_id,nome,matricula,email,turma_id,matriz_id)"
                " VALUES(?,?,?,?,?,?,?)",
                (aluno_id, 10 + aluno_id, f"Aluno Sintetico {aluno_id}", f"MAT-{aluno_id}",
                 f"acad03.{aluno_id}@example.test", turma, matriz_id))
        connection.commit()
        yield connection
    finally:
        connection.rollback()
        connection.close()
        registry.drop(name)


class _Counting:
    def __init__(self, conn):
        self._conn, self.statements = conn, 0

    def execute(self, *args, **kwargs):
        self.statements += 1
        return self._conn.execute(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_epg_the_batched_resolution_is_the_single_student_rule(conn):
    ids = [1, 2, 3, 4, 5, 6]
    batched = get_effective_matrices_for_students(conn, ids)
    expected = {1: 1, 2: None, 3: 2, 4: None, 5: None, 6: 1}
    assert {k: (v["id"] if v else None) for k, v in batched.items()} == expected
    for aluno_id in ids:
        single = get_effective_matrix_for_student(conn, aluno_id)
        assert (single["id"] if single else None) == expected[aluno_id], aluno_id


def test_epg_the_progress_queries_do_not_grow_with_the_roster(conn):
    one, many = _Counting(conn), _Counting(conn)
    read_students_hour_progress(one, {1: (0, 0)})
    read_students_hour_progress(many, {1: (5, 0), 6: (10, 0), 2: (0, 0), 4: (0, 0), 5: (0, 0)})
    assert many.statements == one.statements  # one batch, one catalogue read for Matriz 1
