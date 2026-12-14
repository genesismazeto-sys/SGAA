"""Owner: a student's activity x semester progress breakdown.

Moved from ``app/views/aluno.py`` (ENGINEERING_STANDARDS §8, ACAD-PROGRESS-01)
so that ``/aluno/progresso`` and the administrator's Ver Aluno overview read
one breakdown; the output is unchanged. Keyed by ``aluno_id``.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from app.student_matrix import get_effective_matrix_for_student
from app.text import human_text_key
from app.versioning.request_history import (
    list_approved_request_history,
    list_exact_matrix_activity_catalogue,
    read_request_presentation,
)
from app.versioning.request_limits import (
    AAC_ACTIVITY_TYPE,
    AEU_ACTIVITY_TYPE,
    parse_event_date,
    semester_label_for_date,
    semester_sort_key,
)


def _extract_grupo_numero(grupo: str | None) -> int | None:
    raw = str(grupo or "").strip()
    if not raw:
        return None
    match = re.search(r"\d+", raw)
    if not match:
        return None
    try:
        return int(match.group())
    except ValueError:
        return None


def format_hours_number(value: Any) -> str:
    try:
        numeric = float(value or 0)
    except (TypeError, ValueError):
        return "0"
    if numeric.is_integer():
        return str(int(numeric))
    return f"{numeric:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def format_hours_label(value: Any) -> str:
    return f"{format_hours_number(value)}h"


def _format_progresso_grupo(tipo_atividade: str | None, grupo: str | None) -> str:
    if (tipo_atividade or "").strip() != AAC_ACTIVITY_TYPE:
        return "-"
    grupo_numero = _extract_grupo_numero(grupo)
    if grupo_numero is None:
        return "-"
    return str(grupo_numero)


def _format_progresso_limite(row) -> str:
    if not bool(row["tem_limitacao"]):
        return "-"
    labels = []
    if row["limite_horas_semestral"] is not None:
        labels.append(f"{format_hours_number(row['limite_horas_semestral'])}h/sem")
    if row["limite_horas_total"] is not None:
        labels.append(f"{format_hours_number(row['limite_horas_total'])}h total")
    return "; ".join(labels) or "-"


def _format_progresso_tempo_padrao(value: Any) -> str:
    # The version's standard hours per event (ch_por_evento), a suggestion for
    # a request -- never a limit. An activity without one shows a neutral dash.
    return "-" if value is None else format_hours_label(value)


def _build_progress_activity(row) -> dict[str, Any]:
    grupo_numero = _extract_grupo_numero(row["grupo"])
    limite_total = row["limite_horas_total"]
    limite_semestral = row["limite_horas_semestral"]
    try:
        limite_total_num = float(limite_total) if limite_total is not None else None
    except (TypeError, ValueError):
        limite_total_num = None
    try:
        limite_semestral_num = float(limite_semestral) if limite_semestral is not None else None
    except (TypeError, ValueError):
        limite_semestral_num = None
    return {
        "atividade_id": row["id"],
        "nome": row["nome"],
        "tipo_atividade": row["tipo_atividade"],
        "grupo": _format_progresso_grupo(row["tipo_atividade"], row["grupo"]),
        "tempo_padrao": _format_progresso_tempo_padrao(row["ch_por_evento"]),
        "limite": _format_progresso_limite(row),
        "tem_limitacao": bool(row["tem_limitacao"]),
        "tipo_limitacao": row["tipo_limitacao"],
        "limite_horas_total": limite_total_num,
        "limite_horas_semestral": limite_semestral_num,
        "semestres": {},
        "semestres_fmt": {},
        "semestres_limitados": {},
        "total": 0.0,
        "total_fmt": format_hours_label(0),
        "total_limitado": False,
        "_tipo_ordem": 0 if row["tipo_atividade"] == AAC_ACTIVITY_TYPE else 1,
        "_grupo_ordem": grupo_numero if grupo_numero is not None else 9999,
        "_nome_ordem": human_text_key(row["nome"]),
    }


def build_student_progress_breakdown(conn, aluno_id: int) -> dict[str, Any]:
    """The activity x semester breakdown of one student (``/aluno/progresso``).

    Every activity of the student's effective Matrix, plus any activity of
    their history outside it, with the approved hours of each past or current
    event semester; the semester / total limits mark a cell or a total that
    reached them.
    """
    matriz = get_effective_matrix_for_student(conn, aluno_id)
    atividades_por_id: dict[object, dict[str, Any]] = {}

    def _version_progress_identity(version_id, fallback):
        # Catalogue and history are projections of the same exact semantic
        # unit. Different versions of one base intentionally remain distinct.
        return ("version", int(version_id)) if version_id is not None else fallback

    atividades_catalogo = []
    tipos_matriz: set[str] = set()
    if matriz:
        atividades_catalogo = list_exact_matrix_activity_catalogue(conn, matriz["id"])
        tipos_matriz = {str(row["tipo_atividade"] or "").strip() for row in atividades_catalogo if row["tipo_atividade"]}

    for row in atividades_catalogo or []:
        key = _version_progress_identity(
            row["atividade_versao_id"],
            ("unversioned-catalogue", row["id"]),
        )
        atividades_por_id[key] = _build_progress_activity(row)

    historical_rows = conn.execute(
        """
        SELECT r.*, student.turma_id
          FROM requisicoes r
          LEFT JOIN alunos student ON student.id = r.aluno_id
         WHERE r.aluno_id = ?
      ORDER BY r.id
        """,
        (aluno_id,),
    ).fetchall()
    for raw_row in historical_rows:
        row = read_request_presentation(raw_row, conn=conn)
        key = _version_progress_identity(
            row.atividade_versao_id,
            ("unversioned-history", row.request_id),
        )
        if key in atividades_por_id:
            continue
        atividades_por_id[key] = _build_progress_activity(
            {
                "id": row.atividade_versao_id,
                "nome": row.nome,
                "tipo_atividade": row.tipo_atividade,
                "grupo": row.grupo,
                "ch_por_evento": row.ch_por_evento,
                "tem_limitacao": row.limite_total is not None
                or row.limite_semestre is not None,
                "tipo_limitacao": (
                    "semestral" if row.limite_semestre is not None else "total"
                ),
                "limite_horas_total": row.limite_total,
                "limite_horas_semestral": row.limite_semestre,
            }
        )

    semestre_atual = semester_sort_key(semester_label_for_date(datetime.date.today()))
    semestres_detectados: set[str] = set()
    requisicoes_aprovadas = list_approved_request_history(conn, aluno_id=aluno_id)
    for row in requisicoes_aprovadas:
        data_evento = parse_event_date(row.data_evento)
        if not data_evento:
            continue
        semestre = semester_label_for_date(data_evento)
        if semester_sort_key(semestre) > semestre_atual:
            continue
        horas_numericas = row.approved_hours
        key = _version_progress_identity(
            row.atividade_versao_id,
            ("unversioned-history", row.request_id),
        )
        atividade = atividades_por_id.get(key)
        if atividade is None:
            rule_row = {
                "id": row.atividade_versao_id,
                "nome": row.nome,
                "tipo_atividade": row.tipo_atividade,
                "grupo": row.grupo,
                "ch_por_evento": row.ch_por_evento,
                "tem_limitacao": row.limite_total is not None
                or row.limite_semestre is not None,
                "tipo_limitacao": (
                    "semestral" if row.limite_semestre is not None else "total"
                ),
                "limite_horas_total": row.limite_total,
                "limite_horas_semestral": row.limite_semestre,
            }
            atividade = _build_progress_activity(rule_row)
            atividades_por_id[key] = atividade
        semestres_detectados.add(semestre)
        atividade["semestres"][semestre] = round(atividade["semestres"].get(semestre, 0.0) + horas_numericas, 2)

    semestres = sorted(semestres_detectados, key=semester_sort_key)
    atividades = []
    for atividade in atividades_por_id.values():
        semestre_values = {
            semestre: round(float(atividade["semestres"].get(semestre, 0.0) or 0.0), 2)
            for semestre in semestres
        }
        total = round(sum(semestre_values.values()), 2)
        semestres_limitados = {}
        if atividade["tem_limitacao"] and atividade["limite_horas_semestral"] is not None:
            limite_semestral = float(atividade["limite_horas_semestral"])
            semestres_limitados = {
                semestre: (valor >= limite_semestral and limite_semestral > 0)
                for semestre, valor in semestre_values.items()
            }
        else:
            semestres_limitados = {semestre: False for semestre in semestres}
        atividade["semestres"] = semestre_values
        atividade["semestres_fmt"] = {
            semestre: format_hours_label(valor)
            for semestre, valor in semestre_values.items()
        }
        atividade["semestres_limitados"] = semestres_limitados
        atividade["total"] = total
        atividade["total_fmt"] = format_hours_label(total)
        atividade["total_limitado"] = bool(
            atividade["tem_limitacao"]
            and atividade["limite_horas_total"] is not None
            and atividade["limite_horas_total"] > 0
            and total >= float(atividade["limite_horas_total"])
        )
        atividades.append(atividade)

    atividades.sort(
        key=lambda atividade: (
            atividade["_tipo_ordem"],
            atividade["_grupo_ordem"],
            atividade["_nome_ordem"],
            atividade["atividade_id"],
        )
    )
    for atividade in atividades:
        atividade.pop("_tipo_ordem", None)
        atividade.pop("_grupo_ordem", None)
        atividade.pop("_nome_ordem", None)

    tipos_visiveis = {str(atividade["tipo_atividade"] or "").strip() for atividade in atividades if atividade["tipo_atividade"]}
    return {
        "semestres": semestres,
        "atividades": atividades,
        "has_extensao_na_matriz": AEU_ACTIVITY_TYPE in tipos_matriz,
        "has_aac_visivel": AAC_ACTIVITY_TYPE in tipos_visiveis,
        "has_extensao_visivel": AEU_ACTIVITY_TYPE in tipos_visiveis,
    }


__all__ = [
    "build_student_progress_breakdown",
    "format_hours_label",
    "format_hours_number",
]
