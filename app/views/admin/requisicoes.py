from __future__ import annotations

import logging
import math
import os
import traceback
import datetime

import openpyxl

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session, url_for

from app.activity_catalog import parse_documentos_json
from app.auth import admin_required
from app.comprovantes import (
    ComprovanteError,
    capture_student_turma_snapshot,
    delete_request_with_comprovantes,
    find_completed_request_retry,
    new_comprovante_operation_id,
    prepare_comprovante_batch,
    resolve_google_storage,
    upload_comprovantes,
)
from app.db import ensure_turmas_matriz_schema, get_db_connection, write_transaction
from app.request_limit_assessment import (
    CONFIRMATION_FIELD,
    ApprovalEventDateInvalid,
    ApprovalRequestChanged,
    LimitConfirmationRequired,
    assess_approval_under_lock,
)
from app.storage import request_documents as documents
from app.db_maintenance import (
    ensure_matriz_atividade_links_table,
    ensure_requisicao_arquivos_table,
)
from app.matrix_scope import (
    _matriz_option_label,
)
from app.request_email_dispatch import (
    build_plan,
    dispatch,
    summarize,
    unresolved_student_ids,
)
from app.request_email_render import PLACEHOLDER_HELP, pluralize
from app.request_email_notifications import (
    FINAL_DECISION_STATUSES,
    EmailFlagDismissalStale,
    dismiss_pending_events,
    failed_request_ids,
    pending_event_ids,
    pending_request_ids,
    record_final_decision_event,
    supersede_pending_event,
)
from app.request_reclassification import (
    ReclassificationConflict,
    ReclassificationRefused,
    apply_reclassification,
    log_reclassified,
    prepare_reclassification,
)
from app.requisitions import auto_indefer_devolvidas
from app.settings import get_return_response_days
from app.student_matrix import get_allowed_activity_version_ids_for_student
from app.sql_dialect import date_compare, human_text_order
from app.storage.contracts import StorageError
from app.text import normalize_header, ptbr_text_sort_key
from app.uploads import _allowed, save_upload
from app.versioning.request_history import (
    HistoricalRequestAuthorityError,
    filter_historical_request_rows,
    list_exact_matrix_activity_catalogue,
    read_request_activity_option,
    read_request_presentation,
)
from app.versioning.snapshots import (
    _build_admin_requisicao_snapshot_diagnostic,
    is_versioned_requisicao_snapshot_display_enabled,
    prepare_versioned_requisicao_snapshot,
    read_requisicao_snapshot_for_processing,
    RequisicaoSnapshotError,
    SnapshotProcessingAuthority,
)
from app.web.filters import append_conditions_sql, get_date_range_query, get_multi_query_values
from app.web.pagination import get_pagination, wants_pagination
from app.web.request import _is_ajax_request
from utils.messages import flash

from app.views.admin import LegacyRouteSpec, configure_legacy_routes


logger = logging.getLogger("main")
logger.setLevel(logging.INFO)


ALLOWED_EXCEL = {"xlsx"}


@admin_required
def admin_importar_requisicoes():
    if request.method == "POST":
        usar_padrao = "usar_arquivo_padrao" in request.form
        arquivo_selecionado = request.files.get("arquivo_excel")

        arquivo_path = None
        if usar_padrao:
            arquivo_path = os.path.join(current_app.config["UPLOAD_FOLDER"], "Acompanhamento de atividades complementares.xlsx")
            if not os.path.exists(arquivo_path):
                flash("Arquivo padrão não encontrado na pasta de uploads.", "error")
                return render_template("admin_importar_requisicoes.html")
        elif arquivo_selecionado and arquivo_selecionado.filename != "":
            if not _allowed(arquivo_selecionado.filename, ALLOWED_EXCEL):
                flash("Envie um arquivo .xlsx válido.", "error")
                return render_template("admin_importar_requisicoes.html")
            filename = save_upload(arquivo_selecionado, ALLOWED_EXCEL, prefix="import", subdir="imports")
            arquivo_path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
        else:
            flash("Nenhum arquivo selecionado.", "error")
            return render_template("admin_importar_requisicoes.html")

        try:
            logger.info(f"Iniciando importação do arquivo: {arquivo_path} usando openpyxl")
            workbook = openpyxl.load_workbook(arquivo_path, data_only=True)
            if "Requisições" not in workbook.sheetnames:
                flash("Aba 'Requisições' não encontrada na planilha.", "error")
                logger.error(f"Aba 'Requisições' não encontrada em {arquivo_path}")
                return render_template("admin_importar_requisicoes.html")

            sheet = workbook["Requisições"]
            logger.info(f"Planilha 'Requisições' lida. Total de linhas: {sheet.max_row}")

            conn = get_db_connection()
            sucesso_count = 0
            erro_count = 0
            erros_detalhes = []

            data_solicitacao_hoje = datetime.date.today().strftime("%Y-%m-%d")

            for row_index in range(3, sheet.max_row + 1):
                try:
                    nome_atividade_raw = sheet.cell(row=row_index, column=6).value
                    data_evento_raw = sheet.cell(row=row_index, column=8).value
                    horas_raw = sheet.cell(row=row_index, column=7).value
                    status_raw = sheet.cell(row=row_index, column=9).value

                    if nome_atividade_raw is None or data_evento_raw is None or horas_raw is None:
                        logger.warning(f"Linha {row_index}: dados essenciais ausentes, pulando.")
                        continue
                    if all(sheet.cell(row=row_index, column=c).value is None for c in range(1, sheet.max_column + 1)):
                        logger.info(f"Linha {row_index}: linha vazia, pulando.")
                        continue

                    matricula = str(sheet.cell(row=row_index, column=1).value or "").strip()
                    aluno = conn.execute("SELECT id FROM alunos WHERE matricula=?", (matricula,)).fetchone()
                    if not aluno:
                        raise ValueError("matrícula ausente ou não encontrada")
                    aluno_id = int(aluno["id"])
                    scope = _get_admin_requisicao_scope_for_aluno(conn, aluno_id)
                    if not scope or not scope["matriz_scope"]:
                        raise ValueError("aluno sem Matrix efetiva")
                    nome_atividade_norm = normalize_header(str(nome_atividade_raw))
                    matches = [item for item in scope["activities"] if normalize_header(str(item["nome"])) == nome_atividade_norm]
                    if len(matches) != 1:
                        logger.warning(f"Linha {row_index}: Atividade '{nome_atividade_raw}' não encontrada")
                        erro_count += 1
                        erros_detalhes.append(f"Linha {row_index}: Atividade '{nome_atividade_raw}' não encontrada")
                        continue

                    data_evento = "Indisponível"
                    if isinstance(data_evento_raw, datetime.datetime):
                        data_evento = data_evento_raw.strftime("%Y-%m-%d")
                    elif data_evento_raw is not None:
                        try:
                            if isinstance(data_evento_raw, (int, float)):
                                data_evento_dt = openpyxl.utils.datetime.from_excel(data_evento_raw)
                                data_evento = data_evento_dt.strftime("%Y-%m-%d")
                            else:
                                data_evento_dt = datetime.datetime.strptime(str(data_evento_raw).split()[0], '%Y-%m-%d')
                                data_evento = data_evento_dt.strftime("%Y-%m-%d")
                        except (ValueError, TypeError) as e_date:
                            logger.warning(f"Linha {row_index}: data inválida '{data_evento_raw}'. {e_date}")

                    horas_solicitadas = 0.0
                    horas_deferidas = None
                    if horas_raw is not None:
                        try:
                            horas_solicitadas = float(horas_raw)
                        except (ValueError, TypeError) as e_horas:
                            logger.warning(f"Linha {row_index}: horas inválidas '{horas_raw}'. {e_horas}")
                    else:
                        logger.warning(f"Linha {row_index}: horas ausentes, usando 0.0.")

                    status = "Pendente"
                    if status_raw is not None:
                        status_norm = normalize_header(str(status_raw))
                        if status_norm == "deferido":
                            status = "Deferida"
                            horas_deferidas = horas_solicitadas
                        elif status_norm == "deferido parcialmente":
                            status = "Deferida Parcialmente"
                            horas_deferidas = 0.0
                        elif status_norm == "indeferido":
                            status = "Indeferida"
                            horas_deferidas = 0.0

                    atividade_versao_id = int(matches[0]["atividade_versao_id"])
                    prepared = prepare_versioned_requisicao_snapshot(
                        conn, flow_origin="admin_import", aluno_id=aluno_id,
                        atividade_versao_id=atividade_versao_id,
                    )
                    turma_snapshot = capture_student_turma_snapshot(conn, aluno_id)
                    conn.execute("""
                        INSERT INTO requisicoes
                        (aluno_id, atividade_versao_id, data_solicitacao, data_evento,
                         horas_solicitadas, status, horas_deferidas, observacao,
                         regra_snapshot_json,turma_id_snapshot,turma_codigo_snapshot)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (aluno_id, prepared.atividade_versao_id, data_solicitacao_hoje,
                           data_evento, horas_solicitadas, status, horas_deferidas,
                           f"Importado da planilha linha {row_index}", prepared.snapshot_json,
                           turma_snapshot.turma_id,turma_snapshot.turma_codigo))
                    sucesso_count += 1

                except Exception as e:
                    logger.error(f"Erro ao processar linha {row_index}: {e}")
                    traceback.print_exc()
                    erro_count += 1
                    erros_detalhes.append(f"Linha {row_index}: Erro inesperado - {e}")

            conn.commit()
            logger.info(f"Importação concluída. Sucesso: {sucesso_count}, Erros/Pulados: {erro_count}")

            flash(f"{sucesso_count} requisições importadas com sucesso.", "success")
            if erro_count > 0:
                flash(f"{erro_count} linhas não puderam ser importadas ou foram puladas. Veja app.log para detalhes.", "warning")

            return redirect(url_for("admin_requisicoes"))

        except FileNotFoundError:
            logger.error(f"Arquivo não encontrado: {arquivo_path}")
            flash(f"Erro: Arquivo não encontrado em {arquivo_path}", "error")
            return render_template("admin_importar_requisicoes.html")
        except Exception as e:
            logger.error(f"Erro GERAL durante a importação: {e}")
            traceback.print_exc()
            flash(f"Ocorreu um erro grave durante a importação: {e}", "error")
            return render_template("admin_importar_requisicoes.html")

    return render_template("admin_importar_requisicoes.html")


def _normalize_requisicao_data_evento(value):
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if "/" in raw:
        parts = raw.split("/")
        if len(parts) >= 3:
            try:
                return f"{parts[2]}-{int(parts[1]):02d}-{int(parts[0]):02d}"
            except Exception:
                return None
        return None
    if "-" in raw:
        return raw.split(" ")[0][:10]
    return None


def _get_admin_requisicao_scope_for_aluno(conn, aluno_id):
    ensure_turmas_matriz_schema(conn)
    ensure_matriz_atividade_links_table(conn)
    row = conn.execute(
        """
        SELECT a.id, a.nome, a.matricula, a.turma_id,
               t.nome AS turma_nome, t.codigo AS turma_codigo,
               t.curso_id
          FROM alunos a
          LEFT JOIN turmas t ON t.id = a.turma_id
         WHERE a.id = ?
        """,
        (aluno_id,),
    ).fetchone()
    if not row:
        return None
    allowed_activity_ids, matriz = get_allowed_activity_version_ids_for_student(
        conn, row["id"]
    )
    turma_label = row["turma_codigo"] or row["turma_nome"] or "Sem turma"
    return {
        "aluno": row,
        "allowed_activity_ids": sorted(allowed_activity_ids) if allowed_activity_ids is not None else None,
        # Same axis/group order as the catalogue; names in human order.
        "activities": (
            sorted(
                list_exact_matrix_activity_catalogue(conn, matriz["id"]),
                key=lambda item: (
                    str(item["tipo_atividade"] or ""),
                    str(item["grupo"] or ""),
                    ptbr_text_sort_key(item["nome"]),
                    item["id"],
                ),
            )
            if matriz
            else []
        ),
        "matriz_scope": ({"id": matriz["id"], "label": _matriz_option_label(matriz)} if matriz else None),
        "turma_label": turma_label,
    }


def _list_admin_requisicao_alunos(conn):
    ensure_turmas_matriz_schema(conn)
    return conn.execute(
        f"""
        SELECT a.id, a.nome, a.matricula,
               COALESCE(t.codigo, t.nome, 'Sem turma') AS turma_label
          FROM alunos a
          LEFT JOIN turmas t ON t.id = a.turma_id
         ORDER BY {human_text_order("a.nome", connection=conn)}, a.id
        """
    ).fetchall()


DIRECT_UPLOAD_REQUIRED_MESSAGE = (
    "Os comprovantes são enviados diretamente pelo navegador e exigem JavaScript. "
    "Recarregue a página e selecione os arquivos novamente."
)


class _RequestNoLongerPending(Exception):
    """The edited request left ``Pendente`` after the route read it."""


def _flash_classification_changed() -> None:
    flash(
        "A atividade desta requisição foi alterada enquanto o formulário estava aberto. "
        "Confira a atividade registrada e salve novamente.",
        "error",
    )


def _processing_refusal(req_id, status_code: int = 422):
    """Answer a refused processing decision; nothing was recorded.

    The refusal message has just been flashed (resolved through the editable
    message catalog). The request-list modal posts with ``X-Requested-With``:
    it gets that message back as JSON and stays open -- following a redirect
    there made ``fetch`` consume the flash on the standalone page before the
    browser went to it. The standalone form keeps its flash and redirect.
    """
    if not _is_ajax_request():
        return redirect(url_for("admin_processar_requisicao", req_id=req_id))
    flashes = list(session.get("_flashes") or [])
    message = flashes.pop()[1] if flashes else ""
    session["_flashes"] = flashes
    return jsonify({"ok": False, "message": message}), status_code


def _canonical_document_form():
    """``(intent_ids, submission_id)`` of a request form; bytes are refused upstream."""
    return (
        documents.submitted_intent_ids(request.form),
        (request.form.get(documents.SUBMISSION_FIELD) or "").strip(),
    )


def _append_requisicao_arquivos(
    conn,
    req_id,
    aluno_id,
    arquivos,
    labels=None,
    created_document_paths=None,
    finalize_db=None,
):
    ensure_requisicao_arquivos_table(conn)
    batch = prepare_comprovante_batch(
        arquivos,
        labels=labels,
        batch_key=(
            request.form.get("comprovantes_operation_id")
            or request.headers.get("Idempotency-Key")
        ),
        max_file_bytes=current_app.config["MAX_CONTENT_LENGTH"],
    )
    if not batch:
        return None
    storage = resolve_google_storage(conn)
    rows = upload_comprovantes(
        conn,
        request_id=int(req_id),
        uploader_user_id=int(session["user_id"]),
        batch=batch,
        storage=storage,
        finalize_db=finalize_db,
    )
    return rows[0]["filename"] if rows else None


@admin_required
def admin_requisicoes():
    page, per_page, offset = get_pagination(default_per_page=25)
    status_filters = {item.strip().lower() for item in get_multi_query_values("status") if item.strip()}
    processamento_filters = {
        item.strip().lower()
        for item in get_multi_query_values("processamento")
        if item.strip().lower() in {"com_data", "sem_data"}
    }
    aluno_filters = [item for item in get_multi_query_values("aluno") if item]
    turma_filters = [item for item in get_multi_query_values("turma") if item]
    tipo_filters = [item for item in get_multi_query_values("tipo") if item]
    grupo_filters = [item for item in get_multi_query_values("grupo") if item]
    atividade_filters = [item for item in get_multi_query_values("atividade") if item]
    data_solicitacao_min, data_solicitacao_max = get_date_range_query("data_solicitacao")
    data_processamento_min, data_processamento_max = get_date_range_query("data_processamento")
    status_filtro = next(iter(status_filters), 'Todas') if status_filters else 'Todas'
    q = (request.args.get('q') or '').strip()
    sort_field = (request.args.get('s') or 'data_solicitacao').strip()
    sort_dir = (request.args.get('dir') or 'desc').strip().lower()
    conn = get_db_connection()
    auto_indefer_devolvidas(conn)
    ensure_turmas_matriz_schema(conn)
    ensure_matriz_atividade_links_table(conn)
    base_from = """
        FROM requisicoes r
        LEFT JOIN alunos a ON r.aluno_id = a.id
        LEFT JOIN turmas t ON t.id = a.turma_id
    """
    select_cols = """
        SELECT r.*,\x20
               a.nome              AS aluno_nome,
               a.matricula         AS aluno_matricula,
               COALESCE(t.codigo, t.nome, 'Sem turma') AS aluno_turma_legacy,
               COALESCE(t.codigo, t.nome, 'Sem turma') AS turma_codigo,
               t.curso_id          AS turma_curso_id,
               a.matriz_id         AS aluno_matriz_id,
               r.atividade_versao_id AS exact_activity_version_id
    """
    query = select_cols + base_from
    params = []
    where = []
    if aluno_filters:
        placeholders = ", ".join("?" for _ in aluno_filters)
        where.append(f"COALESCE(TRIM(a.nome), '') IN ({placeholders})")
        params.extend(aluno_filters)
    if turma_filters:
        placeholders = ", ".join("?" for _ in turma_filters)
        where.append(f"COALESCE(TRIM(COALESCE(t.codigo, t.nome)), '') IN ({placeholders})")
        params.extend(turma_filters)
    if data_solicitacao_min:
        where.append(date_compare(conn, "r.data_solicitacao", ">="))
        params.append(data_solicitacao_min)
    if data_solicitacao_max:
        where.append(date_compare(conn, "r.data_solicitacao", "<="))
        params.append(data_solicitacao_max)
    if data_processamento_min:
        where.append(date_compare(conn, "r.data_processamento", ">="))
        params.append(data_processamento_min)
    if data_processamento_max:
        where.append(date_compare(conn, "r.data_processamento", "<="))
        params.append(data_processamento_max)
    if processamento_filters:
        processamento_clauses = []
        if "com_data" in processamento_filters:
            processamento_clauses.append("(r.data_processamento IS NOT NULL AND TRIM(r.data_processamento) <> '')")
        if "sem_data" in processamento_filters:
            processamento_clauses.append("(r.data_processamento IS NULL OR TRIM(r.data_processamento) = '')")
        if processamento_clauses:
            where.append("(" + " OR ".join(processamento_clauses) + ")")
    if status_filters:
        status_clauses = []
        for status_filter in status_filters:
            if status_filter == 'pendente':
                status_clauses.append("LOWER(COALESCE(r.status, '')) IN ('pendente', 'aguardando', 'pending')")
            elif status_filter == 'deferida':
                status_clauses.append("LOWER(COALESCE(r.status, '')) IN ('deferido', 'deferida', 'aprovado', 'aprovada', 'approved')")
            elif status_filter == 'deferida_parcialmente':
                status_clauses.append("LOWER(COALESCE(r.status, '')) IN ('deferida parcialmente', 'deferido parcialmente', 'parcialmente deferida', 'partially approved')")
            elif status_filter in ('indeferida', 'encerrada'):
                # UI-B40: Indeferida is what users see for both outcomes (an
                # older link may still ask for encerrada).
                status_clauses.append(
                    "LOWER(COALESCE(r.status, '')) IN "
                    "('indeferido', 'indeferida', 'rejeitado', 'rejeitada', 'encerrado', 'encerrada', 'closed')"
                )
            elif status_filter == 'devolvida':
                status_clauses.append("LOWER(COALESCE(r.status, '')) IN ('devolvido', 'devolvida')")
            else:
                status_clauses.append("LOWER(COALESCE(r.status, '')) = ?")
                params.append(status_filter)
        if status_clauses:
            where.append("(" + " OR ".join(status_clauses) + ")")
    where_sql = append_conditions_sql(False, where)
    query += where_sql
    # Ordenação (whitelist para segurança)
    order_map = {
        'data_solicitacao': 'r.data_solicitacao',
        'data_processamento': 'r.data_processamento',
        'aluno_nome': human_text_order('a.nome', connection=conn),
        'turma_codigo': 't.codigo',
        'status': 'r.status'
    }
    historical_sort_fields = {
        'tipo_atividade': 'tipo_atividade',
        'grupo': 'grupo',
        'atividade_nome': 'nome',
    }
    col = order_map.get(sort_field, 'r.data_solicitacao')
    direction = 'DESC' if sort_dir == 'desc' else 'ASC'
    query += f" ORDER BY {col} {direction}, r.id ASC"
    requisicoes_rows = conn.execute(query, params).fetchall()
    selected_rows = filter_historical_request_rows(
        requisicoes_rows,
        conn=conn,
        tipo_filters=tipo_filters,
        grupo_filters=grupo_filters,
        atividade_filters=atividade_filters,
        query=q,
        extra_search_values=lambda row: (
            row["aluno_nome"],
            row["aluno_matricula"],
            row["aluno_turma_legacy"],
        ),
    )
    historical_sort = historical_sort_fields.get(sort_field)
    if historical_sort:
        selected_rows.sort(
            key=lambda item: ptbr_text_sort_key(getattr(item[1], historical_sort)),
            reverse=direction == "DESC",
        )
    total = len(selected_rows)
    apply_limit = wants_pagination()
    if apply_limit:
        selected_rows = selected_rows[offset : offset + per_page]

    requisicoes = []
    matrix_scope_cache = {}
    for row, history in selected_rows:
        item = {k: row[k] for k in row.keys()}
        item["atividade_nome"] = history.nome
        item["grupo"] = history.grupo
        item["tipo_atividade"] = history.tipo_atividade
        item["snapshot_versionado_presente"] = (
            read_requisicao_snapshot_for_processing(item).authority
            is SnapshotProcessingAuthority.VALID_AUTHORITATIVE_SNAPSHOT
        )
        cache_key = item.get("aluno_id")
        if cache_key not in matrix_scope_cache:
            matrix_scope_cache[cache_key] = get_allowed_activity_version_ids_for_student(
                conn, item.get("aluno_id")
            )
        _allowed_activity_ids, matriz = matrix_scope_cache[cache_key]
        # Historico e governado pelo proprio snapshot da requisicao. A matriz
        # vigente do aluno acompanha a turma atual, entao uma transferencia
        # legitima deixa requisicoes anteriores fora da matriz de agora — isso
        # e esperado, nao irregular. So a ausencia de snapshot autoritativo
        # deixa uma requisicao sem regra que a governe.
        item["matrix_scope_issue"] = not item["snapshot_versionado_presente"]
        item["matrix_scope_label"] = _matriz_option_label(matriz) if matriz else None
        requisicoes.append(item)
    # Carregar atividades e documentos obrigatórios (para reuso do form do aluno no modal admin)
    atividades = conn.execute(
        f"""SELECT *
             FROM (
                  SELECT DISTINCT v.id, v.id AS atividade_versao_id, b.nome_conceito AS nome,
                                  CASE v.eixo WHEN 'AAC' THEN 'Acadêmica Complementar' ELSE 'Extensão Universitária' END AS tipo_atividade,
                                  v.grupo, v.documentos_json
                    FROM matriz_atividade_versao_item mi
                    JOIN atividade_versao v ON v.id=mi.atividade_versao_id
                    JOIN atividade_base b ON b.id=mi.atividade_base_id
             ) AS atividade_versao_opcoes
         ORDER BY tipo_atividade,grupo,{human_text_order("nome", connection=conn)},id"""
    ).fetchall()
    alunos_opcoes = _list_admin_requisicao_alunos(conn)
    docs_por_atividade = {}
    try:
        for a in atividades:
            raw = None
            try:
                raw = a["documentos_json"] if "documentos_json" in a.keys() else None
            except Exception:
                raw = None
            docs = parse_documentos_json(raw)
            if docs:
                docs_por_atividade[a["id"]] = docs
    except Exception:
        pass
    alunos_filtro = conn.execute(
        f"""
        SELECT aluno_nome
          FROM (
                SELECT DISTINCT COALESCE(NULLIF(TRIM(a.nome), ''), '') AS aluno_nome
                  FROM requisicoes r
                  LEFT JOIN alunos a ON r.aluno_id = a.id
                 WHERE COALESCE(NULLIF(TRIM(a.nome), ''), '') <> ''
          ) AS aluno_nome_opcoes
      ORDER BY {human_text_order("aluno_nome", connection=conn)} ASC, aluno_nome ASC
        """
    ).fetchall()
    turmas_filtro = conn.execute(
        """
        SELECT COALESCE(NULLIF(TRIM(COALESCE(t.codigo, t.nome)), ''), '') AS turma_codigo
          FROM requisicoes r
          LEFT JOIN alunos a ON r.aluno_id = a.id
          LEFT JOIN turmas t ON t.id = a.turma_id
         WHERE COALESCE(NULLIF(TRIM(COALESCE(t.codigo, t.nome)), ''), '') <> ''
         GROUP BY COALESCE(NULLIF(TRIM(COALESCE(t.codigo, t.nome)), ''), '')
      ORDER BY MIN(LOWER(COALESCE(t.codigo, t.nome, ''))) ASC
        """
    ).fetchall()
    history_filter_rows = conn.execute(
        """
        SELECT r.* FROM requisicoes r
        """
    ).fetchall()
    history_filters = [read_request_presentation(row, conn=conn) for row in history_filter_rows]
    tipos_filtro = [
        {"tipo_atividade": value}
        for value in sorted({row.tipo_atividade for row in history_filters}, key=ptbr_text_sort_key)
    ]
    grupos_filtro = [
        {"grupo": value}
        for value in sorted({row.grupo for row in history_filters if row.grupo}, key=ptbr_text_sort_key)
    ]
    atividades_filtro = [
        {"atividade_nome": value}
        for value in sorted({row.nome for row in history_filters if row.nome}, key=ptbr_text_sort_key)
    ]
    filter_schema = [
        {
            "param": "data_solicitacao",
            "label": "Solicitação",
            "type": "date_range",
            "min_label": "De",
            "max_label": "Até",
        },
        {
            "param": "data_processamento",
            "label": "Processamento",
            "type": "date_range",
            "min_label": "De",
            "max_label": "Até",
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
        {
            "param": "aluno",
            "label": "Aluno",
            "type": "multi_select",
            "values": [
                {"value": row["aluno_nome"], "label": row["aluno_nome"]}
                for row in alunos_filtro
            ],
        },
        {
            "param": "turma",
            "label": "Turma",
            "type": "multi_select",
            "values": [
                {"value": row["turma_codigo"], "label": row["turma_codigo"]}
                for row in turmas_filtro
            ],
        },
        {
            "param": "tipo",
            "label": "Tipo",
            "type": "multi_select",
            "values": [
                {"value": row["tipo_atividade"], "label": row["tipo_atividade"]}
                for row in tipos_filtro
            ],
        },
        {
            "param": "grupo",
            "label": "Grupo",
            "type": "multi_select",
            "values": [
                {"value": row["grupo"], "label": row["grupo"]}
                for row in grupos_filtro
            ],
        },
        {
            "param": "atividade",
            "label": "Atividade",
            "type": "multi_select",
            "values": [
                {"value": row["atividade_nome"], "label": row["atividade_nome"]}
                for row in atividades_filtro
            ],
        },
        {
            "param": "status",
            "label": "Status",
            "type": "multi_select",
            "values": [
                {"value": "pendente", "label": "Pendente"},
                {"value": "deferida", "label": "Deferida"},
                {"value": "deferida_parcialmente", "label": "Deferida Parcialmente"},
                {"value": "indeferida", "label": "Indeferida"},
                {"value": "devolvida", "label": "Devolvida"},
            ],
        },
    ]
    total_pages = (total + per_page - 1) // per_page if apply_limit and per_page else 1
    visible_ids = [row["id"] for row in requisicoes]
    email_eventos_pendentes = pending_event_ids(conn, visible_ids)
    email_pendentes = set(email_eventos_pendentes)
    email_falhas = failed_request_ids(conn, visible_ids) & email_pendentes
    return render_template(
        "admin_requisicoes.html",
        requisicoes=requisicoes,
        status_atual=status_filtro,
        page=page,
        per_page=per_page,
        total=total,
        total_pages=total_pages,
        atividades=atividades,
        alunos_opcoes=alunos_opcoes,
        docs_por_atividade=docs_por_atividade,
        filter_schema=filter_schema,
        comprovantes_operation_id=new_comprovante_operation_id(),
        comprovantes_submission_id=documents.issue_submission(session, int(session["user_id"])),
        email_pendentes=email_pendentes,
        email_eventos_pendentes=email_eventos_pendentes,
        email_falhas=email_falhas,
        email_placeholder_help=PLACEHOLDER_HELP,
        return_response_days=get_return_response_days(conn),
    )


@admin_required
def admin_nova_requisicao():
    conn = get_db_connection()
    ensure_turmas_matriz_schema(conn)
    ensure_matriz_atividade_links_table(conn)

    if request.method == "GET":
        aluno_id = (request.args.get("aluno_id") or "").strip()
        return redirect(url_for("admin_requisicoes", open_new="1", aluno_id=aluno_id or None))

    aluno_id = request.form.get("aluno_id", type=int)
    atividade_id = request.form.get("atividade_versao_id", type=int)
    nome_evento = (request.form.get("nome_evento") or "").strip()
    observacao = (request.form.get("observacao") or "").strip() or None
    data_evento = _normalize_requisicao_data_evento(request.form.get("data_evento"))
    horas_raw = (request.form.get("horas_solicitadas") or "").strip()

    redirect_kwargs = {"open_new": "1"}
    if aluno_id:
        redirect_kwargs["aluno_id"] = aluno_id

    scope = _get_admin_requisicao_scope_for_aluno(conn, aluno_id) if aluno_id else None
    if not scope:
        flash("Selecione um aluno válido para criar a requisição.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    if not atividade_id:
        flash("Selecione uma atividade válida.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    allowed_activity_ids = scope["allowed_activity_ids"]
    if atividade_id not in allowed_activity_ids:
        flash("A atividade selecionada não pertence à matriz efetiva da turma do aluno.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    atividade = conn.execute("SELECT id FROM atividade_versao WHERE id = ? AND status='ativa'", (atividade_id,)).fetchone()
    if not atividade:
        flash("Atividade não encontrada.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    if not nome_evento:
        flash("Informe o nome do evento.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    try:
        horas_solicitadas = float(horas_raw)
        if horas_solicitadas < 0:
            raise ValueError()
    except Exception:
        flash("Informe um valor válido para horas solicitadas.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    if not data_evento:
        flash("Informe uma data válida para o evento.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    # STORAGE S3-A: documents arrive verified in canonical storage, never as bytes.
    if documents.has_file_parts(request.files):
        flash(DIRECT_UPLOAD_REQUIRED_MESSAGE, "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    intent_ids, submission_id = _canonical_document_form()
    actor_id = int(session["user_id"])
    try:
        if intent_ids:
            replayed_request_id = documents.find_completed_submission(
                conn, actor_user_id=actor_id, intent_ids=intent_ids
            )
            if replayed_request_id is not None:
                flash("Requisição criada com sucesso.", "success")
                return redirect(url_for("admin_requisicoes"))
            if not documents.submission_is_live(session, submission_id, actor_id):
                raise documents.RequestDocumentError(
                    "SUBMISSION_INVALID", DIRECT_UPLOAD_REQUIRED_MESSAGE, 403
                )
        prepared_snapshot = prepare_versioned_requisicao_snapshot(
            conn,
            flow_origin="admin_create",
            aluno_id=aluno_id,
            atividade_versao_id=atividade_id,
        )
        turma_snapshot = capture_student_turma_snapshot(conn, aluno_id)
    except (RequisicaoSnapshotError, ComprovanteError, documents.RequestDocumentError) as exc:
        conn.rollback()
        flash(getattr(exc, "user_message", str(exc)), "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    except Exception:
        conn.rollback()
        logger.exception("Falha ao preparar snapshot obrigatório da requisição do admin")
        raise

    data_solicitacao = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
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
                actor_user_id=actor_id,
                request_id=int(req_id),
                submission_id=submission_id,
                intent_ids=intent_ids,
                create=True,
            )
    except (ComprovanteError, documents.RequestDocumentError) as exc:
        try:
            conn.rollback()
        except Exception:
            logger.exception("Falha ao reverter requisição do admin")
        flash(exc.user_message, "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    except Exception:
        conn.rollback()
        logger.exception("Falha ao criar requisição do admin")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    flash("Requisição criada com sucesso.", "success")
    return redirect(url_for("admin_requisicoes"))


@admin_required
def admin_editar_requisicao(req_id):
    conn = get_db_connection()
    ensure_turmas_matriz_schema(conn)
    ensure_matriz_atividade_links_table(conn)

    requisicao = conn.execute(
        """
        SELECT r.*, a.turma_id,
               t.curso_id AS turma_curso_id,
               a.matriz_id AS aluno_matriz_id
          FROM requisicoes r
          LEFT JOIN alunos a ON a.id = r.aluno_id
          LEFT JOIN turmas t ON t.id = a.turma_id
         WHERE r.id = ?
        """,
        (req_id,),
    ).fetchone()
    if not requisicao:
        flash("Requisição não encontrada.", "error")
        return redirect(url_for("admin_requisicoes"))

    # UI-C03: the edit form names the request it was filled for. A POST whose
    # URL and payload disagree came from a stale form, never from an edit of
    # this request, so nothing in it may be written here.
    if (request.form.get("edit_target_id") or "").strip() != str(req_id):
        flash("Falha ao atualizar requisição.", "error")
        return redirect(url_for("admin_requisicoes"))

    redirect_kwargs = {"open_edit": "1", "req_id": req_id}

    if (requisicao["status"] or "") != "Pendente":
        flash("Somente requisições pendentes podem ser editadas pelo admin.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    atividade_id = request.form.get("atividade_versao_id", type=int)
    nome_evento = (request.form.get("nome_evento") or "").strip()
    observacao = (request.form.get("observacao") or "").strip() or None
    data_evento = _normalize_requisicao_data_evento(request.form.get("data_evento"))
    horas_raw = (request.form.get("horas_solicitadas") or "").strip()

    if not nome_evento:
        flash("Informe o nome do evento.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    try:
        horas_solicitadas = float(horas_raw)
        if horas_solicitadas < 0:
            raise ValueError()
    except Exception:
        flash("Informe um valor válido para horas solicitadas.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    if not data_evento:
        flash("Informe uma data válida para o evento.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    # A pending request may be moved to another activity of the student's
    # effective Matrix; it keeps its id and documents and gets a fresh
    # snapshot (app.request_reclassification), written with this edit.
    try:
        reclassification = prepare_reclassification(
            conn,
            request_row=requisicao,
            aluno_id=requisicao["aluno_id"],
            new_version_id=atividade_id,
            form_version_id=request.form.get("atividade_versao_id_registrada", type=int),
            declared_tipo=request.form.get("tipo_atividade"),
            flow_origin="admin_reclassify",
            actor_role="admin",
            actor_user_id=int(session["user_id"]),
        )
    except ReclassificationRefused as exc:
        if exc.code == "STALE_FORM":
            _flash_classification_changed()
        else:
            flash("A atividade selecionada não pertence à matriz efetiva da turma do aluno.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))

    params = [nome_evento, horas_solicitadas, data_evento]
    sql = """
        UPDATE requisicoes
           SET nome_evento = ?,
               horas_solicitadas = ?,
               data_evento = ?
    """
    # UI-C09: an omitted `observacao` keeps the stored one; only a submitted
    # field is written (submitted empty -> NULL, the explicit clear).
    if "observacao" in request.form:
        sql += ", observacao = ?"
        params.append(observacao)
    sql += " WHERE id = ? AND status = 'Pendente'"
    params.append(req_id)
    if documents.has_file_parts(request.files):
        flash(DIRECT_UPLOAD_REQUIRED_MESSAGE, "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    intent_ids, submission_id = _canonical_document_form()
    actor_id = int(session["user_id"])
    try:
        if intent_ids and documents.find_completed_submission(
            conn, actor_user_id=actor_id, intent_ids=intent_ids
        ) == int(req_id):
            intent_ids = []  # response-lost retry: these documents are attached already
        if intent_ids and not documents.submission_is_live(session, submission_id, actor_id):
            raise documents.RequestDocumentError(
                "SUBMISSION_INVALID", DIRECT_UPLOAD_REQUIRED_MESSAGE, 403
            )
        # The classification, the field update and every canonical attachment
        # commit together, and only while the request is still pending.
        with write_transaction(conn):
            if reclassification is not None:
                apply_reclassification(conn, reclassification)
            if conn.execute(sql, tuple(params)).rowcount != 1:
                raise _RequestNoLongerPending()
            documents.attach_request_documents(
                conn,
                actor_user_id=actor_id,
                request_id=int(req_id),
                submission_id=submission_id,
                intent_ids=intent_ids,
                create=False,
            )
    except (ReclassificationConflict, _RequestNoLongerPending):
        conn.rollback()
        flash(
            "Esta requisição foi alterada enquanto o formulário estava aberto. "
            "Reabra a requisição e confira os dados antes de salvar.",
            "error",
        )
        return redirect(url_for("admin_requisicoes"))
    except (ComprovanteError, documents.RequestDocumentError) as exc:
        conn.rollback()
        flash(exc.user_message, "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    except Exception:
        conn.rollback()
        logger.exception("Falha ao atualizar requisição do admin")
        flash("Falha ao atualizar requisição.", "error")
        return redirect(url_for("admin_requisicoes", **redirect_kwargs))
    if reclassification is not None:
        log_reclassified(reclassification)
    flash("Requisição atualizada com sucesso.", "success")
    return redirect(url_for("admin_requisicoes"))


@admin_required
def admin_excluir_requisicao(req_id):
    conn = get_db_connection()
    row = conn.execute("SELECT id FROM requisicoes WHERE id = ?", (req_id,)).fetchone()
    if not row:
        return ("Requisição não encontrada.", 404)
    try:
        delete_request_with_comprovantes(
            conn, request_id=req_id, actor_user_id=int(session["user_id"])
        )
    except ComprovanteError as exc:
        logger.error("Erro controlado ao excluir requisição %s: %s", req_id, exc.code)
        return ("Erro ao excluir.", 500)
    return ("", 204)


@admin_required
def admin_detalhes_requisicao(req_id):
    conn = get_db_connection()
    requisicao = conn.execute("""
        SELECT r.*, u.nome as AdminNome, a.nome as AlunoNome,
               a.matricula as AlunoMatricula
        FROM requisicoes r
        LEFT JOIN usuarios u ON r.admin_id = u.id
        LEFT JOIN alunos a ON r.aluno_id = a.id
        WHERE r.id = ?
    """, (req_id,)).fetchone()
    if not requisicao:
        flash("Requisição não encontrada.", "error")
        return redirect(url_for("admin_requisicoes"))
    item = {key: requisicao[key] for key in requisicao.keys()}
    item["AtividadeNome"] = read_request_presentation(requisicao, conn=conn).nome
    anexos = conn.execute(
        """SELECT id,label,filename,original_filename,provider,criado_em
             FROM requisicao_arquivos
            WHERE requisicao_id=? AND storage_status IN ('active','legacy_active')
         ORDER BY id""",
        (req_id,),
    ).fetchall()
    return render_template(
        "admin_detalhes_requisicao.html", requisicao=item, anexos=anexos
    )


@admin_required
def admin_api_requisicao(req_id):
    """Retorna detalhes da requisição para hidratar o modal (inclui anexos)."""
    conn = get_db_connection()
    ensure_turmas_matriz_schema(conn)
    ensure_matriz_atividade_links_table(conn)
    r = conn.execute(
        """
        SELECT r.*, a.nome as aluno_nome, a.turma_id as turma_id,
             COALESCE(t.codigo, t.nome, 'Sem turma') as turma_label,
             t.curso_id as turma_curso_id, a.matriz_id as aluno_matriz_id,
               r.atividade_versao_id AS exact_activity_version_id
          FROM requisicoes r
          LEFT JOIN alunos a ON r.aluno_id = a.id
          LEFT JOIN turmas t ON t.id = a.turma_id
         WHERE r.id = ?
        """,
        (req_id,)
    ).fetchone()
    if not r:
        return jsonify({"error":"not-found"}), 404
    anexos = conn.execute(
        """SELECT id,label,filename,original_filename,provider,criado_em
             FROM requisicao_arquivos
            WHERE requisicao_id=? AND storage_status IN ('active','legacy_active')
         ORDER BY id""",
        (req_id,)
    ).fetchall()
    def row_to_dict(row):
        if row is None:
            return None
        try:
            return {k: row[k] for k in row.keys()}
        except Exception:
            # fallback: sqlite3.Row supports .keys(); if not, map by items
            return dict(row)
    data = row_to_dict(r)
    snapshot = read_requisicao_snapshot_for_processing(r)
    if snapshot.authority is SnapshotProcessingAuthority.INVALID_AUTHORITATIVE_SNAPSHOT:
        return jsonify(
            {
                "error": "invalid-historical-authority",
                "activity_authority": "invalid",
                "allowed_activity_ids": [],
                "activities": [],
            }
        ), 409
    try:
        activity = read_request_activity_option(r, conn=conn)
    except HistoricalRequestAuthorityError:
        return jsonify({
            "error": "historical-authority-unavailable",
            "activity_authority": "invalid",
            "allowed_activity_ids": [],
            "activities": [],
        }), 409
    rule = snapshot.rule
    matriz = conn.execute(
        "SELECT * FROM matrizes_atividades WHERE id = ?",
        (rule.matriz_id_efetiva,),
    ).fetchone()
    data["atividade_nome"] = activity["nome"]
    data["grupo"] = activity["grupo"]
    data["tipo_atividade"] = activity["tipo_atividade"]
    data["activities"] = [activity]
    data["activity_authority"] = "historical_snapshot"
    data["current_activity_allowed"] = True
    data["allowed_activity_ids"] = [activity["atividade_versao_id"]]
    data["matriz_scope"] = (
        {"id": matriz["id"], "label": _matriz_option_label(matriz)} if matriz else None
    )
    # Editing a pending request may correct its classification: the modal
    # offers the student's effective Matrix next to the historical option
    # (which stays first and keeps its snapshot presentation). Any other
    # status offers nothing to change.
    data["reclassification"] = None
    if (r["status"] or "") == "Pendente":
        scope = _get_admin_requisicao_scope_for_aluno(conn, r["aluno_id"])
        if scope and scope["allowed_activity_ids"] is not None:
            current_id = activity["atividade_versao_id"]
            data["reclassification"] = {
                "allowed_activity_ids": sorted({current_id, *scope["allowed_activity_ids"]}),
                "activities": [activity]
                + [item for item in scope["activities"] if item["id"] != current_id],
            }
    data["anexos"] = [row_to_dict(x) for x in anexos]
    # URL pública para cada anexo (se possível)
    items = []
    for x in data["anexos"]:
        fn = x.get("filename")
        if not fn:
            items.append(x); continue
        x["url"] = url_for("comprovantes.open_comprovante", attachment_id=x["id"])
        items.append(x)
    data["anexos"] = items
    return jsonify(data)


@admin_required
def admin_api_aluno_requisicao_scope(aluno_id):
    conn = get_db_connection()
    scope = _get_admin_requisicao_scope_for_aluno(conn, aluno_id)
    if not scope:
        return jsonify({"error": "not-found"}), 404
    aluno = scope["aluno"]
    return jsonify(
        {
            "aluno_id": aluno["id"],
            "aluno_nome": aluno["nome"],
            "aluno_matricula": aluno["matricula"],
            "turma_id": aluno["turma_id"],
            "turma_label": scope["turma_label"],
            "allowed_activity_ids": scope["allowed_activity_ids"],
            "activities": scope["activities"],
            "matriz_scope": scope["matriz_scope"],
        }
    )


@admin_required
def admin_processar_requisicao(req_id):
    conn = get_db_connection()
    ensure_turmas_matriz_schema(conn)
    ensure_matriz_atividade_links_table(conn)
    snapshot_display_enabled = is_versioned_requisicao_snapshot_display_enabled()
    requisicao_row = conn.execute("""
        SELECT r.*, al.nome as aluno_nome,
               al.id AS aluno_rel_id, al.turma_id AS aluno_turma_id,
               t.id AS turma_rel_id,
               t.curso_id AS turma_curso_id, al.matriz_id AS aluno_matriz_id
        FROM requisicoes r
        LEFT JOIN alunos al ON r.aluno_id = al.id
        LEFT JOIN turmas t ON t.id = al.turma_id
        WHERE r.id = ?
    """, (req_id,)).fetchone()

    if not requisicao_row:
        flash("Requisição não encontrada.", "error")
        return redirect(url_for("admin_requisicoes"))

    requisicao = dict(requisicao_row)
    snapshot_processing = read_requisicao_snapshot_for_processing(requisicao)
    requisicao["tem_limitacao"] = False
    if (
        snapshot_processing.authority is SnapshotProcessingAuthority.VALID_AUTHORITATIVE_SNAPSHOT
        and snapshot_processing.rule is not None
    ):
        frozen_rule = snapshot_processing.rule
        requisicao["tem_limitacao"] = (
            frozen_rule.limite_total is not None or frozen_rule.limite_semestre is not None
        )
        requisicao["tipo_limitacao"] = (
            "semestral" if frozen_rule.limite_semestre is not None else "total"
        )
        requisicao["limite_horas_semestral"] = frozen_rule.limite_semestre
        requisicao["limite_horas_total"] = frozen_rule.limite_total
        # The activity the administrator decides on: the recorded one, which
        # a student's or administrator's correction may have replaced.
        try:
            requisicao["atividade_nome"] = read_request_presentation(requisicao, conn=conn).nome
        except HistoricalRequestAuthorityError:
            requisicao["atividade_nome"] = None
    snapshot_diag = _build_admin_requisicao_snapshot_diagnostic(requisicao)
    anexos = conn.execute(
        """SELECT id,label,filename,original_filename,provider,criado_em
             FROM requisicao_arquivos
            WHERE requisicao_id=? AND storage_status IN ('active','legacy_active')
         ORDER BY id""",
        (req_id,),
    ).fetchall()

    if (
        request.method == "POST"
        and snapshot_processing.authority is SnapshotProcessingAuthority.INVALID_AUTHORITATIVE_SNAPSHOT
    ):
        flash(RequisicaoSnapshotError.user_message, "error")
        return _processing_refusal(req_id)

    if request.method == "GET":
        return render_template(
            "admin_processar_requisicao.html",
            requisicao=requisicao,
            anexos=anexos,
            snapshot_diag=snapshot_diag,
            snapshot_display_enabled=snapshot_display_enabled,
            return_response_days=get_return_response_days(conn),
        )

    if request.method == "POST":
        status = request.form["status"]
        horas_deferidas = request.form.get("horas_deferidas")
        observacao = request.form.get("observacao")
        admin_id = session["user_id"]
        data_processamento = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        allowed_statuses = {
            "Pendente",
            "Deferida",
            "Deferida Parcialmente",
            "Indeferida",
            "Devolvida",
            "Encerrada",
        }

        if status not in allowed_statuses:
            flash("Status de processamento inválido.", "error")
            return _processing_refusal(req_id)

        # A decision is recorded only on the classification the administrator
        # was shown: an editable request may have been corrected meanwhile
        # (app.request_reclassification).
        registered = request.form.get("atividade_versao_id_registrada", type=int)
        if registered is not None and registered != requisicao["atividade_versao_id"]:
            _flash_classification_changed()
            return _processing_refusal(req_id, 409)

        # Both outcomes of Indeferir -- definitive rejection and return for
        # correction -- tell the student why.
        if status in ("Indeferida", "Devolvida") and not str(observacao or "").strip():
            flash("Informe a justificativa para indeferir ou devolver a requisição.", "error")
            return _processing_refusal(req_id)

        if status == "Deferida Parcialmente" and (horas_deferidas is None or str(horas_deferidas).strip() == ""):
            flash("Horas deferidas são obrigatórias para status 'Deferida Parcialmente'.", "error")
            return _processing_refusal(req_id)
        # normaliza horas_deferidas se necessário
        if status == "Deferida Parcialmente":
            try:
                horas_deferidas = float(horas_deferidas)
                if horas_deferidas < 0 or not math.isfinite(horas_deferidas):
                    raise ValueError()
            except Exception:
                flash("Informe um número válido para horas deferidas.", "error")
                return _processing_refusal(req_id)

        if status in ["Deferida", "Deferida Parcialmente"]:
            has_existing_turma = (
                requisicao["aluno_rel_id"] is not None
                and requisicao["turma_rel_id"] is not None
            )
            if not has_existing_turma:
                flash("Dados do aluno não encontrados.", "error")
                return _processing_refusal(req_id)

        # A full approval is assessed on the request's own hours as re-read
        # under the student lock (None); a partial one on the hours typed.
        approving = status in ["Deferida", "Deferida Parcialmente"]
        horas_a_deferir = float(horas_deferidas) if status == "Deferida Parcialmente" else None
        snapshot_rule = None
        if approving:
            snapshot_rule = (
                snapshot_processing.rule
                if snapshot_processing.authority is SnapshotProcessingAuthority.VALID_AUTHORITATIVE_SNAPSHOT
                else None
            )
            if snapshot_rule is None:
                flash(RequisicaoSnapshotError.user_message, "error")
                return _processing_refusal(req_id)

        if status != "Deferida Parcialmente":
            horas_deferidas = None

        if status == "Pendente":
            data_processamento = None
            admin_id = None

        set_parts = [
            "status = ?",
            "horas_deferidas = ?",
            "data_processamento = ?",
            "admin_id = ?",
        ]
        params = [status, horas_deferidas, data_processamento, admin_id]
        # UI-C20: a status-only action (the modal's Deferir, Encerrar, Reabrir)
        # omits `observacao` and keeps the stored one; only a submitted field is
        # written (submitted empty clears it, as the full-page form allows).
        if "observacao" in request.form:
            set_parts.append("observacao = ?")
            params.append(observacao)
        current_status = str(requisicao["status"] or "").strip()
        if status == "Pendente":
            set_parts.extend([
                "aluno_update_notified_at = ?",
                "aluno_update_seen_at = ?",
            ])
            params.extend([None, None])
        elif current_status == "Pendente":
            set_parts.extend([
                "aluno_update_notified_at = ?",
                "aluno_update_seen_at = ?",
            ])
            params.extend([data_processamento, None])

        # Compare-and-set on the classification read above: a correction
        # committed since then refuses the decision instead of moving it to an
        # activity whose limits were never checked.
        params.extend([req_id, requisicao["atividade_versao_id"], requisicao["regra_snapshot_json"]])
        posted_confirmation = request.form.get(CONFIRMATION_FIELD)
        try:
            # UI-B51: an approval is serialized per student and assessed again
            # under that lock (app.request_limit_assessment): over a limit,
            # nothing is written until the administrator confirms the figures
            # shown; hours are recorded as confirmed, never truncated.
            with write_transaction(conn):
                guard_sql, guard_params = "", []
                if approving:
                    locked = assess_approval_under_lock(
                        conn,
                        request_id=req_id,
                        aluno_id=requisicao["aluno_id"],
                        atividade_versao_id=requisicao["atividade_versao_id"],
                        regra_snapshot_json=requisicao["regra_snapshot_json"],
                        rule=snapshot_rule,
                        horas_propostas=horas_a_deferir,
                        posted_confirmation=posted_confirmation,
                    )
                    # The hours and date assessed are the ones written.
                    guard_sql, guard_params = locked.guard_sql, locked.guard_params
                decided = conn.execute(
                    f"UPDATE requisicoes SET {', '.join(set_parts)} "
                    "WHERE id = ? AND atividade_versao_id = ? AND regra_snapshot_json = ?" + guard_sql,
                    params + guard_params,
                )
                if decided.rowcount != 1:
                    raise ApprovalRequestChanged(edited=bool(guard_sql))

                # RULING 3 -- the ONLY place a notification generation is born. This is
                # the explicit administrator confirmation path; maintenance transitions
                # such as auto_indefer_devolvidas never reach here.
                if status in FINAL_DECISION_STATUSES:
                    record_final_decision_event(
                        conn, requisicao_id=req_id, decided_at=data_processamento
                    )
                else:
                    # Reopening/closing withdraws the pending decision. Sent history
                    # remains immutable; neither transition manufactures an e-mail.
                    supersede_pending_event(conn, requisicao_id=req_id)
        except ApprovalRequestChanged as exc:
            current = conn.execute(
                "SELECT atividade_versao_id FROM requisicoes WHERE id = ?", (req_id,)
            ).fetchone()
            if exc.edited and current is not None and current["atividade_versao_id"] == requisicao["atividade_versao_id"]:
                # Same activity, other hours or date: the request was edited.
                flash(
                    "Esta requisição foi alterada enquanto o formulário estava aberto. "
                    "Reabra a requisição e confira os dados antes de salvar.",
                    "error",
                )
            else:
                _flash_classification_changed()
            return _processing_refusal(req_id, 409)
        except HistoricalRequestAuthorityError:
            flash(RequisicaoSnapshotError.user_message, "error")
            return _processing_refusal(req_id)
        except ApprovalEventDateInvalid:
            flash("Informe uma data válida para o evento.", "error")
            return _processing_refusal(req_id)
        except LimitConfirmationRequired as exc:
            # Nothing was written. The confirmation dialog explains (first
            # time or figures changed since the confirmation): no flash.
            confirmation = {**exc.assessment.as_dict(), "stale": exc.stale}
            if _is_ajax_request():
                return jsonify({"ok": False, "limit_confirmation": confirmation}), 409
            return render_template(
                "admin_processar_requisicao.html",
                requisicao=requisicao,
                anexos=anexos,
                snapshot_diag=snapshot_diag,
                snapshot_display_enabled=snapshot_display_enabled,
                return_response_days=get_return_response_days(conn),
                limit_confirmation=confirmation,
                posted_decision={
                    "status": status,
                    "horas_deferidas": request.form.get("horas_deferidas") or "",
                    "observacao": observacao if "observacao" in request.form else None,
                },
            ), 409

        flash("Requisição processada com sucesso.", "success")
        return redirect(url_for("admin_requisicoes"))

    return render_template(
        "admin_processar_requisicao.html",
        requisicao=requisicao,
        anexos=anexos,
        snapshot_diag=snapshot_diag,
        snapshot_display_enabled=snapshot_display_enabled,
        return_response_days=get_return_response_days(conn),
    )


def _selected_request_ids(payload) -> list[int]:
    raw = payload.get("requisicao_ids") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        return []
    ids: list[int] = []
    for value in raw[:500]:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            continue
        if parsed > 0 and parsed not in ids:
            ids.append(parsed)
    return ids


def _confirmed_resend_ids(payload) -> list[int]:
    """``aluno_id`` values the administrator explicitly cleared for resend."""
    raw = payload.get("confirmar_reenvio") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        return []
    ids: list[int] = []
    for value in raw[:500]:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            continue
        if parsed > 0 and parsed not in ids:
            ids.append(parsed)
    return ids


def _resolve_email_template(conn):
    from presets_api import DefaultEmailPresetError, get_default_email_preset

    try:
        return get_default_email_preset(conn), None
    except DefaultEmailPresetError as exc:
        return None, str(exc)


def _email_plan_response(conn, req_ids):
    """Shared preview/confirmation payload. Sends nothing."""
    template, template_error = _resolve_email_template(conn)
    if template is None:
        return None, None, jsonify({"ok": False, "error": template_error}), 400

    pending = pending_request_ids(conn, req_ids)
    missing = [req_id for req_id in req_ids if req_id not in pending]
    if missing:
        return None, None, jsonify({
            "ok": False,
            "error": "Há requisições selecionadas sem e-mail pendente.",
            "nao_pendentes": missing,
        }), 409

    plan = build_plan(conn, req_ids, template)
    return plan, template, None, None


@admin_required
def admin_requisicoes_email_preview():
    """Confirmation step: counts, recipients, blockers and a rendered preview."""
    conn = get_db_connection()
    req_ids = _selected_request_ids(request.get_json(silent=True) or {})
    if not req_ids:
        return jsonify({"ok": False, "error": "Nenhuma requisição selecionada."}), 400

    plan, template, error_response, status_code = _email_plan_response(conn, req_ids)
    if error_response is not None:
        return error_response, status_code

    from app.services.mail_service import mail_transport_status

    transport = mail_transport_status(conn)
    # Students whose exact planned send already has an unconfirmed attempt: the
    # administrator has to see that BEFORE confirming, not in the result line.
    unresolved = unresolved_student_ids(conn, plan)
    total_reqs = sum(entry["quantidade"] for entry in plan)
    total_alunos = len(plan)
    total_emails = len([entry for entry in plan if not entry["blocked"]])
    return jsonify({
        "ok": True,
        "requisicoes": total_reqs,
        "alunos": total_alunos,
        "emails": total_emails,
        # Agreed counts: the noun is chosen next to its number instead of a
        # permanently plural word being concatenated after it.
        "resumo_requisicoes": pluralize(total_reqs, "requisição", "requisições"),
        "resumo_alunos": pluralize(total_alunos, "aluno", "alunos"),
        "resumo_emails": pluralize(total_emails, "e-mail", "e-mails"),
        "modelo": {"id": template["id"], "titulo": template["titulo"]},
        "transporte_pronto": bool(transport["ready"]),
        "transporte_mensagem": transport["message"],
        "transporte_motivo": transport["reason"],
        "transporte_cta": transport.get("cta_label", ""),
        "transporte_cta_url": transport.get("cta_url", ""),
        "provedor_conectado": bool(transport.get("provider_connected")),
        "reenvio_incerto": sorted(unresolved),
        "destinatarios": [
            {
                "aluno_id": entry["aluno_id"],
                "aluno_nome": entry["aluno_nome"],
                "destinatario": entry["destinatario"],
                "quantidade": entry["quantidade"],
                "bloqueio": entry["blocked"],
                "assunto": entry["assunto"],
                "previa": entry["corpo"],
                "reenvio_incerto": entry["aluno_id"] in unresolved,
            }
            for entry in plan
        ],
    })


@admin_required
def admin_requisicoes_email_enviar():
    """Explicit send. Never reached by merely opening the actions menu."""
    conn = get_db_connection()
    req_ids = _selected_request_ids(request.get_json(silent=True) or {})
    if not req_ids:
        return jsonify({"ok": False, "error": "Nenhuma requisição selecionada."}), 400

    plan, template, error_response, status_code = _email_plan_response(conn, req_ids)
    if error_response is not None:
        return error_response, status_code

    # Explicit acknowledgement that a previous unconfirmed attempt may already
    # have been delivered and a duplicate is acceptable for these students.
    payload = request.get_json(silent=True) or {}
    confirmed = _confirmed_resend_ids(payload)
    result = dispatch(conn, plan, template, confirmed_resend=confirmed)
    return jsonify({
        "ok": result["failed"] == 0 and result["held"] == 0,
        "mensagem": summarize(result),
        "enviados": result["sent"],
        "falhas": result["failed"],
        "ignorados": result["skipped"],
        "retidos": result["held"],
        "resultados": result["outcomes"],
    })


#: The largest id both engines bind (signed 64-bit).
_MAX_DATABASE_ID = 2**63 - 1


def _dismissal_generations(payload) -> dict[int, int] | None:
    """Request id -> the pending generation the page showed, or ``None``.

    Unlike the send selection, nothing is silently dropped: a dismissal is all
    or nothing, so an ambiguous selection is refused whole.
    """
    raw = payload.get("sinalizacoes") if isinstance(payload, dict) else None
    if not isinstance(raw, list) or not 0 < len(raw) <= 500:
        return None
    generations: dict[int, int] = {}
    for item in raw:
        if not isinstance(item, dict):
            return None
        req_id, event_id = item.get("requisicao_id"), item.get("evento_id")
        # ``type(...) is int`` also refuses booleans and numeric strings; the
        # bound keeps a value the database cannot bind from becoming a 500.
        if not all(type(value) is int and 0 < value <= _MAX_DATABASE_ID for value in (req_id, event_id)):
            return None
        if req_id in generations or event_id in generations.values():
            return None
        generations[req_id] = event_id
    return generations


@admin_required
def admin_requisicoes_email_desmarcar():
    """Withdraw the pending-email flag of the selected decisions. Sends nothing."""
    generations = _dismissal_generations(request.get_json(silent=True))
    if generations is None:
        return jsonify({"ok": False, "motivo": "selecao_invalida"}), 400
    conn = get_db_connection()
    try:
        dismissed = dismiss_pending_events(conn, generations)
    except EmailFlagDismissalStale as exc:
        return jsonify({
            "ok": False,
            "motivo": "desatualizada",
            "desatualizadas": exc.requisicao_ids,
        }), 409
    logger.info(
        "event=request_email_flag_dismissed admin_id=%s request_ids=%s generation_ids=%s",
        session.get("user_id"), sorted(generations), sorted(generations.values()),
    )
    flash("Sinalização de e-mail removida. Nenhum e-mail foi enviado.", "success")
    return jsonify({"ok": True, "desmarcadas": dismissed})


bp_admin_requisicoes = Blueprint("admin_requisicoes_blueprint", __name__)

LEGACY_ROUTE_SPECS = configure_legacy_routes(
    bp_admin_requisicoes,
    (
        LegacyRouteSpec(
            "/admin/importar_requisicoes",
            "admin_importar_requisicoes",
            admin_importar_requisicoes,
            ("GET", "POST"),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes",
            "admin_requisicoes",
            admin_requisicoes,
            ("GET",),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes/nova",
            "admin_nova_requisicao",
            admin_nova_requisicao,
            ("GET", "POST"),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes/<int:req_id>/editar",
            "admin_editar_requisicao",
            admin_editar_requisicao,
            ("POST",),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes/<int:req_id>/excluir",
            "admin_excluir_requisicao",
            admin_excluir_requisicao,
            ("POST",),
        ),
        LegacyRouteSpec(
            "/admin/requisicao/<int:req_id>",
            "admin_detalhes_requisicao",
            admin_detalhes_requisicao,
            ("GET",),
        ),
        LegacyRouteSpec(
            "/admin/api/requisicao/<int:req_id>",
            "admin_api_requisicao",
            admin_api_requisicao,
            ("GET",),
        ),
        LegacyRouteSpec(
            "/admin/api/aluno/<int:aluno_id>/requisicao-scope",
            "admin_api_aluno_requisicao_scope",
            admin_api_aluno_requisicao_scope,
            ("GET",),
        ),
        LegacyRouteSpec(
            "/admin/processar_requisicao/<int:req_id>",
            "admin_processar_requisicao",
            admin_processar_requisicao,
            ("GET", "POST"),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes/email/preview",
            "admin_requisicoes_email_preview",
            admin_requisicoes_email_preview,
            ("POST",),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes/email/enviar",
            "admin_requisicoes_email_enviar",
            admin_requisicoes_email_enviar,
            ("POST",),
        ),
        LegacyRouteSpec(
            "/admin/requisicoes/email/desmarcar",
            "admin_requisicoes_email_desmarcar",
            admin_requisicoes_email_desmarcar,
            ("POST",),
        ),
    ),
)


__all__ = [
    "ALLOWED_EXCEL",
    "LEGACY_ROUTE_SPECS",
    "admin_api_aluno_requisicao_scope",
    "admin_api_requisicao",
    "admin_detalhes_requisicao",
    "admin_editar_requisicao",
    "admin_excluir_requisicao",
    "admin_importar_requisicoes",
    "admin_nova_requisicao",
    "admin_processar_requisicao",
    "admin_requisicoes",
    "admin_requisicoes_email_desmarcar",
    "admin_requisicoes_email_enviar",
    "admin_requisicoes_email_preview",
    "bp_admin_requisicoes",
    "_append_requisicao_arquivos",
    "_get_admin_requisicao_scope_for_aluno",
    "_list_admin_requisicao_alunos",
    "_normalize_requisicao_data_evento",
]
