from __future__ import annotations

import datetime
import io
import json
import os
import re
from typing import Any

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from app.academics import DEFAULT_CURSO_TOTAL_HORAS_AAC, DEFAULT_CURSO_TOTAL_HORAS_AEU
from app.activity_document_templates import (
    read_template_file,
    student_may_download,
    template_download_response,
)
from app.activity_documentation import student_guidance_by_version
from app.admin_alerts import list_active_admin_alertas
from app.admin_files import get_admin_arquivo
from app.arquivos import ArquivoError, read_arquivo_content
from app.auth import aluno_required
from app.comprovantes import (
    ComprovanteError,
    capture_student_turma_snapshot,
    delete_request_with_comprovantes,
    find_completed_request_retry,
    new_comprovante_operation_id,
    prepare_comprovante_batch,
    remove_comprovantes,
    resolve_google_storage,
    upload_comprovantes,
    validate_comprovante_removal,
)
from app.db_maintenance import (
    ensure_admin_arquivos_table,
    ensure_requisicao_arquivos_table,
    ensure_reportes_table,
    ensure_usuario_profile_schema,
)
from app.student_matrix import (
    StudentMatrixError,
    assign_student_to_turma,
    get_effective_matrix_for_student,
)
from app.versioning.request_history import (
    APPROVED_STATUSES,
    HistoricalRequestAuthorityError,
    SnapshotProcessingAuthority,
    filter_historical_request_rows,
    list_approved_request_history,
    list_exact_matrix_activity_catalogue,
    read_historical_request,
    read_request_presentation,
)
from app.versioning.request_limits import (
    SEMESTRAL,
    TOTAL,
    build_atividade_rule_summary,
    parse_event_date,
    semester_label_for_date,
    semester_sort_key,
)
from app.presentation import _format_bytes_label, format_date_ptbr, format_semester_label
from app.reporting import REPORTE_CATEGORY_OPTIONS
from app.requisition_policy import (
    can_student_delete_requisition,
    can_student_edit_requisition,
    open_return_window,
)
from app.settings import get_return_response_days
from app.status_presentation import DOMAIN_REQUISICAO, request_statuses_shown_as, status_label
from app.student_hour_progress import AxisProgress, read_student_hour_progress
from app.student_progress_breakdown import (
    build_student_progress_breakdown,
    format_hours_number as _format_hours_number,
)
from app.student_request_edit import (
    StudentEditConflict,
    StudentRequestEdit,
    save_student_request_edit,
)
from app.request_reclassification import (
    ReclassificationConflict,
    ReclassificationRefused,
    apply_reclassification,
    log_reclassified,
    prepare_reclassification,
)
from app.security.passwords import hash_password
from app.user_accounts import (
    CREDENTIAL_STATE_PERSONAL,
    InvalidEmailError,
    get_usuario_auth_version,
    require_valid_email,
    set_usuario_email,
    set_usuario_password_hash,
)
from app.db import (
    get_db_connection,
    integrity_constraint_name,
    is_integrity_error,
    is_unique_violation,
    write_transaction,
)
from app.db_images import (
    ALUNOS_FOTO,
    REPORTES_CAPTURA,
    delete_image,
    image_marker,
    store_image,
)
from app.image_validation import (
    PROFILE_PHOTO_MAX_UPLOAD_BYTES,
    REPORT_SCREENSHOT_MAX_BYTES,
    ImageRejected,
    ImageTooLarge,
    normalize_profile_photo,
    read_upload_limited,
    validate_report_screenshot,
)
from app.sql_dialect import (
    date_compare,
    datetime_order,
    format_date_ptbr as sql_format_date_ptbr,
)
from app.storage import arquivo_documents
from app.storage import document_copies
from app.storage import request_documents as documents
from app.storage.contracts import StorageError
from app.views.images import reporte_captura_url
from app.text import human_text_contains, ptbr_text_sort_key
from app.web.filters import (
    get_date_range_query,
    get_multi_query_values,
    get_number_range_query,
    get_text_query_value,
)
from app.web.pagination import get_pagination, wants_pagination
from app.versioning import (
    prepare_versioned_requisicao_snapshot,
    RequisicaoSnapshotError,
)
from app.versioning.snapshots import read_requisicao_snapshot_for_processing
from app.request_hours import requested_hours
from app.request_limit_assessment import (
    CONFIRMATION_FIELD,
    assess_request_hours,
    needs_confirmation,
)
from utils.messages import flash

# UT-6: os helpers de alerta de atualização passaram a ter dono canônico em
# app/requisitions.py; o nome da função é mantido por contrato de teste.
def _get_main_helpers():
    from app.requisitions import (
        get_student_request_update_alert,
        mark_student_request_updates_seen,
    )

    return {
        "get_student_request_update_alert": get_student_request_update_alert,
        "mark_student_request_updates_seen": mark_student_request_updates_seen,
    }


bp_aluno = Blueprint("aluno", __name__)

DIRECT_UPLOAD_REQUIRED_MESSAGE = (
    "Os comprovantes são enviados diretamente pelo navegador e exigem JavaScript. "
    "Recarregue a página e selecione os arquivos novamente."
)

AAC_ACTIVITY_TYPE = "Acadêmica Complementar"
EXT_ACTIVITY_TYPE = "Extensão Universitária"


def _aluno_url(endpoint_name: str, **values):
    return url_for(f"aluno.{endpoint_name}", **values)


def _coerce_aluno_snapshot_scalar(value: Any) -> str | None:
    """Converte um campo escalar do payload do snapshot em string segura.

    Aceita apenas tipos escalares (str/int/float); qualquer outro tipo
    (dict/list/tuple/set) é descartado para evitar vazamento de estrutura
    complexa para o template do aluno. Strings vazias viram None.
    """
    if value is None:
        return None
    if isinstance(value, (dict, list, tuple, set)):
        return None
    if isinstance(value, str):
        trimmed = value.strip()
        return trimmed or None
    return value


def _build_aluno_requisicao_snapshot_display(
    *,
    atividade_versao_id: Any,
    regra_snapshot_json: Any,
    versao_row: Any | None,
) -> dict[str, Any] | None:
    """Extrai um payload read-only de snapshot para o template do aluno.

    Retorna None quando não houver snapshot registrado. Quando o payload
    JSON for inválido, faz fallback silencioso usando apenas os campos
    disponíveis no banco, sem nunca lançar exceção.
    """
    has_atividade_versao_id = atividade_versao_id not in (None, "")
    if not has_atividade_versao_id:
        return None

    display: dict[str, Any] = {
        "snapshot_versionado_presente": True,
        "snapshot_vn": None,
        "snapshot_eixo": None,
        "snapshot_grupo": None,
        "snapshot_written_at": None,
        "snapshot_flow_origin": None,
    }

    raw_snapshot = regra_snapshot_json
    parsed: dict[str, Any] | None = None
    if raw_snapshot is not None:
        try:
            candidate = json.loads(str(raw_snapshot))
            if isinstance(candidate, dict):
                parsed = candidate
        except (TypeError, ValueError, json.JSONDecodeError):
            parsed = None

    if parsed is not None:
        for key, target in (
            ("snapshot_eixo", "eixo"),
            ("snapshot_grupo", "grupo"),
            ("snapshot_written_at", "snapshot_written_at"),
            ("snapshot_flow_origin", "flow_origin"),
        ):
            display[key] = _coerce_aluno_snapshot_scalar(parsed.get(target))

        # Frozen ordinal: historical only ("Versão da atividade registrada").
        # The operational version is the linked atividade_versao.numero_versao.
        payload_vn = parsed.get("atividade_versao_numero")
        if payload_vn is not None:
            try:
                display["snapshot_vn"] = int(payload_vn)
            except (TypeError, ValueError):
                pass

    # Current catalogue data is only a corruption/legacy-display fallback. A
    # valid persisted snapshot always wins for historical presentation.
    if versao_row is not None:
        for key, source in (
            ("snapshot_eixo", "eixo"),
            ("snapshot_grupo", "grupo"),
        ):
            if display[key] is None and source in versao_row.keys():
                display[key] = _coerce_aluno_snapshot_scalar(versao_row[source])

    return display


def _get_aluno_scope(conn, usuario_id: int):
    return conn.execute(
        """
        SELECT a.id AS aluno_id,
               a.turma_id,
               a.matriz_id AS aluno_matriz_id,
               t.curso_id AS turma_curso_id
          FROM alunos a
          LEFT JOIN turmas t ON t.id = a.turma_id
         WHERE a.usuario_id = ?
        """,
        (usuario_id,),
    ).fetchone()


def _get_effective_matriz_for_usuario(conn, usuario_id: int):
    aluno_scope = _get_aluno_scope(conn, usuario_id)
    if not aluno_scope:
        return None, None
    matriz = get_effective_matrix_for_student(conn, aluno_scope["aluno_id"])
    return aluno_scope, matriz


def _list_atividades_for_usuario(
    conn,
    usuario_id: int,
    tipo_filtro: str,
    include_activity_id: int | None = None,
):
    aluno_scope, matriz = _get_effective_matriz_for_usuario(conn, usuario_id)
    if not aluno_scope:
        return None, None, []
    if not matriz:
        return aluno_scope, None, []

    atividades = list_exact_matrix_activity_catalogue(conn, matriz["id"])
    if tipo_filtro != "Todas":
        atividades = [
            atividade
            for atividade in atividades
            if atividade["tipo_atividade"] == tipo_filtro
        ]

    listed_ids = {atividade["id"] for atividade in atividades}
    if include_activity_id and include_activity_id not in listed_ids:
        current = conn.execute(
            """SELECT v.id, v.id AS atividade_versao_id, v.atividade_base_id,
                      b.nome_conceito AS nome,
                      CASE v.eixo WHEN 'AAC' THEN 'Acadêmica Complementar' ELSE 'Extensão Universitária' END AS tipo_atividade,
                      v.grupo, v.ch_por_evento,
                      v.limite_total AS limite_horas_total,
                      v.limite_semestre AS limite_horas_semestral,
                      v.documentos_json,
                      (v.limite_total IS NOT NULL OR v.limite_semestre IS NOT NULL) AS tem_limitacao,
                      CASE WHEN v.limite_semestre IS NOT NULL THEN 'semestral' ELSE 'total' END AS tipo_limitacao,
                      COALESCE(v.limite_semestre,v.limite_total) AS limite_horas
                 FROM atividade_versao v JOIN atividade_base b ON b.id=v.atividade_base_id
                WHERE v.id=?""", (include_activity_id,)
        ).fetchone()
        if current and (
            tipo_filtro == "Todas" or current["tipo_atividade"] == tipo_filtro
        ):
            atividades.append({key: current[key] for key in current.keys()})

    atividades.sort(
        key=lambda atividade: (
            str(atividade.get("tipo_atividade") or ""),
            str(atividade.get("grupo") or ""),
            ptbr_text_sort_key(atividade.get("nome")),
        )
    )
    # Documentação exigida of each exact version the form offers (informative).
    guidance = student_guidance_by_version(conn, atividades)
    for atividade in atividades:
        atividade["orientacao"] = guidance.get(int(atividade["id"]))
    return aluno_scope, matriz, atividades


def _is_activity_allowed_for_usuario(
    conn,
    usuario_id: int,
    atividade_id: int,
    current_activity_id: int | None = None,
) -> bool:
    _, matriz = _get_effective_matriz_for_usuario(conn, usuario_id)
    if not matriz:
        return False
    if current_activity_id and atividade_id == current_activity_id:
        return True
    row = conn.execute(
        "SELECT 1 FROM matriz_atividade_versao_item WHERE matriz_id = ? AND atividade_versao_id = ?",
        (matriz["id"], atividade_id),
    ).fetchone()
    return row is not None


def _parse_iso_date(value: Any) -> datetime.date | None:
    return parse_event_date(value)


def _get_semestre(data: datetime.date) -> str:
    return semester_label_for_date(data)


def _format_semestre_referencia(label: str | None) -> str:
    """Present a ``YYYY/N`` semester as ``NS/YYYY`` (e.g. 2026/2 -> 2S/2026)."""
    return format_semester_label(label)


# How each limitation line's period reads on the student dashboard.
_PERIODICIDADE_LABELS = {SEMESTRAL: "semestral", TOTAL: "total no curso"}


def _semestre_sort_key(label: str) -> tuple[int, int]:
    return semester_sort_key(label)


def _grupo_key(grupo: str | None) -> str:
    """The Grupo select's key, as the form's script computes it.

    "N - Descrição" is keyed by N; any other group (Extensão's "NA") by its
    own text, so its activities stay reachable.
    """
    raw = str(grupo or "").strip()
    numbered = re.match(r"^(\d+)\s*-\s*", raw)
    return numbered.group(1) if numbered else raw


def _hour_goal_view(progress: AxisProgress) -> dict[str, Any]:
    """One dashboard hour card (or the total line) from its AxisProgress."""
    return {
        "estado": progress.state,
        "tem_meta": progress.has_target,
        "horas_fmt": _format_hours_number(progress.completed),
        "meta_fmt": _format_hours_number(progress.target) if progress.has_target else None,
        "pct": progress.pct,
    }


def _build_aluno_progresso_payload(conn, usuario_id: int) -> dict[str, Any] | None:
    aluno_scope = _get_aluno_scope(conn, usuario_id)
    if not aluno_scope:
        return None
    return build_student_progress_breakdown(conn, aluno_scope["aluno_id"])


@bp_aluno.route("/aluno/dashboard")
@aluno_required
def aluno_dashboard():
    helpers = _get_main_helpers()
    get_student_request_update_alert = helpers["get_student_request_update_alert"]
    mark_student_request_updates_seen = helpers["mark_student_request_updates_seen"]
    conn = get_db_connection()
    usuario_id = session.get("user_id")

    aluno_info = conn.execute(
        """
        SELECT a.*, t.id AS turma_rel_id, t.curso_id AS turma_curso_id,
               c.nome AS curso_nome, c.codigo AS curso_codigo,
               m.nome AS matriz_nome
          FROM alunos a
          LEFT JOIN turmas t ON t.id = a.turma_id
          LEFT JOIN cursos c ON c.id = t.curso_id
          LEFT JOIN matrizes_atividades m ON m.id = a.matriz_id AND m.curso_id=t.curso_id
         WHERE a.usuario_id = ?
        """,
        (usuario_id,),
    ).fetchone()
    if not aluno_info:
        flash("Dados do aluno não encontrados.", "error")
        return redirect(url_for("login"))

    requisicoes_rows = conn.execute(
        """
        SELECT r.*, a.turma_id
        FROM requisicoes r
        LEFT JOIN alunos a ON a.id = r.aluno_id
        WHERE r.aluno_id = ?
        ORDER BY r.data_solicitacao DESC
        """,
        (aluno_info["id"],),
    ).fetchall()

    requisicoes = []
    historico_aprovado = []
    for row in requisicoes_rows:
        item = {key: row[key] for key in row.keys()}
        history = read_request_presentation(row, conn=conn)
        item["atividade_nome"] = history.nome
        item["tipo_atividade"] = history.tipo_atividade
        item["grupo"] = history.grupo
        item["horas_aprovadas"] = history.approved_hours
        requisicoes.append(item)
        if history.status in APPROVED_STATUSES:
            historico_aprovado.append(history)

    approved = [
        req for req in requisicoes if req["status"] in APPROVED_STATUSES
    ]
    totals_by_type = {}
    for req in approved:
        totals_by_type[req["tipo_atividade"]] = (
            totals_by_type.get(req["tipo_atividade"], 0.0) + req["horas_aprovadas"]
        )
    horas_por_tipo = [
        {"tipo_atividade": key, "total_horas": value}
        for key, value in totals_by_type.items()
    ]

    total_horas_academicas = sum(
        req["horas_aprovadas"]
        for req in requisicoes
        if req["status"] in ("Deferida", "Deferida Parcialmente") and req["tipo_atividade"] == "Acadêmica Complementar"
    )
    total_horas_extensao = sum(
        req["horas_aprovadas"]
        for req in requisicoes
        if req["status"] in ("Deferida", "Deferida Parcialmente") and req["tipo_atividade"] == "Extensão Universitária"
    )
    # An axis the effective Matrix does not offer reads "NA" and stays out of
    # the total; no Matrix at all is "undefined", and a requirement on an axis
    # the Matrix offers no activity of is "inconsistent" -- both unknown
    # (app.student_hour_progress).
    progresso_horas = read_student_hour_progress(
        conn,
        aluno_info["id"],
        completed_aac=total_horas_academicas,
        completed_aeu=total_horas_extensao,
    )

    total_reqs = len(requisicoes)
    pendentes = sum(1 for req in requisicoes if req["status"] == "Pendente")
    pendentes_acad = sum(1 for req in requisicoes if req["status"] == "Pendente" and req["tipo_atividade"] == "Acadêmica Complementar")
    pendentes_ext = sum(1 for req in requisicoes if req["status"] == "Pendente" and req["tipo_atividade"] == "Extensão Universitária")

    hoje = datetime.date.today()
    # Para Retificar lists exactly the requests the edit route accepts: a
    # Devolvida request inside its return window (app.requisition_policy).
    return_days = get_return_response_days(conn)
    corrigiveis_lista = []
    for req in requisicoes:
        janela = open_return_window(req["status"], req["data_processamento"], return_days)
        if janela is None:
            continue
        corrigiveis_lista.append(
            {
                "id": req["id"],
                "nome": req["atividade_nome"],
                "tipo_atividade": req["tipo_atividade"],
                "dias_restantes": janela.remaining_days,
                "dias_total": janela.total_days,
                "data_expira": janela.deadline.strftime("%d/%m/%Y") if janela.deadline else None,
            }
        )

    corrigiveis = len(corrigiveis_lista)
    deferidas = sum(1 for req in requisicoes if req["status"] in ("Deferida", "Deferida Parcialmente"))
    indeferidas = sum(1 for req in requisicoes if req["status"] in request_statuses_shown_as("Indeferida"))
    horas_deferidas_total = sum(req["horas_aprovadas"] for req in requisicoes if req["status"] in ("Deferida", "Deferida Parcialmente"))
    aprov_pct = (deferidas / total_reqs * 100.0) if total_reqs else 0.0
    pend_pct = (pendentes / total_reqs * 100.0) if total_reqs else 0.0

    # Most urgent first; requests without a deadline (0 days configured) last.
    def _urgencia(item):
        return (item["dias_restantes"] is None, item["dias_restantes"] or 0)

    corrigiveis_acad = sorted(
        [item for item in corrigiveis_lista if item["tipo_atividade"] == "Acadêmica Complementar"],
        key=_urgencia,
    )
    corrigiveis_ext = sorted(
        [item for item in corrigiveis_lista if item["tipo_atividade"] == "Extensão Universitária"],
        key=_urgencia,
    )

    # Canonical limitation authority: one line per Activity rule, never per
    # group. Semester lines count only the current semester's approved hours;
    # total lines count the whole history of that exact frozen rule.
    semestre_referencia = _get_semestre(hoje)
    resumo_limites = build_atividade_rule_summary(
        historico_aprovado,
        semester_label=semestre_referencia,
    )
    limitacoes_acad = []
    limitacoes_ext = []
    for linha in resumo_limites:
        item = {
            "atividade_base_id": linha.atividade_base_id,
            "nome": linha.nome,
            "eixo": linha.eixo,
            "tipo_atividade": linha.tipo_atividade,
            "grupo": linha.grupo,
            "consumido": linha.consumido,
            "limite": linha.limite,
            "consumido_fmt": _format_hours_number(linha.consumido),
            "limite_fmt": _format_hours_number(linha.limite),
            "periodicidade": linha.periodicidade,
            "periodicidade_label": _PERIODICIDADE_LABELS[linha.periodicidade],
            "pct": linha.pct,
        }
        if linha.tipo_atividade == AAC_ACTIVITY_TYPE:
            limitacoes_acad.append(item)
        elif linha.tipo_atividade == EXT_ACTIVITY_TYPE:
            limitacoes_ext.append(item)

    alertas_ativos = list(list_active_admin_alertas(conn))
    update_alert = get_student_request_update_alert(conn, aluno_info["id"])
    if update_alert:
        alertas_ativos.insert(0, update_alert["alerta"])
        mark_student_request_updates_seen(conn, update_alert["requisicao_ids"])
        conn.commit()

    return render_template(
        "aluno_dashboard.html",
        aluno=aluno_info,
        requisicoes=requisicoes,
        horas_por_tipo=horas_por_tipo,
        total_horas_academicas=total_horas_academicas,
        total_horas_extensao=total_horas_extensao,
        progresso_acad=_hour_goal_view(progresso_horas.aac),
        progresso_ext=_hour_goal_view(progresso_horas.aeu),
        progresso_total=_hour_goal_view(progresso_horas.total),
        total_reqs=total_reqs,
        pendentes=pendentes,
        corrigiveis=corrigiveis,
        pendentes_acad=pendentes_acad,
        pendentes_ext=pendentes_ext,
        deferidas=deferidas,
        indeferidas=indeferidas,
        horas_deferidas_total=horas_deferidas_total,
        aprov_pct=aprov_pct,
        pend_pct=pend_pct,
        corrigiveis_acad=corrigiveis_acad,
        corrigiveis_ext=corrigiveis_ext,
        limitacoes_acad=limitacoes_acad,
        limitacoes_ext=limitacoes_ext,
        semestre_referencia_label=_format_semestre_referencia(semestre_referencia),
        alertas_ativos=alertas_ativos,
    )


@bp_aluno.route("/aluno/progresso")
@aluno_required
def aluno_progresso():
    conn = get_db_connection()
    usuario_id = session.get("user_id")
    payload = _build_aluno_progresso_payload(conn, usuario_id)
    if not payload:
        flash("Dados do aluno não encontrados.", "error")
        return redirect(url_for("login"))

    wants_json = (request.args.get("format") or "").strip().lower() == "json"
    accepts_json = request.accept_mimetypes["application/json"] > request.accept_mimetypes["text/html"]
    if wants_json or accepts_json:
        return jsonify(payload)

    atividades = payload["atividades"]
    tipo_map = {
        "aac": AAC_ACTIVITY_TYPE,
        "academica": AAC_ACTIVITY_TYPE,
        "academicas": AAC_ACTIVITY_TYPE,
        "ext": EXT_ACTIVITY_TYPE,
        "extensao": EXT_ACTIVITY_TYPE,
        "extensão": EXT_ACTIVITY_TYPE,
    }
    requested_type = tipo_map.get((request.args.get("tipo") or "").strip().lower())
    tipos_visiveis = {atividade["tipo_atividade"] for atividade in atividades}
    if requested_type not in tipos_visiveis:
        requested_type = AAC_ACTIVITY_TYPE if AAC_ACTIVITY_TYPE in tipos_visiveis else None
    if requested_type is None and EXT_ACTIVITY_TYPE in tipos_visiveis:
        requested_type = EXT_ACTIVITY_TYPE
    if requested_type is None:
        requested_type = AAC_ACTIVITY_TYPE

    atividades_exibidas = [
        atividade for atividade in atividades if atividade["tipo_atividade"] == requested_type
    ]
    aac_atividades_count = sum(
        1 for atividade in atividades if atividade["tipo_atividade"] == AAC_ACTIVITY_TYPE
    )
    aeu_atividades_count = sum(
        1 for atividade in atividades if atividade["tipo_atividade"] == EXT_ACTIVITY_TYPE
    )
    mostrar_menu_tipos = bool(
        payload["has_extensao_na_matriz"]
        and payload["has_aac_visivel"]
        and payload["has_extensao_visivel"]
    )
    tipo_options = [
        {"value": "aac", "label": "Acadêmicas Complementares", "tipo": AAC_ACTIVITY_TYPE},
        {"value": "extensao", "label": "Extensão Universitária", "tipo": EXT_ACTIVITY_TYPE},
    ]
    tipo_option_map = {item["tipo"]: item for item in tipo_options}
    current_option = tipo_option_map.get(requested_type, tipo_options[0])
    descricao_por_tipo = {
        AAC_ACTIVITY_TYPE: "Atividades AAC aplicáveis à matriz da turma e histórico já utilizado pelo aluno.",
        EXT_ACTIVITY_TYPE: "Atividades de extensão aplicáveis à matriz da turma e histórico preservado do aluno.",
    }

    return render_template(
        "aluno_progresso.html",
        semestres=payload["semestres"],
        atividades=atividades,
        atividades_exibidas=atividades_exibidas,
        mostrar_menu_tipos=mostrar_menu_tipos,
        tipo_progresso_atual=requested_type,
        tipo_progresso_valor=current_option["value"],
        tipo_progresso_titulo=current_option["label"],
        tipo_progresso_descricao=descricao_por_tipo.get(requested_type, descricao_por_tipo[AAC_ACTIVITY_TYPE]),
        tipo_progresso_opcoes=tipo_options,
        aac_atividades_count=aac_atividades_count,
        aeu_atividades_count=aeu_atividades_count,
    )


@bp_aluno.route("/aluno/meus_dados", methods=["GET", "POST"])
@aluno_required
def aluno_meus_dados():
    conn = get_db_connection()
    ensure_usuario_profile_schema(conn)
    usuario_id = session["user_id"]
    aluno = conn.execute(
        """
        SELECT a.id AS aluno_id,
               u.nome,
               u.email,
               a.matricula,
               a.turma_id,
               a.foto_perfil,
               COALESCE(t.codigo, t.nome, '') AS turma
          FROM usuarios u
          JOIN alunos a ON u.id = a.usuario_id
          LEFT JOIN turmas t ON t.id = a.turma_id
         WHERE u.id = ?
        """,
        (usuario_id,),
    ).fetchone()

    if request.method == "POST":
        nome = request.form["nome"]
        email = request.form["email"]
        matricula = request.form["matricula"]
        turma_id_raw = request.form.get("turma_id")
        senha = request.form.get("senha")

        # Valida turma_id: deve ser inteiro positivo correspondente a uma turma existente.
        # Mant\u00e9m a turma atual quando nenhum valor v\u00e1lido for enviado.
        current_turma_id = aluno["turma_id"] if aluno and "turma_id" in aluno.keys() else None
        turma_id = current_turma_id
        if turma_id_raw not in (None, "", "0"):
            try:
                candidate = int(turma_id_raw)
                if candidate > 0:
                    exists = conn.execute(
                        "SELECT 1 FROM turmas WHERE id = ? AND status = 'Ativa'",
                        (candidate,),
                    ).fetchone()
                    if exists:
                        turma_id = candidate
                    else:
                        flash("Turma selecionada inv\u00e1lida; mantida a anterior.", "warning")
            except (TypeError, ValueError):
                flash("Turma selecionada inv\u00e1lida; mantida a anterior.", "warning")

        try:
            require_valid_email(email)
            hashed_password = hash_password(senha) if senha else None
            conn.execute("UPDATE usuarios SET nome = ? WHERE id = ?", (nome, usuario_id))
            set_usuario_email(conn, usuario_id, email)
            if hashed_password:
                set_usuario_password_hash(
                    conn,
                    usuario_id,
                    hashed_password,
                    credential_state=CREDENTIAL_STATE_PERSONAL,
                )
            session["user_name"] = nome

            assign_student_to_turma(conn, aluno["aluno_id"], turma_id)
            conn.execute(
                "UPDATE alunos SET nome = ?, matricula = ?, email = ? WHERE usuario_id = ?",
                (nome, matricula, email, usuario_id),
            )

            remove_foto = request.form.get("remove_foto") == "1"
            foto_file = request.files.get("foto_perfil")
            if remove_foto:
                delete_image(conn, ALUNOS_FOTO, aluno["aluno_id"])
                session.pop("foto_perfil", None)
            elif foto_file and foto_file.filename:
                try:
                    foto = normalize_profile_photo(
                        read_upload_limited(foto_file, PROFILE_PHOTO_MAX_UPLOAD_BYTES)
                    )
                except ImageTooLarge:
                    flash(f"Arquivo muito grande. Tamanho máximo: {_format_bytes_label(PROFILE_PHOTO_MAX_UPLOAD_BYTES)}.", "error")
                except ImageRejected:
                    flash("Foto inválida. Use PNG ou JPG.", "error")
                else:
                    store_image(conn, ALUNOS_FOTO, aluno["aluno_id"], foto)
                    session["foto_perfil"] = foto.version
            conn.commit()
            if senha:
                session["auth_version"] = get_usuario_auth_version(conn, usuario_id)
            flash("Seus dados foram atualizados com sucesso.", "success")
            return redirect(_aluno_url("aluno_dashboard"))
        except (InvalidEmailError, StudentMatrixError) as exc:
            conn.rollback()
            flash(str(exc), "error")
        except Exception as exc:
            conn.rollback()
            if is_integrity_error(exc):
                if is_unique_violation(exc) and integrity_constraint_name(exc) == "usuarios.email":
                    flash("Erro: Já existe outro usuário com este e-mail.", "error")
                elif is_unique_violation(exc) and integrity_constraint_name(exc) == "alunos.matricula":
                    flash("Erro: Já existe outro aluno com esta matrícula.", "error")
                else:
                    flash(f"Erro ao atualizar dados: {exc}", "error")
            else:
                flash(f"Erro inesperado ao atualizar dados: {exc}", "error")

    turmas = conn.execute(
        """
        SELECT t.id, COALESCE(t.codigo, t.nome) AS nome
          FROM turmas t
         WHERE t.status='Ativa'
      ORDER BY t.ano_inicio DESC, t.semestre_inicio DESC, nome
        """
    ).fetchall()
    return render_template(
        "aluno_meus_dados.html",
        base_template="base_aluno.html",
        profile=aluno,
        foto_versao=image_marker(conn, ALUNOS_FOTO, aluno["aluno_id"]) if aluno else None,
        show_student_fields=True,
        cancel_url=_aluno_url("aluno_dashboard"),
        turmas=turmas,
    )


@bp_aluno.route("/aluno/arquivos")
@aluno_required
def aluno_arquivos():
    page, per_page, offset = get_pagination(default_per_page=25)
    q = (request.args.get("q") or "").strip()
    titulo_filter = get_text_query_value("titulo")
    descricao_filter = get_text_query_value("descricao")
    data_upload_min, data_upload_max = get_date_range_query("data_upload")
    tipo_values = [
        str(value or "").strip().lower()
        for value in get_multi_query_values("tipo")
        if str(value or "").strip()
    ]
    sort_field = (request.args.get("s") or "").strip().lower()
    sort_dir = (request.args.get("dir") or "asc").strip().lower()

    conn = get_db_connection()
    ensure_admin_arquivos_table(conn)
    arquivos = []
    rows = conn.execute(
        f"""
        SELECT id,
               titulo,
               descricao,
               filename,
               original_filename,
               COALESCE({sql_format_date_ptbr(conn, "criado_em")}, '-') AS data_upload,
               criado_em
          FROM admin_arquivos
         WHERE visivel = 1
           AND storage_status IN ('legacy_active','active','replacement_cleanup_pending')
      ORDER BY {datetime_order(conn, "criado_em")} DESC, id DESC
        """
    ).fetchall()

    tipos_disponiveis = set()
    for row in rows:
        original_filename = row["original_filename"] or row["filename"] or ""
        tipo = os.path.splitext(original_filename)[1].lstrip(".").upper() or "Arquivo"
        tipos_disponiveis.add(tipo)
        arquivos.append(
            {
                "id": row["id"],
                "titulo": row["titulo"],
                "descricao": row["descricao"],
                "filename": row["filename"],
                "original_filename": original_filename,
                "data_upload": row["data_upload"],
                "criado_em": row["criado_em"],
                "tipo": tipo,
            }
        )

    if q:
        q_norm = q.casefold()
        arquivos = [
            arquivo
            for arquivo in arquivos
            if human_text_contains(arquivo.get("titulo"), q)
            or human_text_contains(arquivo.get("descricao"), q)
            or q_norm in str(arquivo.get("original_filename") or "").casefold()
        ]

    if tipo_values:
        tipos_filtrados = set(tipo_values)
        arquivos = [
            arquivo
            for arquivo in arquivos
            if str(arquivo.get("tipo") or "").strip().lower() in tipos_filtrados
        ]

    if titulo_filter:
        arquivos = [
            arquivo
            for arquivo in arquivos
            if human_text_contains(arquivo.get("titulo"), titulo_filter)
        ]

    if descricao_filter:
        arquivos = [
            arquivo
            for arquivo in arquivos
            if human_text_contains(arquivo.get("descricao"), descricao_filter)
        ]

    if data_upload_min or data_upload_max:
        filtrados = []
        for arquivo in arquivos:
            created_date = str(arquivo.get("criado_em") or "")[:10]
            if data_upload_min and (not created_date or created_date < data_upload_min):
                continue
            if data_upload_max and (not created_date or created_date > data_upload_max):
                continue
            filtrados.append(arquivo)
        arquivos = filtrados

    sort_map = {
        "titulo": lambda arquivo: ptbr_text_sort_key(arquivo.get("titulo")),
        "descricao": lambda arquivo: ptbr_text_sort_key(arquivo.get("descricao")),
        "data_upload": lambda arquivo: str(arquivo.get("criado_em") or ""),
        "tipo": lambda arquivo: str(arquivo.get("tipo") or "").casefold(),
    }
    if sort_field in sort_map:
        arquivos.sort(key=sort_map[sort_field], reverse=(sort_dir == "desc"))

    total = len(arquivos)
    apply_limit = wants_pagination()
    if apply_limit:
        arquivos = arquivos[offset : offset + per_page]
    total_pages = (total + per_page - 1) // per_page if apply_limit and per_page else 1

    filter_schema = [
        {
            "param": "titulo",
            "label": "Título",
            "type": "text_contains",
            "placeholder": "Contém no título",
        },
        {
            "param": "descricao",
            "label": "Descrição",
            "type": "text_contains",
            "placeholder": "Contém na descrição",
        },
        {
            "param": "data_upload",
            "label": "Data de upload",
            "type": "date_range",
            "min_label": "De",
            "max_label": "Até",
        },
    ]
    if tipos_disponiveis:
        filter_schema.append(
            {
                "param": "tipo",
                "label": "Tipo",
                "type": "multi_select",
                "values": [{"value": tipo, "label": tipo} for tipo in sorted(tipos_disponiveis)],
            }
        )

    return render_template(
        "aluno_arquivos.html",
        arquivos=arquivos,
        filter_schema=filter_schema,
        page=page,
        per_page=per_page,
        total=total,
        total_pages=total_pages,
    )


@bp_aluno.route("/aluno/arquivos/ver/<int:arquivo_id>")
@aluno_required
def aluno_visualizar_arquivo(arquivo_id: int):
    conn = get_db_connection()
    arquivo = get_admin_arquivo(conn, arquivo_id)
    if not arquivo or not arquivo["visivel"]:
        flash("Arquivo não encontrado.", "error")
        return redirect(_aluno_url("aluno_arquivos"))
    if arquivo_documents.is_canonical(arquivo):
        # Canonical custody -> 60-second signed private URL or verified drive copy (inline).
        download = arquivo_documents.serves_as_attachment(conn, arquivo)
        try:
            document = arquivo_documents.canonical_document(conn, arquivo, download=download)
        except ArquivoError as exc:
            flash(exc.user_message, "error")
            return redirect(_aluno_url("aluno_arquivos"))
        return document_copies.response(document, download=download)
    try:
        content, mime_type, download_name = read_arquivo_content(
            conn,
            arquivo,
            upload_root=str(current_app.config["UPLOAD_FOLDER"]),
        )
    except ArquivoError as exc:
        flash(exc.user_message, "error")
        return redirect(_aluno_url("aluno_arquivos"))
    response = send_file(
        io.BytesIO(content),
        mimetype=mime_type,
        as_attachment=False,
        download_name=download_name,
        conditional=False,
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp_aluno.route("/aluno/arquivos/download/<int:arquivo_id>")
@aluno_required
def aluno_baixar_arquivo(arquivo_id: int):
    conn = get_db_connection()
    arquivo = get_admin_arquivo(conn, arquivo_id)
    if not arquivo or not arquivo["visivel"]:
        flash("Arquivo não encontrado.", "error")
        return redirect(_aluno_url("aluno_arquivos"))

    if arquivo_documents.is_canonical(arquivo):
        # Canonical custody -> 60-second signed private URL or verified drive copy (named download).
        try:
            document = arquivo_documents.canonical_document(conn, arquivo, download=True)
        except ArquivoError as exc:
            flash(exc.user_message, "error")
            return redirect(_aluno_url("aluno_arquivos"))
        return document_copies.response(document, download=True)
    try:
        content, mime_type, download_name = read_arquivo_content(
            conn,
            arquivo,
            upload_root=str(current_app.config["UPLOAD_FOLDER"]),
        )
    except ArquivoError as exc:
        flash(exc.user_message, "error")
        return redirect(_aluno_url("aluno_arquivos"))
    resp = send_file(
        io.BytesIO(content),
        mimetype=mime_type,
        as_attachment=True,
        download_name=download_name,
        conditional=False,
        max_age=0,
    )
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@bp_aluno.route("/aluno/modelos/<int:modelo_id>/baixar")
@aluno_required
def aluno_baixar_modelo(modelo_id: int):
    """A fill-in template of an activity the student may request or already requested."""
    conn = get_db_connection()
    template = read_template_file(conn, modelo_id)
    if not student_may_download(conn, usuario_id=int(session["user_id"]), template=template):
        abort(404)
    return template_download_response(template)


def _aluno_reportes(conn, aluno_id):
    rows = conn.execute(
        f"""
        SELECT rep.id, rep.titulo, rep.descricao, rep.categoria, rep.screenshot_filename,
               rep.status, rep.criado_em, rep.atualizado_em, cap.sha256 AS captura_sha256
          FROM reportes rep
          LEFT JOIN reportes_captura cap ON cap.reporte_id = rep.id
         WHERE rep.aluno_id = ?
      ORDER BY {datetime_order(conn, "rep.criado_em")} DESC, rep.id DESC
        """,
        (aluno_id,),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "titulo": row["titulo"],
            "descricao": row["descricao"],
            "categoria": row["categoria"],
            "screenshot_url": reporte_captura_url(
                row["id"], row["captura_sha256"], row["screenshot_filename"]
            ),
            "status": row["status"],
            "criado_em_fmt": format_date_ptbr(row["criado_em"]),
            "atualizado_em_fmt": format_date_ptbr(row["atualizado_em"]),
        }
        for row in rows
    ]


@bp_aluno.route("/aluno/reportar", methods=["GET", "POST"])
@aluno_required
def aluno_reportar():
    categoria_options = REPORTE_CATEGORY_OPTIONS

    conn = get_db_connection()
    ensure_reportes_table(conn)
    usuario_id = session.get("user_id")
    aluno = conn.execute(
        "SELECT id, nome, matricula FROM alunos WHERE usuario_id = ?",
        (usuario_id,),
    ).fetchone()
    if not aluno:
        flash("Dados do aluno não encontrados.", "error")
        return redirect(_aluno_url("aluno_dashboard"))

    form_data = {
        "categoria": categoria_options[0],
        "titulo": "",
        "descricao": "",
    }

    if request.method == "POST":
        categoria = (request.form.get("categoria") or "").strip()
        titulo = (request.form.get("titulo") or "").strip()
        descricao = (request.form.get("descricao") or "").strip()
        captura_tela = request.files.get("captura_tela")

        form_data = {
            "categoria": categoria or categoria_options[0],
            "titulo": titulo,
            "descricao": descricao,
        }

        if categoria not in categoria_options:
            categoria = categoria_options[0]

        if not titulo or not descricao:
            flash("Informe o título e descreva o problema encontrado.", "error")
        else:
            captura = None
            if captura_tela and getattr(captura_tela, "filename", ""):
                try:
                    captura = validate_report_screenshot(
                        read_upload_limited(captura_tela, REPORT_SCREENSHOT_MAX_BYTES)
                    )
                except ImageTooLarge:
                    flash(f"Arquivo muito grande. Tamanho máximo: {_format_bytes_label(REPORT_SCREENSHOT_MAX_BYTES)}.", "error")
                except ImageRejected:
                    flash("A captura deve estar em PNG, JPG, JPEG ou WEBP.", "error")
                if captura is None:
                    return render_template(
                        "aluno_reportar.html",
                        aluno=aluno,
                        form_data=form_data,
                        categoria_options=categoria_options,
                        reportes=_aluno_reportes(conn, aluno["id"]),
                    )

            reporte_id = conn.execute(
                """
                INSERT INTO reportes (aluno_id, titulo, descricao, categoria, status)
                VALUES (?, ?, ?, ?, 'Novo')
                RETURNING id
                """,
                (aluno["id"], titulo, descricao, categoria),
            ).fetchone()[0]
            if captura is not None:
                store_image(conn, REPORTES_CAPTURA, reporte_id, captura)
            conn.commit()
            flash("Reporte registrado para acompanhamento.", "success")
            return redirect(_aluno_url("aluno_reportar"))

    return render_template(
        "aluno_reportar.html",
        aluno=aluno,
        form_data=form_data,
        categoria_options=categoria_options,
        reportes=_aluno_reportes(conn, aluno["id"]),
    )


@bp_aluno.route("/aluno/requisicoes")
@aluno_required
def aluno_minhas_requisicoes():
    """Mesma lógica original, apenas movida de main.py para o blueprint."""
    page, per_page, offset = get_pagination(default_per_page=20)
    conn = get_db_connection()
    user_id = session.get("user_id")
    arow = conn.execute("SELECT id FROM alunos WHERE usuario_id = ?", (user_id,)).fetchone()
    if not arow:
        flash("Aluno não encontrado.", "error")
        return redirect(_aluno_url("aluno_dashboard"))
    aluno_id = arow["id"]

    q = (request.args.get("q") or "").strip()
    status_filters = [value for value in get_multi_query_values("status") if value]
    tipo_filters = [value for value in get_multi_query_values("tipo") if value]
    grupo_filters = [value for value in get_multi_query_values("grupo") if value]
    atividade_filters = [value for value in get_multi_query_values("atividade") if value]
    processamento_filters = {
        value.strip().lower()
        for value in get_multi_query_values("processamento")
        if value.strip().lower() in {"com_data", "sem_data"}
    }
    data_evento_min, data_evento_max = get_date_range_query("data_evento")
    data_processamento_min, data_processamento_max = get_date_range_query("data_processamento")
    horas_solicitadas_min, horas_solicitadas_max = get_number_range_query("horas_solicitadas", caster=float)
    horas_deferidas_min, horas_deferidas_max = get_number_range_query("horas_deferidas", caster=float)
    sort = (request.args.get("sort") or "").strip().lower()
    dir_ = (request.args.get("dir") or "desc").strip().lower()
    dir_sql = "DESC" if dir_ == "desc" else "ASC"

    select_cols = (
        "SELECT r.id, r.aluno_id, r.data_evento, r.data_processamento, r.horas_solicitadas, r.horas_deferidas, r.status, r.observacao, "
        "r.atividade_versao_id, r.regra_snapshot_json, "
        "av.numero_versao AS av_numero_versao, "
        "av.eixo AS av_eixo, av.grupo AS av_grupo "
    )
    base_from = (
        "FROM requisicoes r "
        "JOIN atividade_versao av ON av.id = r.atividade_versao_id "
        "WHERE r.aluno_id = ?"
    )
    params: list[Any] = [aluno_id]
    where_parts: list[str] = []
    if status_filters:
        # The options are the labels users see (UI-B40): Indeferida also
        # selects the closed requests shown under it.
        stored_statuses = list(dict.fromkeys(
            stored for value in status_filters for stored in request_statuses_shown_as(value)
        ))
        placeholders = ", ".join("?" for _ in stored_statuses)
        where_parts.append(f"COALESCE(r.status, '') IN ({placeholders})")
        params.extend(stored_statuses)
    if data_evento_min:
        where_parts.append(date_compare(conn, "r.data_evento", ">="))
        params.append(data_evento_min)
    if data_evento_max:
        where_parts.append(date_compare(conn, "r.data_evento", "<="))
        params.append(data_evento_max)
    if data_processamento_min:
        where_parts.append(date_compare(conn, "r.data_processamento", ">="))
        params.append(data_processamento_min)
    if data_processamento_max:
        where_parts.append(date_compare(conn, "r.data_processamento", "<="))
        params.append(data_processamento_max)
    if horas_solicitadas_min is not None:
        where_parts.append("COALESCE(r.horas_solicitadas, 0) >= ?")
        params.append(horas_solicitadas_min)
    if horas_solicitadas_max is not None:
        where_parts.append("COALESCE(r.horas_solicitadas, 0) <= ?")
        params.append(horas_solicitadas_max)
    if horas_deferidas_min is not None:
        where_parts.append("COALESCE(r.horas_deferidas, 0) >= ?")
        params.append(horas_deferidas_min)
    if horas_deferidas_max is not None:
        where_parts.append("COALESCE(r.horas_deferidas, 0) <= ?")
        params.append(horas_deferidas_max)
    if processamento_filters:
        processamento_clauses = []
        if "com_data" in processamento_filters:
            processamento_clauses.append("(r.data_processamento IS NOT NULL AND TRIM(r.data_processamento) <> '')")
        if "sem_data" in processamento_filters:
            processamento_clauses.append("(r.data_processamento IS NULL OR TRIM(r.data_processamento) = '')")
        if processamento_clauses:
            where_parts.append("(" + " OR ".join(processamento_clauses) + ")")

    where_sql = ""
    if where_parts:
        where_sql = " AND " + " AND ".join(where_parts)

    sort_map = {
        "data_evento": "r.data_evento",
        "horas_solicitadas": "r.horas_solicitadas",
        "horas_deferidas": "COALESCE(r.horas_deferidas, r.horas_solicitadas)",
        "status": "r.status",
        "processado_em": "r.data_processamento",
    }
    historical_sort_fields = {
        "tipo_atividade": "tipo_atividade",
        "grupo": "grupo",
        "atividade_nome": "nome",
    }
    order_col = sort_map.get(sort, "r.data_evento")
    query = select_cols + base_from + where_sql + f" ORDER BY {order_col} {dir_sql}, r.id DESC"
    rows = conn.execute(query, params).fetchall()
    selected_rows = filter_historical_request_rows(
        rows,
        conn=conn,
        tipo_filters=tipo_filters,
        grupo_filters=grupo_filters,
        atividade_filters=atividade_filters,
        query=q,
    )
    historical_sort = historical_sort_fields.get(sort)
    if historical_sort:
        selected_rows.sort(
            key=lambda item: ptbr_text_sort_key(getattr(item[1], historical_sort)),
            reverse=dir_sql == "DESC",
        )
    total = len(selected_rows)
    apply_limit = wants_pagination()
    if apply_limit:
        selected_rows = selected_rows[offset : offset + per_page]

    return_days = get_return_response_days(conn)
    requisicoes = []
    for r, history in selected_rows:
        versao_row = None
        if r["av_numero_versao"] is not None:
            versao_row = {
                "numero_versao": r["av_numero_versao"],
                "eixo": r["av_eixo"],
                "grupo": r["av_grupo"],
            }
        snapshot_display = _build_aluno_requisicao_snapshot_display(
            atividade_versao_id=r["atividade_versao_id"],
            regra_snapshot_json=r["regra_snapshot_json"],
            versao_row=versao_row,
        )
        requisicoes.append(
            {
                "id": r["id"],
                "data_evento": r["data_evento"],
                "data_processamento": r["data_processamento"],
                "horas_solicitadas": r["horas_solicitadas"],
                "horas_deferidas": r["horas_deferidas"],
                "status": r["status"],
                "observacao": r["observacao"],
                "atividade_nome": history.nome,
                "atividade_versao_numero": r["av_numero_versao"],
                "tipo_atividade": history.tipo_atividade,
                "grupo": history.grupo,
                "snapshot": snapshot_display,
                "can_edit": can_student_edit_requisition(
                    r["status"], r["data_processamento"], return_days=return_days
                ),
                "can_delete": can_student_delete_requisition(
                    r["status"], r["data_processamento"], return_days=return_days
                ),
            }
        )

    filter_rows = conn.execute(
        """
        SELECT r.* FROM requisicoes r
         WHERE r.aluno_id = ?
        """,
        (aluno_id,),
    ).fetchall()

    filter_history = [read_request_presentation(row, conn=conn) for row in filter_rows]
    tipos_disponiveis = sorted({row.tipo_atividade for row in filter_history if row.tipo_atividade}, key=ptbr_text_sort_key)
    grupos_disponiveis = sorted({row.grupo for row in filter_history if row.grupo}, key=ptbr_text_sort_key)
    atividades_disponiveis = sorted({row.nome for row in filter_history if row.nome}, key=ptbr_text_sort_key)
    status_order = ["Pendente", "Deferida", "Deferida Parcialmente", "Indeferida", "Devolvida"]
    status_disponiveis = sorted(
        {status_label(DOMAIN_REQUISICAO, row.status) for row in filter_history if row.status},
        key=lambda value: status_order.index(value) if value in status_order else 999,
    )

    filter_schema = [
        {
            "param": "data_evento",
            "label": "Solicitado em",
            "type": "date_range",
            "min_label": "De",
            "max_label": "Até",
        },
        {
            "param": "data_processamento",
            "label": "Processado em",
            "type": "date_range",
            "min_label": "De",
            "max_label": "Até",
        },
        {
            "param": "horas_solicitadas",
            "label": "Horas solicitadas",
            "type": "number_range",
            "min_label": "Mín",
            "max_label": "Máx",
            "step": "0.01",
        },
        {
            "param": "horas_deferidas",
            "label": "Horas deferidas",
            "type": "number_range",
            "min_label": "Mín",
            "max_label": "Máx",
            "step": "0.01",
        },
        {
            "param": "processamento",
            "label": "Estado do processamento",
            "type": "multi_select",
            "values": [
                {"value": "com_data", "label": "Com processamento"},
                {"value": "sem_data", "label": "Sem processamento"},
            ],
        },
    ]
    if tipos_disponiveis:
        filter_schema.append(
            {
                "param": "tipo",
                "label": "Tipo",
                "type": "multi_select",
                "values": [{"value": value, "label": value} for value in tipos_disponiveis],
            }
        )
    if grupos_disponiveis:
        filter_schema.append(
            {
                "param": "grupo",
                "label": "Grupo",
                "type": "multi_select",
                "values": [{"value": value, "label": value} for value in grupos_disponiveis],
            }
        )
    if atividades_disponiveis:
        filter_schema.append(
            {
                "param": "atividade",
                "label": "Atividade",
                "type": "multi_select",
                "values": [{"value": value, "label": value} for value in atividades_disponiveis],
            }
        )
    if status_disponiveis:
        filter_schema.append(
            {
                "param": "status",
                "label": "Status",
                "type": "multi_select",
                "values": [{"value": value, "label": value} for value in status_disponiveis],
            }
        )

    total_pages = (total + per_page - 1) // per_page if apply_limit and per_page else 1
    return render_template(
        "aluno_minhas_requisicoes.html",
        requisicoes=requisicoes,
        filter_schema=filter_schema,
        page=page,
        per_page=per_page,
        total=total,
        total_pages=total_pages,
    )


def _submitted_request_init(form, *, keep_activity: bool = True) -> dict[str, Any]:
    """UI-B27: the redisplayable values of a rejected Nova requisição POST.

    Only what the student typed or chose goes back into the same form (the
    template escapes it; its JSON prefill uses tojson): nothing server-derived,
    a date only in ISO form, the activity only as an id -- and not at all when
    the matrix check refused it. Browsers never let a page restore local file
    selections, so the comprovantes list starts empty again.
    """
    tipo = (form.get("tipo_atividade") or "").strip()
    grupo = (form.get("grupo") or "").strip()
    versao_raw = (form.get("atividade_versao_id") or "").strip()
    data_evento = (form.get("data_evento") or "").strip()
    return {
        "tipo_atividade": tipo if tipo in (AAC_ACTIVITY_TYPE, EXT_ACTIVITY_TYPE) else None,
        "grupo": grupo,
        "grupo_num": _grupo_key(grupo),
        "atividade_versao_id": int(versao_raw) if keep_activity and versao_raw.isdigit() else None,
        "nome_evento": form.get("nome_evento") or "",
        "horas_solicitadas": (form.get("horas_solicitadas") or "").strip(),
        "data_evento": data_evento if re.fullmatch(r"\d{4}-\d{2}-\d{2}", data_evento) else "",
        "observacao": form.get("observacao") or "",
    }


def _snapshot_rule(snapshot_json, versao_id):
    """The frozen rule of a request snapshot, or ``None`` when it is not valid."""
    read = read_requisicao_snapshot_for_processing(
        {"regra_snapshot_json": snapshot_json, "atividade_versao_id": versao_id}
    )
    if read.authority is not SnapshotProcessingAuthority.VALID_AUTHORITATIVE_SNAPSHOT:
        return None
    return read.rule


def _student_limit_assessment(conn, *, aluno_id, rule, data_evento, horas, request_id=None):
    """UI-B51: the over-limit figures of a student's request (``None``: nothing to assess).

    The preflight and the POST handlers call this one function with the same
    typed values, so a confirmation made in the dialog matches the POST unless
    the figures changed in between (another request approved meanwhile, other
    hours, date or activity): then the POST refuses it as stale. A request is
    only Pendente after this -- the administrator's approval is assessed again,
    under the student lock (admin_processar_requisicao).
    """
    if rule is None or (rule.limite_semestre is None and rule.limite_total is None):
        return None
    try:
        history = list_approved_request_history(conn, aluno_id=aluno_id)
    except HistoricalRequestAuthorityError:
        # Nothing is asked here; the administrator's approval stays
        # fail-closed on the same history (admin_processar_requisicao).
        current_app.logger.warning(
            "UI-B51: approved history unreadable for aluno %s; limit not assessed", aluno_id
        )
        return None
    return assess_request_hours(
        history,
        rule,
        data_evento=data_evento,
        horas_solicitadas=horas,
        horas_propostas=horas,
        exclude_request_id=request_id,
        identity=request_id if request_id is not None else f"nova:{aluno_id}",
    )


def _limit_date_unreadable(assessment) -> bool:
    """A semester limit applies but the event date gives no semester to count in."""
    return assessment is not None and assessment.semester_unknown


def _limit_confirmation_refused(assessment) -> dict[str, Any] | None:
    """The dialog payload when the POST lacks a matching confirmation, else ``None``."""
    posted = request.form.get(CONFIRMATION_FIELD)
    if assessment is None or not needs_confirmation(assessment, posted):
        return None
    return {**assessment.as_dict(), "stale": bool(str(posted or "").strip())}


@bp_aluno.route("/aluno/requisicoes/limites", methods=["POST"])
@aluno_required
def aluno_limites_requisicao():
    """UI-B51 preflight: would these typed values go past the activity's limits?

    JSON in: ``atividade_versao_id``, ``data_evento``, ``horas_solicitadas`` and,
    editing, the student's own ``requisicao_id``. JSON out: the assessment
    (``exceeded``, ``lines``, ``fingerprint``). Reads only; nothing is stored.
    The POST handlers assess again and refuse a missing or stale confirmation.
    """
    conn = get_db_connection()
    usuario_id = session["user_id"]
    payload = request.get_json(silent=True) or {}
    arow = conn.execute("SELECT id FROM alunos WHERE usuario_id = ?", (usuario_id,)).fetchone()
    if not arow:
        return jsonify({"ok": False}), 404
    if not isinstance(payload, dict):
        return jsonify({"ok": False}), 422
    aluno_id = arow["id"]
    versao_id = _optional_int(payload.get("atividade_versao_id"))
    request_id = _optional_int(payload.get("requisicao_id"))
    stored = None
    if request_id is not None:
        stored = conn.execute(
            "SELECT id, atividade_versao_id, regra_snapshot_json, data_evento FROM requisicoes"
            " WHERE id = ? AND aluno_id = ?",
            (request_id, aluno_id),
        ).fetchone()
        if stored is None:
            return jsonify({"ok": False}), 404
    horas = requested_hours(payload.get("horas_solicitadas"))
    if versao_id is None or horas is None or not _is_activity_allowed_for_usuario(
        conn, usuario_id, versao_id,
        current_activity_id=stored["atividade_versao_id"] if stored is not None else None,
    ):
        return jsonify({"ok": False}), 422
    if stored is not None and versao_id == stored["atividade_versao_id"]:
        rule = _snapshot_rule(stored["regra_snapshot_json"], stored["atividade_versao_id"])
    else:
        try:
            prepared = prepare_versioned_requisicao_snapshot(
                conn, flow_origin="aluno_create", aluno_id=aluno_id, atividade_versao_id=versao_id
            )
        except RequisicaoSnapshotError:
            return jsonify({"ok": False}), 422
        rule = _snapshot_rule(prepared.snapshot_json, prepared.atividade_versao_id)
    # The date the POST will assess: a new request's as typed; an edit's as
    # it will be saved (an unreadable one keeps the stored date).
    if stored is not None:
        data_evento = _parse_edit_date(payload.get("data_evento")) or stored["data_evento"]
    else:
        data_evento = payload.get("data_evento")
    assessment = _student_limit_assessment(
        conn,
        aluno_id=aluno_id,
        rule=rule,
        data_evento=data_evento,
        horas=horas,
        request_id=request_id,
    )
    if assessment is None:
        return jsonify({"ok": True, "exceeded": False, "lines": [], "fingerprint": ""})
    return jsonify({"ok": True, **assessment.as_dict()})


@bp_aluno.route("/aluno/nova-requisicao", methods=["GET", "POST"])
@bp_aluno.route("/aluno/nova_requisicao", methods=["GET", "POST"])
@aluno_required
def aluno_nova_requisicao():
    conn = get_db_connection()
    # UI-B28: the page lists every activity of the student's matrix -- both
    # types -- and its Tipo select filters them client-side. ?tipo= (which
    # nothing links to) only preselects the Tipo; it used to drop every
    # Extensão activity from the page, so none could ever be requested.
    tipo_param = request.args.get("tipo", AAC_ACTIVITY_TYPE)
    tipo_inicial = tipo_param if tipo_param in (AAC_ACTIVITY_TYPE, EXT_ACTIVITY_TYPE) else AAC_ACTIVITY_TYPE
    usuario_id = session["user_id"]
    aluno_scope, _, atividades = _list_atividades_for_usuario(conn, usuario_id, "Todas")
    if not aluno_scope:
        flash("Dados do aluno não encontrados.", "error")
        return redirect(url_for("login"))

    response_status = 200
    if request.method == "POST":
        aluno_id = aluno_scope["aluno_id"]

        versao_id_raw = (request.form.get("atividade_versao_id") or "").strip()
        versao_id = int(versao_id_raw) if versao_id_raw.isdigit() else None
        nome_evento = request.form.get("nome_evento")
        data_evento = request.form["data_evento"]
        horas_solicitadas = requested_hours(request.form.get("horas_solicitadas"))
        observacao = request.form.get("observacao")
        if horas_solicitadas is None:
            flash("Informe um valor válido para horas solicitadas.", "error")
            return render_template(
                "aluno_nova_requisicao.html",
                atividades=atividades,
                tipo_atual=tipo_inicial,
                init=_submitted_request_init(request.form),
                comprovantes_operation_id=new_comprovante_operation_id(),
                comprovantes_submission_id=documents.issue_submission(session, usuario_id),
            ), 422
        # The activity is the type authority. A submitted Tipo that contradicts
        # it (a crafted cross-type POST) is refused like a missing activity.
        tipo_enviado = (request.form.get("tipo_atividade") or "").strip()
        tipo_da_atividade = next(
            (atividade["tipo_atividade"] for atividade in atividades if atividade["id"] == versao_id),
            None,
        )
        tipo_divergente = bool(tipo_enviado and tipo_da_atividade and tipo_enviado != tipo_da_atividade)

        if not versao_id or tipo_divergente:
            flash("Selecione uma atividade válida.", "error")
            return render_template(
                "aluno_nova_requisicao.html",
                atividades=atividades,
                tipo_atual=tipo_inicial,
                init=_submitted_request_init(request.form, keep_activity=not tipo_divergente),
                comprovantes_operation_id=new_comprovante_operation_id(),
                comprovantes_submission_id=documents.issue_submission(session, usuario_id),
            )
        if not _is_activity_allowed_for_usuario(conn, usuario_id, versao_id):
            flash("A atividade selecionada não está disponível para a matriz da sua turma.", "error")
            return render_template(
                "aluno_nova_requisicao.html",
                atividades=atividades,
                tipo_atual=tipo_inicial,
                init=_submitted_request_init(request.form, keep_activity=False),
                comprovantes_operation_id=new_comprovante_operation_id(),
                comprovantes_submission_id=documents.issue_submission(session, usuario_id),
            )

        # STORAGE S3-A: request documents never travel through the application.
        # They were uploaded straight to canonical storage and verified; the
        # form carries only the submission id and the verified intent ids.
        if documents.has_file_parts(request.files):
            # Refused before anything is stored (415: file bytes are not an
            # accepted media type here); the form comes back with the typed
            # values (UI-B27), never with a pretended attachment.
            flash(DIRECT_UPLOAD_REQUIRED_MESSAGE, "error")
            return render_template(
                "aluno_nova_requisicao.html",
                atividades=atividades,
                tipo_atual=tipo_inicial,
                init=_submitted_request_init(request.form),
                comprovantes_operation_id=new_comprovante_operation_id(),
                comprovantes_submission_id=documents.issue_submission(session, usuario_id),
            ), 415
        intent_ids = documents.submitted_intent_ids(request.form)
        submission_id = (request.form.get(documents.SUBMISSION_FIELD) or "").strip()
        data_solicitacao = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            if intent_ids:
                replayed_request_id = documents.find_completed_submission(
                    conn, actor_user_id=int(usuario_id), intent_ids=intent_ids
                )
                if replayed_request_id is not None:
                    flash("Requisição enviada com sucesso.", "success")
                    return redirect(_aluno_url("aluno_dashboard"))
                if not documents.submission_is_live(session, submission_id, int(usuario_id)):
                    raise documents.RequestDocumentError(
                        "SUBMISSION_INVALID", DIRECT_UPLOAD_REQUIRED_MESSAGE, 403
                    )
            prepared_snapshot = prepare_versioned_requisicao_snapshot(
                conn,
                flow_origin="aluno_create",
                aluno_id=aluno_id,
                atividade_versao_id=versao_id,
            )
            # UI-B51: past a limit, only with the confirmation of these figures.
            limit_assessment = _student_limit_assessment(
                conn,
                aluno_id=aluno_id,
                rule=_snapshot_rule(prepared_snapshot.snapshot_json, prepared_snapshot.atividade_versao_id),
                data_evento=data_evento,
                horas=horas_solicitadas,
            )
            if _limit_date_unreadable(limit_assessment):
                flash("Informe uma data válida para o evento.", "error")
                return render_template(
                    "aluno_nova_requisicao.html",
                    atividades=atividades,
                    tipo_atual=tipo_inicial,
                    init=_submitted_request_init(request.form),
                    comprovantes_operation_id=new_comprovante_operation_id(),
                    comprovantes_submission_id=documents.issue_submission(session, usuario_id),
                ), 422
            limit_confirmation = _limit_confirmation_refused(limit_assessment)
            if limit_confirmation is not None:
                return render_template(
                    "aluno_nova_requisicao.html",
                    atividades=atividades,
                    tipo_atual=tipo_inicial,
                    init=_submitted_request_init(request.form),
                    comprovantes_operation_id=new_comprovante_operation_id(),
                    comprovantes_submission_id=documents.issue_submission(session, usuario_id),
                    limit_confirmation=limit_confirmation,
                ), 409
            turma_snapshot = capture_student_turma_snapshot(conn, aluno_id)
            # One transaction: the request row and every canonical attachment.
            with write_transaction(conn):
                req_id = conn.execute(
                    """
                INSERT INTO requisicoes
                (aluno_id, atividade_versao_id, data_solicitacao, data_evento,
                 horas_solicitadas, nome_evento, status, observacao,
                 regra_snapshot_json, turma_id_snapshot, turma_codigo_snapshot)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                RETURNING id
                """,
                (
                    aluno_id,
                    prepared_snapshot.atividade_versao_id,
                    data_solicitacao,
                    data_evento,
                    horas_solicitadas,
                    nome_evento,
                    "Pendente",
                    observacao,
                    prepared_snapshot.snapshot_json,
                    turma_snapshot.turma_id,
                    turma_snapshot.turma_codigo,
                ),
                ).fetchone()[0]
                documents.attach_request_documents(
                    conn,
                    actor_user_id=int(usuario_id),
                    request_id=int(req_id),
                    submission_id=submission_id,
                    intent_ids=intent_ids,
                    create=True,
                )
            flash("Requisição enviada com sucesso.", "success")
            return redirect(_aluno_url("aluno_dashboard"))
        except RequisicaoSnapshotError as exc:
            try:
                conn.rollback()
            except Exception:
                current_app.logger.exception("Falha ao reverter requisição do aluno")
            flash(exc.user_message, "error")
        except (ComprovanteError, documents.RequestDocumentError) as exc:
            try:
                conn.rollback()
            except Exception:
                current_app.logger.exception("Falha ao reverter requisição com comprovantes")
            # A refused canonical submission re-renders the form with its own status.
            response_status = getattr(exc, "status", 200)
            flash(exc.user_message, "error")
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:
                current_app.logger.exception("Falha ao reverter requisição do aluno")
            flash("Erro ao enviar requisição.", "error")
            current_app.logger.exception("Erro ao enviar requisição")

    return render_template(
        "aluno_nova_requisicao.html",
        atividades=atividades,
        tipo_atual=tipo_inicial,
        init=_submitted_request_init(request.form) if request.method == "POST" else None,
        comprovantes_operation_id=new_comprovante_operation_id(),
        comprovantes_submission_id=documents.issue_submission(session, usuario_id),
    ), response_status


def _flash_edit_closed() -> None:
    flash(
        "Esta requisição não pode ser editada: a edição só é permitida enquanto "
        "ela está pendente ou devolvida para retificação, dentro do prazo.",
        "error",
    )


def _flash_classification_changed() -> None:
    flash(
        "A atividade desta requisição foi alterada enquanto o formulário estava aberto. "
        "Confira a atividade registrada e salve novamente.",
        "error",
    )


def _request_anexos(conn, req_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT id,label,filename,original_filename,criado_em,provider
             FROM requisicao_arquivos
            WHERE requisicao_id=? AND storage_status IN ('active','legacy_active')
         ORDER BY id""",
        (req_id,),
    ).fetchall()
    return [dict(item) for item in rows]


def _rectification_note(status, data_processamento, observacao, return_days: int):
    janela = open_return_window(status, data_processamento, return_days)
    if janela is None:
        return None
    return {
        "motivo": observacao or "",
        "prazo": janela.deadline.strftime("%d/%m/%Y às %H:%M") if janela.deadline else None,
    }


def _render_request_form(
    conn,
    *,
    user_id: int,
    req_id: int,
    stored_version_id: int,
    init: dict[str, Any],
    readonly: bool,
    retificacao,
    anexos,
    status: int = 200,
    limit_confirmation: dict[str, Any] | None = None,
):
    """The request form in edit or read-only mode.

    Editing lists every activity of the student's effective Matrix -- both
    types, filtered client-side like Nova requisição -- so the classification
    can be corrected (``app.request_reclassification``); the stored activity
    is always listed, even when the Matrix no longer offers it.  The form
    carries the classification it was filled with, so a correction made
    meanwhile by someone else is never silently undone.
    """
    _, _, atividades = _list_atividades_for_usuario(
        conn, user_id, "Todas", include_activity_id=stored_version_id
    )
    chosen = next(
        (item for item in atividades if item["id"] == init.get("atividade_versao_id")), None
    )
    if chosen is not None and not readonly:
        # The activity is the type and group authority: the selects are
        # prefilled from the very option the form will show selected.
        init = {
            **init,
            "tipo_atividade": chosen["tipo_atividade"],
            "grupo": str(chosen.get("grupo") or ""),
            "grupo_num": _grupo_key(chosen.get("grupo")),
        }
    return render_template(
        "aluno_nova_requisicao.html",
        atividades=atividades,
        tipo_atual=init.get("tipo_atividade") or AAC_ACTIVITY_TYPE,
        mode=("view_readonly" if readonly else "edit"),
        init=init,
        anexos=anexos,
        retificacao=(None if readonly else retificacao),
        atividade_versao_id_registrada=(None if readonly else stored_version_id),
        comprovantes_operation_id=new_comprovante_operation_id(),
        comprovantes_submission_id=documents.issue_submission(session, user_id),
        requisicao_id=(None if readonly else req_id),
        limit_confirmation=(None if readonly else limit_confirmation),
    ), status


def _parse_edit_date(value) -> str | None:
    if not value:
        return None
    s = str(value).strip()
    if "/" in s:
        parts = s.split("/")
        if len(parts) >= 3:
            try:
                return f"{parts[2]}-{int(parts[1]):02d}-{int(parts[0]):02d}"
            except Exception:
                return None
        return None
    if "-" in s:
        return s.split(" ")[0][:10]
    return None


def _optional_int(value) -> int | None:
    raw = str(value or "").strip()
    return int(raw) if raw.isdigit() else None


@bp_aluno.route("/aluno/requisicoes/<int:req_id>", methods=["GET", "POST"])
@aluno_required
def aluno_requisicao_detalhe(req_id: int):
    conn = get_db_connection()
    user_id = session.get("user_id")
    arow = conn.execute("SELECT id FROM alunos WHERE usuario_id = ?", (user_id,)).fetchone()
    if not arow:
        flash("Aluno não encontrado.", "error")
        return redirect(_aluno_url("aluno_dashboard"))
    aluno_id = arow["id"]

    return_days = get_return_response_days(conn)
    delete_flag = (request.args.get("delete") or "").strip() == "1"
    if request.method == "POST" and delete_flag:
        row = conn.execute(
            "SELECT id, status, data_processamento FROM requisicoes WHERE id=? AND aluno_id=?",
            (req_id, aluno_id),
        ).fetchone()
        if not row:
            flash("Requisição não encontrada ou não pertence ao aluno.", "error")
            return redirect(_aluno_url("aluno_minhas_requisicoes"))
        if not can_student_delete_requisition(
            row["status"], row["data_processamento"], return_days=return_days
        ):
            flash("Essa requisição não pode ser excluída. Apenas visualização disponível.", "error")
            return redirect(_aluno_url("aluno_requisicao_detalhe", req_id=req_id, view=1))

        try:
            delete_request_with_comprovantes(
                conn, request_id=req_id, actor_user_id=int(session["user_id"])
            )
        except ComprovanteError as exc:
            flash(exc.user_message, "error")
            return redirect(_aluno_url("aluno_minhas_requisicoes"))
        flash("Requisição excluída.", "success")
        return redirect(_aluno_url("aluno_minhas_requisicoes"))

    if request.method == "POST" and not delete_flag:
        return _save_student_request_edit(conn, req_id=req_id, aluno_id=aluno_id, return_days=return_days)

    row = conn.execute(
        """
        SELECT r.*,
               av.numero_versao AS av_numero_versao,
               av.eixo AS av_eixo,
               av.grupo AS av_grupo
          FROM requisicoes r
          JOIN atividade_versao av ON av.id = r.atividade_versao_id
         WHERE r.id = ? AND r.aluno_id = ?
        """,
        (req_id, aluno_id),
    ).fetchone()
    if not row:
        flash("Requisição não encontrada.", "error")
        return redirect(_aluno_url("aluno_minhas_requisicoes"))

    versao_row = None
    if row["av_numero_versao"] is not None:
        versao_row = {
            "numero_versao": row["av_numero_versao"],
            "eixo": row["av_eixo"],
            "grupo": row["av_grupo"],
        }
    snapshot_display = _build_aluno_requisicao_snapshot_display(
        atividade_versao_id=row["atividade_versao_id"] if "atividade_versao_id" in row.keys() else None,
        regra_snapshot_json=row["regra_snapshot_json"] if "regra_snapshot_json" in row.keys() else None,
        versao_row=versao_row,
    )
    history = read_request_presentation(row, conn=conn)

    detalhe = {
        "id": row["id"],
        "atividade_nome": history.nome,
        "tipo_atividade": history.tipo_atividade,
        "grupo": history.grupo,
        "data_evento": row["data_evento"],
        "data_solicitacao": row["data_solicitacao"],
        "status": row["status"],
        "horas_solicitadas": row["horas_solicitadas"],
        "horas_deferidas": row["horas_deferidas"],
        "observacao": row["observacao"],
        "data_processamento": row["data_processamento"],
        "nome_evento": row["nome_evento"] if "nome_evento" in row.keys() else None,
        "snapshot": snapshot_display,
    }
    anexos = _request_anexos(conn, req_id)

    edit_flag = (request.args.get("edit") or "").strip().lower() in {"1", "true", "yes", "y"}
    view_flag = (request.args.get("view") or "").strip().lower() in {"1", "true", "yes", "y"}
    # The edit form is offered only where the POST would accept it.
    if edit_flag and not view_flag and not can_student_edit_requisition(
        row["status"], row["data_processamento"], return_days=return_days
    ):
        _flash_edit_closed()
        return redirect(_aluno_url("aluno_requisicao_detalhe", req_id=req_id, view=1))
    retificacao = _rectification_note(
        row["status"], row["data_processamento"], row["observacao"], return_days
    )
    if edit_flag or view_flag:
        data_iso10 = _parse_edit_date(detalhe["data_evento"]) or ""
        init = {
            "tipo_atividade": detalhe["tipo_atividade"],
            "grupo": detalhe["grupo"],
            "grupo_num": _grupo_key(detalhe["grupo"]),
            "atividade_versao_id": row["atividade_versao_id"],
            "nome_evento": row["nome_evento"],
            "horas_solicitadas": detalhe["horas_solicitadas"],
            "data_evento": data_iso10,
            # Rectifying, the field is the student's reply: the stored text is
            # the administrator's reason, shown above the form and kept on save.
            "observacao": "" if retificacao and not view_flag else detalhe["observacao"],
        }
        return _render_request_form(
            conn,
            user_id=user_id,
            req_id=req_id,
            stored_version_id=row["atividade_versao_id"],
            init=init,
            readonly=view_flag,
            retificacao=retificacao,
            anexos=anexos,
        )

    return render_template(
        "aluno_requisicao_detalhe.html",
        r=detalhe,
        retificacao=retificacao,
        anexos=anexos,
        comprovantes_operation_id=new_comprovante_operation_id(),
        comprovantes_submission_id=documents.issue_submission(session, user_id),
    )


def _save_student_request_edit(conn, *, req_id: int, aluno_id: int, return_days: int):
    """POST of the edit form: fields, classification and documents in one transaction.

    A correctable refusal renders the same form again with what the student
    entered and the reason; a request that is no longer editable goes to its
    read-only view; success returns to Minhas requisições.
    """
    user_id = int(session["user_id"])
    rec = conn.execute(
        "SELECT id, status, data_processamento, observacao, atividade_versao_id, regra_snapshot_json, "
        "data_evento, horas_solicitadas "
        "FROM requisicoes WHERE id=? AND aluno_id=?",
        (req_id, aluno_id),
    ).fetchone()
    if not rec:
        flash("Requisição não encontrada.", "error")
        return redirect(_aluno_url("aluno_minhas_requisicoes"))
    if not can_student_edit_requisition(
        rec["status"], rec["data_processamento"], return_days=return_days
    ):
        _flash_edit_closed()
        return redirect(_aluno_url("aluno_requisicao_detalhe", req_id=req_id, view=1))

    def form_again(*, activity: str = "submitted", status: int = 200, stored=rec, limit_confirmation=None):
        """The form again with what was entered; ``activity`` picks the selection.

        ``submitted`` keeps the student's choice, ``stored`` shows the
        classification currently stored (someone else changed it), ``none``
        asks for a new choice (the submitted one was refused).
        """
        init = _submitted_request_init(request.form, keep_activity=activity == "submitted")
        if activity == "stored":
            init["atividade_versao_id"] = stored["atividade_versao_id"]
        return _render_request_form(
            conn,
            user_id=user_id,
            req_id=req_id,
            stored_version_id=stored["atividade_versao_id"],
            init=init,
            readonly=False,
            retificacao=_rectification_note(
                stored["status"], stored["data_processamento"], stored["observacao"], return_days
            ),
            anexos=_request_anexos(conn, req_id),
            status=status,
            limit_confirmation=limit_confirmation,
        )

    horas_raw = request.form.get("horas_solicitadas")
    # An omitted (or empty) field keeps the stored hours; a submitted value
    # must be a finite number >= 0 (app.request_hours).
    horas_solicitadas = None
    if horas_raw not in (None, ""):
        horas_solicitadas = requested_hours(horas_raw)
        if horas_solicitadas is None:
            flash("Informe um valor válido para horas solicitadas.", "error")
            return form_again(status=422)
    # UI-C09 (student sibling): an omitted `observacao` keeps the stored
    # one; only a submitted field is written (submitted empty clears it).
    edit = StudentRequestEdit(
        nome_evento=request.form.get("nome_evento"),
        horas_solicitadas=horas_solicitadas,
        data_evento=_parse_edit_date(request.form.get("data_evento")),
        observacao=request.form.get("observacao") if "observacao" in request.form else None,
    )
    try:
        reclassification = prepare_reclassification(
            conn,
            request_row=rec,
            aluno_id=aluno_id,
            new_version_id=_optional_int(request.form.get("atividade_versao_id")),
            form_version_id=_optional_int(request.form.get("atividade_versao_id_registrada")),
            declared_tipo=request.form.get("tipo_atividade"),
            flow_origin="aluno_reclassify",
            actor_role="aluno",
            actor_user_id=user_id,
        )
    except ReclassificationRefused as exc:
        if exc.code == "STALE_FORM":
            _flash_classification_changed()
            return form_again(activity="stored")
        if exc.code == "NOT_RECLASSIFIABLE":
            _flash_edit_closed()
            return redirect(_aluno_url("aluno_requisicao_detalhe", req_id=req_id, view=1))
        flash("A atividade selecionada não está disponível para a matriz da sua turma.", "error")
        return form_again(activity="none")

    if documents.has_file_parts(request.files):
        flash(DIRECT_UPLOAD_REQUIRED_MESSAGE, "error")
        return form_again(status=415)
    # UI-B51: past a limit, only with the confirmation of these figures --
    # assessed by the rule the request will carry (a new activity's fresh
    # snapshot, else the frozen one), the hours and the date as they will be
    # saved (an unreadable date keeps the stored one: StudentRequestEdit).
    if reclassification is not None:
        edited_rule = _snapshot_rule(reclassification.snapshot_json, reclassification.to_version_id)
    else:
        edited_rule = _snapshot_rule(rec["regra_snapshot_json"], rec["atividade_versao_id"])
    limit_assessment = _student_limit_assessment(
        conn,
        aluno_id=aluno_id,
        rule=edited_rule,
        data_evento=edit.data_evento or rec["data_evento"],
        horas=horas_solicitadas if horas_solicitadas is not None else rec["horas_solicitadas"],
        request_id=int(req_id),
    )
    if _limit_date_unreadable(limit_assessment):
        flash("Informe uma data válida para o evento.", "error")
        return form_again(status=422)
    limit_confirmation = _limit_confirmation_refused(limit_assessment)
    if limit_confirmation is not None:
        return form_again(status=409, limit_confirmation=limit_confirmation)
    intent_ids = documents.submitted_intent_ids(request.form)
    submission_id = (request.form.get(documents.SUBMISSION_FIELD) or "").strip()
    # UI-B23: only explicitly submitted ids are removed -- an omitted list
    # keeps every stored comprovante. They are checked before any write and
    # removed only after the edit itself succeeded.
    remover_ids = request.form.getlist("remover_comprovantes")
    try:
        validate_comprovante_removal(conn, request_id=req_id, attachment_ids=remover_ids)
        if intent_ids and documents.find_completed_submission(
            conn, actor_user_id=user_id, intent_ids=intent_ids
        ) == int(req_id):
            intent_ids = []  # response-lost retry: these documents are attached already
        if intent_ids and not documents.submission_is_live(session, submission_id, user_id):
            raise documents.RequestDocumentError(
                "SUBMISSION_INVALID", DIRECT_UPLOAD_REQUIRED_MESSAGE, 403
            )
        # The classification (activity + fresh snapshot), the field update or
        # resubmission and every canonical attachment commit together.
        with write_transaction(conn):
            if reclassification is not None:
                apply_reclassification(conn, reclassification)
            resubmitted = save_student_request_edit(
                conn,
                request_id=req_id,
                aluno_id=aluno_id,
                status=rec["status"],
                data_processamento=rec["data_processamento"],
                stored_observacao=rec["observacao"],
                edit=edit,
            )
            documents.attach_request_documents(
                conn,
                actor_user_id=user_id,
                request_id=int(req_id),
                submission_id=submission_id,
                intent_ids=intent_ids,
                create=False,
            )
    except (StudentEditConflict, ReclassificationConflict):
        conn.rollback()
        current = conn.execute(
            "SELECT id, status, data_processamento, observacao, atividade_versao_id "
            "FROM requisicoes WHERE id=? AND aluno_id=?",
            (req_id, aluno_id),
        ).fetchone()
        if current is None or not can_student_edit_requisition(
            current["status"], current["data_processamento"], return_days=return_days
        ):
            _flash_edit_closed()
            return redirect(_aluno_url("aluno_requisicao_detalhe", req_id=req_id, view=1))
        if current["atividade_versao_id"] != rec["atividade_versao_id"]:
            _flash_classification_changed()
        else:
            flash(
                "Esta requisição foi alterada enquanto o formulário estava aberto. "
                "Reabra a requisição e confira os dados antes de salvar.",
                "error",
            )
        return form_again(activity="stored", stored=current)
    except (ComprovanteError, documents.RequestDocumentError) as exc:
        conn.rollback()
        flash(exc.user_message, "error")
        return form_again(status=getattr(exc, "status", 200))
    except Exception:
        conn.rollback()
        current_app.logger.exception("Falha ao atualizar requisição do aluno")
        flash("Falha ao atualizar requisição.", "error")
        return form_again()

    if reclassification is not None:
        log_reclassified(reclassification)
    if resubmitted:
        flash("Requisição reenviada para análise.", "success")
    else:
        flash("Requisição atualizada.", "success")
    # Removal runs after the committed edit: a failed LEGACY Drive removal
    # keeps those files and never undoes the edit above.
    try:
        remove_comprovantes(
            conn,
            request_id=req_id,
            attachment_ids=remover_ids,
            actor_user_id=user_id,
        )
    except ComprovanteError as exc:
        flash(exc.user_message, "error")
    return redirect(_aluno_url("aluno_minhas_requisicoes"))
