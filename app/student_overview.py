"""Owner: the administrator's academic overview of one student (Ver Aluno).

Reads, never writes. Identity and Turma from the student record; the
effective Matrix from ``app.student_matrix``; attainment from
``app.academic_attainment`` (effective hours, NA and unknown kept apart);
the requests with their displayed status from ``app.status_presentation``;
the activity x semester breakdown from ``app.student_progress_breakdown`` --
the same breakdown the student sees on ``/aluno/progresso``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.academic_attainment import StudentAttainment, read_students_attainment
from app.matrix_scope import _matriz_option_label
from app.status_presentation import request_status_display
from app.student_hour_progress import AXIS_AAC, AXIS_AEU, axis_indicator
from app.student_matrix import get_effective_matrix_for_student
from app.presentation import format_date_ptbr
from app.student_progress_breakdown import build_student_progress_breakdown, format_hours_number
from app.versioning.request_history import list_approved_request_history, read_request_presentation
from app.versioning.request_limits import AAC_ACTIVITY_TYPE, AEU_ACTIVITY_TYPE, APPROVED_STATUSES


@dataclass(frozen=True)
class StudentOverview:
    usuario_id: int
    aluno_id: int
    nome: str
    email: str
    matricula: str
    status: str
    turma_id: int | None
    turma_codigo: str | None
    turno: str | None
    matriz_label: str | None
    attainment: StudentAttainment
    #: Per axis ("aac" / "aeu"): the list indicator and its figures formatted
    #: (approved, required, effective hours).
    axes: dict[str, dict[str, Any]]
    requests: list[dict[str, Any]]
    breakdown: dict[str, Any]
    breakdown_sections: list[dict[str, Any]]


def _requests(conn, aluno_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT r.*, student.turma_id FROM requisicoes r
             LEFT JOIN alunos student ON student.id = r.aluno_id
            WHERE r.aluno_id = ?
         ORDER BY r.data_solicitacao DESC, r.id DESC""",
        (aluno_id,),
    ).fetchall()
    items = []
    for row in rows:
        history = read_request_presentation(row, conn=conn)
        label, tone = request_status_display(row["status"], row["observacao"])
        approved = row["status"] in APPROVED_STATUSES
        items.append({
            "id": row["id"],
            "data_solicitacao": format_date_ptbr(row["data_solicitacao"]) or "—",
            "eixo": history.eixo,
            "atividade": history.nome,
            "nome_evento": row["nome_evento"] or "",
            "horas_solicitadas": format_hours_number(row["horas_solicitadas"]),
            "horas_aprovadas": format_hours_number(history.approved_hours) if approved else "—",
            "status_label": label,
            "status_tone": tone,
        })
    return items


def _axis_view(attainment: StudentAttainment, axis: str) -> dict[str, Any]:
    item = attainment.axis(axis)
    indicator = axis_indicator(attainment.progress, axis, item.approved, item.effective)
    return {
        "indicator": indicator,
        "value": format_hours_number(item.approved),
        "required": format_hours_number(indicator.required) if indicator.required else "",
        "effective": format_hours_number(item.effective),
    }


def _breakdown_sections(breakdown: dict[str, Any]) -> list[dict[str, Any]]:
    """The breakdown per activity type, as the student page splits it:
    AAC always, Extensão when the Matrix offers it or the history has it."""
    sections = []
    for tipo, titulo in ((AAC_ACTIVITY_TYPE, "Acadêmicas Complementares"),
                         (AEU_ACTIVITY_TYPE, "Extensão Universitária")):
        atividades = [a for a in breakdown["atividades"] if a["tipo_atividade"] == tipo]
        if tipo == AEU_ACTIVITY_TYPE and not (breakdown["has_extensao_na_matriz"] or atividades):
            continue
        sections.append({"tipo": tipo, "titulo": titulo, "atividades": atividades})
    return sections


def read_student_overview(conn, usuario_id: int) -> StudentOverview | None:
    row = conn.execute(
        """SELECT a.id AS aluno_id, u.id AS usuario_id, u.nome, u.email, a.matricula, a.status,
                  t.id AS turma_id, COALESCE(t.codigo, t.nome) AS turma_codigo, t.turno
             FROM usuarios u
             JOIN alunos a ON a.usuario_id = u.id
             LEFT JOIN turmas t ON t.id = a.turma_id
            WHERE u.id = ?""",
        (usuario_id,),
    ).fetchone()
    if row is None:
        return None
    aluno_id = row["aluno_id"]
    matriz = get_effective_matrix_for_student(conn, aluno_id)
    attainment = read_students_attainment(
        conn, {aluno_id: list_approved_request_history(conn, aluno_id=aluno_id)}
    )[aluno_id]
    breakdown = build_student_progress_breakdown(conn, aluno_id)
    return StudentOverview(
        usuario_id=row["usuario_id"],
        aluno_id=aluno_id,
        nome=row["nome"],
        email=row["email"],
        matricula=row["matricula"],
        status="Ativo" if str(row["status"] or "").strip().lower() == "ativo" else "Inativo",
        turma_id=row["turma_id"],
        turma_codigo=row["turma_codigo"],
        turno=row["turno"],
        matriz_label=_matriz_option_label(matriz) if matriz else None,
        attainment=attainment,
        axes={key: _axis_view(attainment, axis) for key, axis in (("aac", AXIS_AAC), ("aeu", AXIS_AEU))},
        requests=_requests(conn, aluno_id),
        breakdown=breakdown,
        breakdown_sections=_breakdown_sections(breakdown),
    )


__all__ = ["StudentOverview", "read_student_overview"]
