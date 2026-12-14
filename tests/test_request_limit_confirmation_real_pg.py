"""UI-B51 on real PostgreSQL: two approvals of one student never count stale hours (E-PG2).

``assess_approval_under_lock`` locks the student row before reading the
approved history. A second approval of the same student waits for the first
one's commit, then sees its hours: the confirmation it carried -- made
against the figures from before -- is refused as stale and nothing is
written. Approvals of different students never wait for each other.

The approval's UPDATE is guarded on the hours and date it assessed: a
student's edit that commits in between leaves it matching no row (READ
COMMITTED re-checks the WHERE on the row the edit wrote), never an approval
of hours nobody assessed.
"""
from __future__ import annotations

import json
import threading

import pytest

from app.request_limit_assessment import (
    LimitConfirmationRequired,
    assess_approval_under_lock,
    assess_request_hours,
)
from app.versioning.request_history import list_approved_request_history
from app.versioning.snapshots import read_requisicao_snapshot_for_processing
from tests.storage_mp1_pg_support import PG_URL, Registry, adapter, raw_connection
from tests.storage_mp1_support import request_snapshot

pytestmark = pytest.mark.skipif(not PG_URL, reason="SGAA_PG_TEST_URL is required")

WAIT = 10.0
EVENT = "2026-09-05"
SNAPSHOT = json.dumps({**json.loads(request_snapshot()), "limite_semestre": 20}, ensure_ascii=False)


@pytest.fixture(scope="module")
def registry():
    registry = Registry("limit51")
    try:
        registry.provision_template()
        yield registry
    finally:
        assert registry.close() == 0


@pytest.fixture
def url(registry):
    name, database_url = registry.create(template=registry.template)
    conn = adapter(database_url)
    try:
        # Student 1: 15h approved under a 20h-per-semester rule (request 5),
        # two pending 6h requests (2, 3). Student 2: one pending 25h request (4).
        # The seeded request 1 froze another rule (no limit): it never counts.
        conn.execute("INSERT INTO usuarios(id,nome,email,senha,tipo) VALUES(3,'Aluna','b51.aluna@example.test','x','aluno')")
        conn.execute("INSERT INTO alunos(id,usuario_id,nome,matricula,email,turma_id)"
                     " VALUES(2,3,'Aluna Sintetica','MAT-2','b51.aluna@example.test',1)")
        for request_id, aluno_id, horas, status in ((5, 1, 15, "Deferida"), (2, 1, 6, "Pendente"),
                                                    (3, 1, 6, "Pendente"), (4, 2, 25, "Pendente")):
            conn.execute(
                "INSERT INTO requisicoes(id,aluno_id,atividade_versao_id,data_solicitacao,data_evento,"
                "horas_solicitadas,status,regra_snapshot_json,turma_id_snapshot,turma_codigo_snapshot)"
                " VALUES(?,?,1,?,?,?,?,?,1,'T-2026-1')",
                (request_id, aluno_id, EVENT, EVENT, horas, status, SNAPSHOT),
            )
        conn.commit()
    finally:
        conn.close()
    try:
        yield database_url
    finally:
        registry.drop(name)


RULE = read_requisicao_snapshot_for_processing(
    {"regra_snapshot_json": SNAPSHOT, "atividade_versao_id": 1}
).rule


def _seen(url, request_id, aluno_id, horas):
    """The figures the administrator's page showed (read before any decision)."""
    conn = adapter(url)
    try:
        return assess_request_hours(
            list_approved_request_history(conn, aluno_id=aluno_id), RULE, data_evento=EVENT,
            horas_solicitadas=horas, horas_propostas=horas, exclude_request_id=request_id, identity=request_id)
    finally:
        conn.rollback()
        conn.close()


def _assess(conn, request_id, aluno_id, horas, confirmation):
    return assess_approval_under_lock(
        conn, request_id=request_id, aluno_id=aluno_id, atividade_versao_id=1,
        regra_snapshot_json=SNAPSHOT, rule=RULE, horas_propostas=horas, posted_confirmation=confirmation)


def _write(conn, request_id, locked):
    """The handler's guarded UPDATE; returns the rows it matched."""
    return conn.execute(
        "UPDATE requisicoes SET status='Deferida', data_processamento=?, admin_id=1"
        " WHERE id=? AND atividade_versao_id=1" + locked.guard_sql,
        [EVENT, request_id, *locked.guard_params],
    ).rowcount


def _approve(conn, request_id, aluno_id, horas, confirmation):
    """The handler's approval statements, left uncommitted."""
    assert _write(conn, request_id, _assess(conn, request_id, aluno_id, horas, confirmation)) == 1


def _statuses(url):
    conn = adapter(url)
    try:
        return {int(r["id"]): r["status"] for r in conn.execute("SELECT id, status FROM requisicoes").fetchall()}
    finally:
        conn.close()


def _waiting_on_a_lock(url, pid):
    probe = raw_connection(url, autocommit=True)
    try:
        row = probe.execute("SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s", (pid,)).fetchone()
        return row is not None and row[0] == "Lock"
    finally:
        probe.close()


def _until(predicate, timeout=WAIT):
    done = threading.Event()
    timer = threading.Timer(timeout, done.set)
    timer.start()
    try:
        while not done.is_set():
            if predicate():
                return True
            done.wait(0.05)
        return False
    finally:
        timer.cancel()


def _run(target):
    outcome = {}

    def body():
        try:
            outcome["value"] = target()
        except BaseException as exc:  # handed to the main thread
            outcome["error"] = exc

    thread = threading.Thread(target=body, daemon=True)
    thread.start()
    return thread, outcome


def test_epg2_the_second_approval_waits_and_its_confirmation_is_stale(url):
    first_seen = _seen(url, 2, 1, 6)
    second_seen = _seen(url, 3, 1, 6)
    assert first_seen.exceeded and second_seen.exceeded
    assert second_seen.lines[0].approved == 15.0  # both pages counted 15h

    first, second = adapter(url), adapter(url)
    try:
        _approve(first, 2, 1, 6, first_seen.fingerprint)  # holds the student lock
        pid = second.raw_connection.info.backend_pid
        thread, outcome = _run(lambda: _approve(second, 3, 1, 6, second_seen.fingerprint))
        assert _until(lambda: _waiting_on_a_lock(url, pid)), "the second approval did not wait"
        first.commit()
        thread.join(WAIT)
        assert not thread.is_alive()
        refusal = outcome.get("error")
        assert isinstance(refusal, LimitConfirmationRequired), outcome
        assert refusal.stale is True and refusal.assessment.lines[0].approved == 21.0
        second.rollback()

        # Confirmed against the current figures, the approval goes through.
        _approve(second, 3, 1, 6, refusal.assessment.fingerprint)
        second.commit()
    finally:
        first.close()
        second.close()
    assert _statuses(url) == {1: "Pendente", 2: "Deferida", 3: "Deferida", 4: "Pendente", 5: "Deferida"}


def test_epg2_approvals_of_different_students_do_not_wait(url):
    one_seen = _seen(url, 2, 1, 6)
    other_seen = _seen(url, 4, 2, 25)
    assert other_seen.exceeded and other_seen.lines[0].approved == 0.0
    first, other = adapter(url), adapter(url)
    try:
        _approve(first, 2, 1, 6, one_seen.fingerprint)  # student 1 locked, uncommitted
        thread, outcome = _run(lambda: _approve(other, 4, 2, 25, other_seen.fingerprint))
        thread.join(WAIT)
        assert not thread.is_alive() and "error" not in outcome, outcome
        other.commit()
        first.commit()
    finally:
        first.close()
        other.close()
    assert _statuses(url) == {1: "Pendente", 2: "Deferida", 3: "Pendente", 4: "Deferida", 5: "Deferida"}


def test_epg2_an_edit_committed_before_the_write_leaves_the_approval_matching_nothing(url):
    """Full approval of request 2 (6h) assessed; the student's edit to 19h holds
    the row, the approval's UPDATE waits on it, then matches no row."""
    seen = _seen(url, 2, 1, 6)
    approver, student = adapter(url), adapter(url)
    try:
        locked = _assess(approver, 2, 1, None, seen.fingerprint)
        assert locked.horas_solicitadas == 6
        student.execute("UPDATE requisicoes SET horas_solicitadas=19 WHERE id=2")  # uncommitted
        pid = approver.raw_connection.info.backend_pid
        thread, outcome = _run(lambda: _write(approver, 2, locked))
        assert _until(lambda: _waiting_on_a_lock(url, pid)), "the write did not wait for the edit"
        student.commit()
        thread.join(WAIT)
        assert not thread.is_alive() and outcome == {"value": 0}, outcome
        approver.rollback()
    finally:
        approver.close()
        student.close()
    conn = adapter(url)
    try:
        row = conn.execute("SELECT status, horas_solicitadas, admin_id FROM requisicoes WHERE id=2").fetchone()
        assert (row["status"], float(row["horas_solicitadas"]), row["admin_id"]) == ("Pendente", 19.0, None)
    finally:
        conn.close()


def test_epg1_the_student_preflight_route_runs_on_postgresql(url, monkeypatch):
    """The new route's SQL on PostgreSQL, through main.app: its own-request read
    (stored date included), the approved history and the other student's 404."""
    import main
    from app import db as app_db

    conn = adapter(url)
    try:
        for usuario_id in (2, 3):
            conn.execute("INSERT INTO usuario_credenciais(usuario_id,estado,auth_version) VALUES(?,'personal',1)",
                         (usuario_id,))
        conn.commit()
    finally:
        conn.close()
    monkeypatch.setattr(app_db, "DATABASE_URL", url)
    monkeypatch.setitem(main.app.config, "TESTING", True)
    assert app_db.database_backend() == "postgres"
    expected = _seen(url, 2, 1, 6)
    client = main.app.test_client()
    with client.session_transaction() as session:
        session.update(user_id=2, user_type="aluno", user_name="Aluno", auth_version=1)
    try:
        for typed_date in (EVENT, ""):  # empty keeps the stored date, as the save does
            response = client.post("/aluno/requisicoes/limites", json={
                "atividade_versao_id": 1, "data_evento": typed_date, "horas_solicitadas": "6", "requisicao_id": 2})
            assert response.status_code == 200, response.get_data(as_text=True)[:300]
            body = response.get_json()
            assert body["exceeded"] is True and body["fingerprint"] == expected.fingerprint
            assert (body["lines"][0]["approved"], body["lines"][0]["projected"]) == (15.0, 21.0)
        foreign = client.post("/aluno/requisicoes/limites", json={
            "atividade_versao_id": 1, "data_evento": EVENT, "horas_solicitadas": "6", "requisicao_id": 4})
        assert foreign.status_code == 404
    finally:
        with main.app.app_context():
            app_db.close_db_connection(None)
    assert _statuses(url) == {1: "Pendente", 2: "Pendente", 3: "Pendente", 4: "Pendente", 5: "Deferida"}
