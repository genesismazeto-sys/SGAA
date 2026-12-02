from __future__ import annotations

import json
import hashlib
import re
import sqlite3

from app.prod1_comprovantes_ddl import COMPROVANTES_V4_SCHEMA_OBJECTS_SQL
from app.prod1_arquivos_ddl import ARQUIVOS_V5_SCHEMA_OBJECTS_SQL, ARQUIVOS_V5_TABLE_SQL
from app.prod1_presets_ddl import (
    CONFIGURACOES_PRESETS_DEFAULT_INDEX_SQL,
    CONFIGURACOES_PRESETS_TABLE_SQL,
)
from app.prod1_notifications_ddl import NOTIFICATIONS_V7_SCHEMA_OBJECTS_SQL
from app.prod1_password_foundation_ddl import (
    SENHA_TOKENS_USER_PURPOSE_INDEX_SQL,
)
from app.prod1_credential_pending_ddl import USUARIO_CREDENCIAIS_V11_TABLE_SQL
from app.prod1_access_delivery_ddl import SENHA_TOKENS_V10_TABLE_SQL
from app.prod1_extension_hours_ddl import (
    CURSOS_V12_TABLE_SQL,
    MATRIZES_ATIVIDADES_V12_TABLE_SQL,
)
from app.prod1_images_ddl import IMAGES_V13_SCHEMA_OBJECTS_SQL
from app.prod1_storage_ddl import STORAGE_V14_SCHEMA_OBJECTS_SQL
from app.prod1_document_custody_ddl import (
    DOCUMENT_CUSTODY_V15_DETAILS_JSON,
    DOCUMENT_CUSTODY_V15_SCHEMA_OBJECTS_SQL,
)
from app.prod1_ephemeral_state_ddl import (
    EPHEMERAL_STATE_V16_DETAILS_JSON,
    EPHEMERAL_STATE_V16_SCHEMA_OBJECTS_SQL,
)
from app.prod1_request_reclassification_ddl import (
    REQUEST_RECLASSIFICATION_V17_DETAILS_JSON,
    REQUEST_RECLASSIFICATION_V17_SCHEMA_OBJECTS_SQL,
)
from app.prod1_return_notifications_ddl import (
    RETURN_NOTIFICATIONS_V18_SCHEMA_OBJECTS_SQL,
    RETURN_NOTIFICATIONS_V18_MARKER_SQL,
)
from app.prod1_document_templates_ddl import (
    DOCUMENT_TEMPLATES_V19_MARKER_SQL,
    DOCUMENT_TEMPLATES_V19_SCHEMA_OBJECTS_SQL,
)
from app.prod1_admin_file_formats_ddl import (
    ADMIN_FILE_FORMATS_V20_MARKER_SQL,
    ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS_SQL,
)

SCHEMA_EPOCH = "prod-1"
SCHEMA_VERSION = 20
BASELINE_MARKER = "first_production_baseline"
NORMA_REMOVAL_MARKER = "remove_norma_domain"
MATRIX_VERSION_REMOVAL_MARKER = "remove_matrix_version_metadata"
COMPROVANTES_GOOGLE_DRIVE_MARKER = "comprovantes_google_drive_cutover"
ARQUIVOS_GOOGLE_DRIVE_MARKER = "arquivos_google_drive_cutover"
STUDENT_MATRIX_AUTHORITY_MARKER = "student_matrix_authority"
REQUEST_EMAIL_NOTIFICATIONS_MARKER = "request_email_notifications"
PASSWORD_FOUNDATION_MARKER = "password_foundation"
ACCESS_STATUS_MARKER = "access_status"
ACCESS_DELIVERY_MARKER = "access_delivery"
CREDENTIAL_PENDING_MARKER = "credential_pending"
EXTENSION_HOURS_DEFAULT_MARKER = "extension_hours_default"
IMAGE_STORAGE_MARKER = "image_storage"
CANONICAL_STORAGE_MARKER = "canonical_storage"
CANONICAL_DOCUMENT_CUSTODY_MARKER = "canonical_document_custody"
EPHEMERAL_STATE_MARKER = "ephemeral_state"
REQUEST_RECLASSIFICATION_MARKER = "request_reclassification"
RETURN_NOTIFICATIONS_MARKER = "return_notifications"
DOCUMENT_TEMPLATES_MARKER = "document_templates"
ADMIN_FILE_FORMATS_MARKER = "admin_file_formats"
LATEST_MIGRATION_MARKER = ADMIN_FILE_FORMATS_MARKER
REQUEST_STATUSES = (
    "Pendente", "Deferida", "Deferida Parcialmente",
    "Indeferida", "Devolvida", "Encerrada",
)

EXPECTED_TABLES = frozenset({
    "admin_alertas", "admin_arquivos", "admin_import_previews", "alunos", "alunos_foto",
    "atividade_base", "auth_throttle_events",
    "atividade_transicao", "atividade_versao", "atividade_versao_modelos", "backup_logs", "cloud_accounts",
    "cloud_drive_settings", "configuracoes_acesso", "configuracoes_app",
    "configuracoes_backup", "configuracoes_presets", "cursos", "email_envios",
    "grupos_def", "matriz_atividade_versao_item", "matrizes_atividades",
    "mensagens_editaveis", "modelo_documento_arquivos", "reportes", "reportes_captura",
    "requisicao_alerta_receipts", "requisicao_arquivos",
    "requisicao_email_eventos", "requisicoes",
    "schema_migrations", "senha_tokens", "storage_objects",
    "storage_upload_intents", "storage_worker_status", "turmas", "usuario_credenciais",
    "usuarios", "usuarios_foto", "usuarios_permissoes_acesso",
})
LEGACY_TABLES = frozenset({"atividades", "atividade_legacy_map", "matrizes_atividades_itens"})
LEGACY_INDEXES = frozenset({
    "idx_atividade_legacy_map_base", "idx_matriz_itens_matriz",
    "idx_matriz_itens_atividade", "idx_reqs_atividade",
})


class Prod1SchemaError(RuntimeError):
    """Database is neither empty nor a valid SGAA prod-1 database."""


# The credential table is the v11 form, the token table the v10 form; the
# token index is unchanged since v8.  Composed here so the head schema has
# exactly one authority per object.
_PASSWORD_FOUNDATION_HEAD_SQL = ";\n".join(
    (
        USUARIO_CREDENCIAIS_V11_TABLE_SQL,
        SENHA_TOKENS_V10_TABLE_SQL,
        SENHA_TOKENS_USER_PURPOSE_INDEX_SQL,
    )
)


PROD1_SCHEMA_SQL = r"""
CREATE TABLE schema_migrations (
 version INTEGER PRIMARY KEY, name TEXT NOT NULL, schema_epoch TEXT NOT NULL,
 applied_at TEXT NOT NULL DEFAULT (datetime('now')), details_json TEXT
);
CREATE TABLE usuarios (
 id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
 senha TEXT NOT NULL, tipo TEXT NOT NULL CHECK(tipo IN ('admin','aluno')),
 nivel_acesso TEXT NOT NULL DEFAULT 'administrativo', foto_perfil TEXT
);
CREATE TABLE configuracoes_acesso (nivel_acesso TEXT PRIMARY KEY, senha_padrao TEXT NOT NULL);
CREATE TABLE usuarios_permissoes_acesso (
 usuario_id INTEGER NOT NULL, recurso TEXT NOT NULL, escopo TEXT NOT NULL,
 PRIMARY KEY(usuario_id,recurso),
 FOREIGN KEY(usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE ON UPDATE CASCADE
);
CREATE TABLE configuracoes_app (
 chave TEXT PRIMARY KEY, valor TEXT NOT NULL,
 atualizado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
__PASSWORD_FOUNDATION_V8_SCHEMA_OBJECTS__;
CREATE TABLE configuracoes_backup (
 chave TEXT PRIMARY KEY, valor TEXT NOT NULL,
 atualizado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
__CONFIGURACOES_PRESETS_TABLE__;
CREATE TABLE cloud_accounts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, account_email TEXT,
 token_json TEXT NOT NULL, connected_at TEXT DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT, active INTEGER DEFAULT 1
);
CREATE TABLE backup_logs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT, file_name TEXT, file_size INTEGER,
 status TEXT, error_message TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE cloud_drive_settings (
 id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL UNIQUE, folder_id TEXT,
 folder_name TEXT, folder_path_label TEXT, drive_id TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE mensagens_editaveis (
 chave TEXT PRIMARY KEY, texto TEXT NOT NULL,
 atualizado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
__CURSOS_V12_TABLE__;
__MATRIZES_ATIVIDADES_V12_TABLE__;
CREATE TABLE turmas (
 id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL UNIQUE, turno TEXT,
 status TEXT NOT NULL DEFAULT 'Ativa' CHECK(status IN ('Ativa','Inativa')),
 numero INTEGER NOT NULL, curso_id INTEGER NOT NULL, ano_inicio INTEGER NOT NULL,
 semestre_inicio INTEGER NOT NULL CHECK(semestre_inicio IN (1,2)), codigo TEXT NOT NULL UNIQUE,
 matriz_id INTEGER, ano_fim INTEGER, semestre_fim INTEGER CHECK(semestre_fim IN (1,2)),
 FOREIGN KEY(curso_id) REFERENCES cursos(id) ON DELETE RESTRICT,
 FOREIGN KEY(matriz_id) REFERENCES matrizes_atividades(id) ON DELETE RESTRICT,
 UNIQUE(curso_id,numero)
);
CREATE TABLE alunos (
 id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id INTEGER UNIQUE, nome TEXT NOT NULL,
 matricula TEXT UNIQUE NOT NULL, email TEXT UNIQUE, turma_id INTEGER, matriz_id INTEGER, foto_perfil TEXT,
 status TEXT DEFAULT 'Ativo' CHECK(status IN ('Ativo','Inativo')),
 FOREIGN KEY(usuario_id) REFERENCES usuarios(id) ON DELETE SET NULL ON UPDATE CASCADE,
 FOREIGN KEY(turma_id) REFERENCES turmas(id) ON DELETE RESTRICT ON UPDATE CASCADE,
 FOREIGN KEY(matriz_id) REFERENCES matrizes_atividades(id) ON DELETE RESTRICT ON UPDATE CASCADE
);
CREATE TABLE grupos_def (
 tipo_atividade TEXT NOT NULL CHECK(tipo_atividade IN ('Acadêmica Complementar','Extensão Universitária')),
 numero INTEGER NOT NULL CHECK(numero>0), descricao TEXT,
 PRIMARY KEY(tipo_atividade,numero)
);
CREATE TABLE atividade_base (
 id INTEGER PRIMARY KEY AUTOINCREMENT, nome_conceito TEXT NOT NULL UNIQUE, descricao TEXT,
 status TEXT NOT NULL DEFAULT 'ativo' CHECK(status IN ('ativo','inativo')),
 created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE atividade_versao (
 id INTEGER PRIMARY KEY AUTOINCREMENT, atividade_base_id INTEGER NOT NULL,
 eixo TEXT NOT NULL CHECK(eixo IN ('AAC','AEU')), grupo TEXT,
 ch_por_evento REAL CHECK(ch_por_evento IS NULL OR ch_por_evento>=0),
 limite_semestre REAL CHECK(limite_semestre IS NULL OR limite_semestre>=0),
 limite_total REAL CHECK(limite_total IS NULL OR limite_total>=0),
 observacao_aluno TEXT, observacao_admin TEXT,
 documentos_json TEXT CHECK(documentos_json IS NULL OR json_valid(documentos_json)),
 vigencia_inicio TEXT, vigencia_fim TEXT,
 numero_versao INTEGER NOT NULL DEFAULT 1 CHECK(numero_versao>=1),
 status TEXT NOT NULL DEFAULT 'rascunho' CHECK(status IN ('rascunho','ativa','inativa','descontinuada','substituida')),
 versao_anterior_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(atividade_base_id) REFERENCES atividade_base(id) ON DELETE RESTRICT,
 FOREIGN KEY(versao_anterior_id) REFERENCES atividade_versao(id) ON DELETE RESTRICT,
 UNIQUE(atividade_base_id,numero_versao), UNIQUE(id,atividade_base_id)
);
CREATE TABLE atividade_transicao (
 id INTEGER PRIMARY KEY AUTOINCREMENT, from_atividade_versao_id INTEGER,
 to_atividade_versao_id INTEGER,
 tipo_transicao TEXT NOT NULL CHECK(tipo_transicao IN ('mesmo_eixo','aac_para_aeu','nova_aeu','descontinuada','sem_transicao')),
 justificativa TEXT, observacao_admin TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(from_atividade_versao_id) REFERENCES atividade_versao(id) ON DELETE RESTRICT,
 FOREIGN KEY(to_atividade_versao_id) REFERENCES atividade_versao(id) ON DELETE RESTRICT,
 CHECK(from_atividade_versao_id IS NOT NULL OR to_atividade_versao_id IS NOT NULL),
 CHECK(from_atividade_versao_id IS NULL OR to_atividade_versao_id IS NULL OR from_atividade_versao_id<>to_atividade_versao_id)
);
CREATE TABLE matriz_atividade_versao_item (
 id INTEGER PRIMARY KEY AUTOINCREMENT, matriz_id INTEGER NOT NULL,
 atividade_base_id INTEGER NOT NULL, atividade_versao_id INTEGER NOT NULL,
 created_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(matriz_id) REFERENCES matrizes_atividades(id) ON DELETE CASCADE,
 FOREIGN KEY(atividade_base_id) REFERENCES atividade_base(id) ON DELETE RESTRICT,
 FOREIGN KEY(atividade_versao_id,atividade_base_id) REFERENCES atividade_versao(id,atividade_base_id) ON DELETE RESTRICT,
 UNIQUE(matriz_id,atividade_base_id), UNIQUE(matriz_id,atividade_versao_id)
);
CREATE TABLE requisicoes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, aluno_id INTEGER, atividade_versao_id INTEGER NOT NULL,
 data_solicitacao TEXT NOT NULL, data_evento TEXT NOT NULL,
 horas_solicitadas REAL NOT NULL CHECK(horas_solicitadas>=0), nome_evento TEXT,
 status TEXT NOT NULL CHECK(status IN ('Pendente','Deferida','Deferida Parcialmente','Indeferida','Devolvida','Encerrada')),
 horas_deferidas REAL CHECK(horas_deferidas IS NULL OR horas_deferidas>=0), observacao TEXT,
 data_processamento TEXT, admin_id INTEGER, aluno_update_notified_at TEXT,
 aluno_update_seen_at TEXT,
 regra_snapshot_json TEXT NOT NULL CHECK(json_valid(regra_snapshot_json) AND json_type(regra_snapshot_json)='object'),
 turma_id_snapshot INTEGER, turma_codigo_snapshot TEXT,
 FOREIGN KEY(aluno_id) REFERENCES alunos(id) ON DELETE SET NULL ON UPDATE CASCADE,
 FOREIGN KEY(atividade_versao_id) REFERENCES atividade_versao(id) ON DELETE RESTRICT ON UPDATE CASCADE,
 FOREIGN KEY(admin_id) REFERENCES usuarios(id) ON DELETE SET NULL ON UPDATE CASCADE
);
CREATE TABLE requisicao_arquivos (
 id INTEGER PRIMARY KEY AUTOINCREMENT, requisicao_id INTEGER NOT NULL, label TEXT,
 filename TEXT NOT NULL, criado_em TEXT DEFAULT (datetime('now')),
 provider TEXT NOT NULL DEFAULT 'local_legacy', remote_file_id TEXT,
 remote_parent_id TEXT, original_filename TEXT, mime_type TEXT, size_bytes INTEGER,
 sha256 TEXT, uploaded_at TEXT, uploader_user_id INTEGER, operation_key TEXT,
 storage_status TEXT NOT NULL DEFAULT 'legacy_active', failure_code TEXT,
 delete_previous_status TEXT, delete_started_at TEXT,
 FOREIGN KEY(requisicao_id) REFERENCES requisicoes(id) ON DELETE CASCADE,
 FOREIGN KEY(uploader_user_id) REFERENCES usuarios(id) ON DELETE RESTRICT ON UPDATE CASCADE
);
CREATE TABLE requisicao_alerta_receipts (
 id INTEGER PRIMARY KEY AUTOINCREMENT, requisicao_id INTEGER NOT NULL,
 usuario_id INTEGER NOT NULL, alert_kind TEXT NOT NULL,
 seen_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(requisicao_id) REFERENCES requisicoes(id) ON DELETE CASCADE ON UPDATE CASCADE,
 FOREIGN KEY(usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE ON UPDATE CASCADE,
 UNIQUE(requisicao_id,usuario_id,alert_kind)
);
CREATE TABLE reportes (
 id INTEGER PRIMARY KEY AUTOINCREMENT, aluno_id INTEGER NOT NULL, titulo TEXT NOT NULL,
 descricao TEXT NOT NULL, categoria TEXT NOT NULL DEFAULT 'Bug na plataforma',
 screenshot_filename TEXT, status TEXT NOT NULL DEFAULT 'Novo' CHECK(status IN ('Novo','Em análise','Resolvido')),
 criado_em TEXT NOT NULL DEFAULT (datetime('now')), atualizado_em TEXT NOT NULL DEFAULT (datetime('now')),
 admin_id INTEGER,
 FOREIGN KEY(aluno_id) REFERENCES alunos(id) ON DELETE CASCADE ON UPDATE CASCADE,
 FOREIGN KEY(admin_id) REFERENCES usuarios(id) ON DELETE SET NULL ON UPDATE CASCADE
);
__ARQUIVOS_V5_TABLE__;
CREATE TABLE admin_alertas (
 id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT, mensagem TEXT NOT NULL,
 bg_color TEXT NOT NULL DEFAULT '#eff6ff', border_color TEXT NOT NULL DEFAULT '#bfdbfe',
 visivel INTEGER NOT NULL DEFAULT 1 CHECK(visivel IN (0,1)), criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX idx_usuarios_email ON usuarios(email);
CREATE INDEX idx_usuarios_permissoes_usuario ON usuarios_permissoes_acesso(usuario_id);
CREATE INDEX idx_cloud_accounts_provider_active ON cloud_accounts(provider,active,id DESC);
CREATE INDEX idx_backup_logs_provider_created ON backup_logs(provider,created_at DESC,id DESC);
CREATE INDEX idx_turmas_status ON turmas(status); CREATE INDEX idx_turmas_curso ON turmas(curso_id);
__IMAGES_V13_SCHEMA_OBJECTS__;
CREATE INDEX idx_turmas_matriz ON turmas(matriz_id); CREATE INDEX idx_alunos_usuario_id ON alunos(usuario_id);
CREATE INDEX idx_alunos_matricula ON alunos(matricula); CREATE INDEX idx_alunos_email ON alunos(email);
CREATE INDEX idx_alunos_turma_id ON alunos(turma_id); CREATE INDEX idx_alunos_matriz_id ON alunos(matriz_id);
CREATE INDEX idx_atividade_versao_base ON atividade_versao(atividade_base_id);
CREATE INDEX idx_atividade_versao_eixo ON atividade_versao(eixo);
CREATE INDEX idx_atividade_versao_status ON atividade_versao(status); CREATE INDEX idx_atividade_transicao_from ON atividade_transicao(from_atividade_versao_id);
CREATE INDEX idx_atividade_transicao_to ON atividade_transicao(to_atividade_versao_id); CREATE INDEX idx_atividade_transicao_tipo ON atividade_transicao(tipo_transicao);
CREATE INDEX idx_matrizes_curso ON matrizes_atividades(curso_id); CREATE INDEX idx_matrizes_status ON matrizes_atividades(status);
CREATE INDEX idx_matriz_atividade_versao_item_matriz ON matriz_atividade_versao_item(matriz_id);
CREATE INDEX idx_matriz_atividade_versao_item_base ON matriz_atividade_versao_item(atividade_base_id);
CREATE INDEX idx_matriz_atividade_versao_item_versao ON matriz_atividade_versao_item(atividade_versao_id);
CREATE INDEX idx_reqs_aluno ON requisicoes(aluno_id); CREATE INDEX idx_reqs_status ON requisicoes(status);
CREATE INDEX idx_requisicoes_atividade_versao_id ON requisicoes(atividade_versao_id);
CREATE INDEX idx_reqs_aluno_update_pending ON requisicoes(aluno_id,aluno_update_seen_at,aluno_update_notified_at);
CREATE INDEX idx_req_arquivos_req ON requisicao_arquivos(requisicao_id);
CREATE INDEX idx_req_alert_receipts_user_kind ON requisicao_alerta_receipts(usuario_id,alert_kind);
CREATE INDEX idx_req_alert_receipts_req ON requisicao_alerta_receipts(requisicao_id);
CREATE INDEX idx_reportes_aluno_id ON reportes(aluno_id); CREATE INDEX idx_reportes_status ON reportes(status);
CREATE INDEX idx_reportes_criado_em ON reportes(criado_em); CREATE INDEX idx_admin_alertas_visivel ON admin_alertas(visivel);

CREATE TRIGGER trg_atividade_versao_prev_same_eixo_insert BEFORE INSERT ON atividade_versao
FOR EACH ROW WHEN NEW.versao_anterior_id IS NOT NULL AND EXISTS(SELECT 1 FROM atividade_versao p WHERE p.id=NEW.versao_anterior_id AND p.eixo<>NEW.eixo)
BEGIN SELECT RAISE(ABORT,'Mudança de eixo exige atividade_transicao'); END;
CREATE TRIGGER trg_atividade_versao_prev_same_eixo_update BEFORE UPDATE OF versao_anterior_id,eixo ON atividade_versao
FOR EACH ROW WHEN NEW.versao_anterior_id IS NOT NULL AND EXISTS(SELECT 1 FROM atividade_versao p WHERE p.id=NEW.versao_anterior_id AND p.eixo<>NEW.eixo)
BEGIN SELECT RAISE(ABORT,'Mudança de eixo exige atividade_transicao'); END;
CREATE TRIGGER trg_atividade_transicao_aac_para_aeu_insert BEFORE INSERT ON atividade_transicao
FOR EACH ROW WHEN NEW.tipo_transicao='aac_para_aeu' BEGIN
 SELECT CASE WHEN NEW.justificativa IS NULL OR TRIM(NEW.justificativa)='' THEN RAISE(ABORT,'Transição aac_para_aeu exige justificativa') END;
 SELECT CASE WHEN NEW.from_atividade_versao_id IS NULL OR NEW.to_atividade_versao_id IS NULL THEN RAISE(ABORT,'Transição aac_para_aeu exige from/to atividade_versao') END;
 SELECT CASE WHEN (SELECT eixo FROM atividade_versao WHERE id=NEW.from_atividade_versao_id)<>'AAC' OR (SELECT eixo FROM atividade_versao WHERE id=NEW.to_atividade_versao_id)<>'AEU' THEN RAISE(ABORT,'Transição aac_para_aeu exige eixo AAC -> AEU') END;
END;
CREATE TRIGGER trg_atividade_transicao_aac_para_aeu_update BEFORE UPDATE OF tipo_transicao,justificativa,from_atividade_versao_id,to_atividade_versao_id ON atividade_transicao
FOR EACH ROW WHEN NEW.tipo_transicao='aac_para_aeu' BEGIN
 SELECT CASE WHEN NEW.justificativa IS NULL OR TRIM(NEW.justificativa)='' THEN RAISE(ABORT,'Transição aac_para_aeu exige justificativa') END;
 SELECT CASE WHEN NEW.from_atividade_versao_id IS NULL OR NEW.to_atividade_versao_id IS NULL THEN RAISE(ABORT,'Transição aac_para_aeu exige from/to atividade_versao') END;
 SELECT CASE WHEN (SELECT eixo FROM atividade_versao WHERE id=NEW.from_atividade_versao_id)<>'AAC' OR (SELECT eixo FROM atividade_versao WHERE id=NEW.to_atividade_versao_id)<>'AEU' THEN RAISE(ABORT,'Transição aac_para_aeu exige eixo AAC -> AEU') END;
END;
CREATE TRIGGER trg_requisicoes_snapshot_immutable
BEFORE UPDATE OF atividade_versao_id,regra_snapshot_json ON requisicoes
FOR EACH ROW WHEN NEW.atividade_versao_id<>OLD.atividade_versao_id OR NEW.regra_snapshot_json<>OLD.regra_snapshot_json
BEGIN SELECT RAISE(ABORT,'request snapshot authority is immutable'); END;
__COMPROVANTES_V4_SCHEMA_OBJECTS__
__ARQUIVOS_V5_SCHEMA_OBJECTS__
__CONFIGURACOES_PRESETS_DEFAULT_INDEX__;
__NOTIFICATIONS_V7_SCHEMA_OBJECTS__
__STORAGE_V14_SCHEMA_OBJECTS__
__DOCUMENT_CUSTODY_V15_SCHEMA_OBJECTS__
__EPHEMERAL_STATE_V16_SCHEMA_OBJECTS__
__REQUEST_RECLASSIFICATION_V17_SCHEMA_OBJECTS__
__RETURN_NOTIFICATIONS_V18_SCHEMA_OBJECTS__
__DOCUMENT_TEMPLATES_V19_SCHEMA_OBJECTS__
__ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS__

INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(1,'first_production_baseline','prod-1','{"schema_epoch":"prod-1"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(2,'remove_norma_domain','prod-1','{"schema_epoch":"prod-1","removed_domain":"norma"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(3,'remove_matrix_version_metadata','prod-1','{"schema_epoch":"prod-1","removed_fields":["matrizes_atividades.versao","matrizes_atividades.matriz_origem_id"]}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(4,'comprovantes_google_drive_cutover','prod-1','{"schema_epoch":"prod-1","storage_provider":"google","legacy_provider":"local_legacy"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(5,'arquivos_google_drive_cutover','prod-1','{"schema_epoch":"prod-1","storage_provider":"google","legacy_provider":"local_legacy"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(6,'student_matrix_authority','prod-1','{"schema_epoch":"prod-1","authority":"alunos.matriz_id","turma_matrix_semantics":"optional_default"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(7,'request_email_notifications','prod-1','{"schema_epoch":"prod-1","outbox":"email_envios","decision_events":"requisicao_email_eventos","backfill":"none"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(8,'password_foundation','prod-1','{"schema_epoch":"prod-1","credential_state":"usuario_credenciais","password_tokens":"senha_tokens","legacy_backfill":"current_default_match"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(9,'access_status','prod-1','{"schema_epoch":"prod-1","access_status":"usuario_credenciais.acesso_ativo","backfill":"all_existing_credentials_active"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(10,'access_delivery','prod-1','{"schema_epoch":"prod-1","access_delivery":"senha_tokens.sent_at","backfill":"none_no_durable_send_evidence_predates_v10"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(11,'credential_pending','prod-1','{"schema_epoch":"prod-1","credential_state":"pending|default|personal","legacy_backfill":"authentication_preserving","retired_setting":"default_passwords_enabled"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(12,'extension_hours_default','prod-1','{"schema_epoch":"prod-1","extension_hours_default":160,"columns":["cursos.total_horas_aeu","matrizes_atividades.horas_extensao_obrigatorias"],"backfill":"none_stored_values_kept"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(13,'image_storage','prod-1','{"schema_epoch":"prod-1","image_storage":"database","tables":["usuarios_foto","alunos_foto","reportes_captura"],"legacy_columns":["usuarios.foto_perfil","alunos.foto_perfil","reportes.screenshot_filename"],"backfill":"none_one_shot_importer"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(14,'canonical_storage','prod-1','{"schema_epoch":"prod-1","canonical_storage":"supabase","drive":"async_mirror","tables":["storage_objects","storage_upload_intents","storage_worker_status"],"columns":["requisicao_arquivos.storage_object_id","admin_arquivos.storage_object_id"],"backfill":"none","runtime_switch":"none"}');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(15,'canonical_document_custody','prod-1','__DOCUMENT_CUSTODY_V15_DETAILS__');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(16,'ephemeral_state','prod-1','__EPHEMERAL_STATE_V16_DETAILS__');
INSERT INTO schema_migrations(version,name,schema_epoch,details_json)
VALUES(17,'request_reclassification','prod-1','__REQUEST_RECLASSIFICATION_V17_DETAILS__');
__RETURN_NOTIFICATIONS_V18_MARKER__
__DOCUMENT_TEMPLATES_V19_MARKER__
__ADMIN_FILE_FORMATS_V20_MARKER__
PRAGMA user_version=20;
""".replace(
    "__CONFIGURACOES_PRESETS_TABLE__", CONFIGURACOES_PRESETS_TABLE_SQL
).replace(
    "__CONFIGURACOES_PRESETS_DEFAULT_INDEX__", CONFIGURACOES_PRESETS_DEFAULT_INDEX_SQL
).replace(
    "__NOTIFICATIONS_V7_SCHEMA_OBJECTS__", NOTIFICATIONS_V7_SCHEMA_OBJECTS_SQL
).replace(
    "__COMPROVANTES_V4_SCHEMA_OBJECTS__", COMPROVANTES_V4_SCHEMA_OBJECTS_SQL
).replace(
    "__ARQUIVOS_V5_TABLE__;", ARQUIVOS_V5_TABLE_SQL
).replace(
    "__ARQUIVOS_V5_SCHEMA_OBJECTS__", ARQUIVOS_V5_SCHEMA_OBJECTS_SQL
).replace(
    "__PASSWORD_FOUNDATION_V8_SCHEMA_OBJECTS__", _PASSWORD_FOUNDATION_HEAD_SQL
).replace(
    "__CURSOS_V12_TABLE__", CURSOS_V12_TABLE_SQL
).replace(
    "__MATRIZES_ATIVIDADES_V12_TABLE__", MATRIZES_ATIVIDADES_V12_TABLE_SQL
).replace(
    "__IMAGES_V13_SCHEMA_OBJECTS__", IMAGES_V13_SCHEMA_OBJECTS_SQL
).replace(
    "__STORAGE_V14_SCHEMA_OBJECTS__", STORAGE_V14_SCHEMA_OBJECTS_SQL
).replace(
    "__DOCUMENT_CUSTODY_V15_SCHEMA_OBJECTS__", DOCUMENT_CUSTODY_V15_SCHEMA_OBJECTS_SQL
).replace(
    "__DOCUMENT_CUSTODY_V15_DETAILS__", DOCUMENT_CUSTODY_V15_DETAILS_JSON
).replace(
    "__EPHEMERAL_STATE_V16_SCHEMA_OBJECTS__", EPHEMERAL_STATE_V16_SCHEMA_OBJECTS_SQL
).replace(
    "__EPHEMERAL_STATE_V16_DETAILS__", EPHEMERAL_STATE_V16_DETAILS_JSON
).replace(
    "__REQUEST_RECLASSIFICATION_V17_SCHEMA_OBJECTS__", REQUEST_RECLASSIFICATION_V17_SCHEMA_OBJECTS_SQL
).replace(
    "__REQUEST_RECLASSIFICATION_V17_DETAILS__", REQUEST_RECLASSIFICATION_V17_DETAILS_JSON
).replace(
    "__RETURN_NOTIFICATIONS_V18_SCHEMA_OBJECTS__", RETURN_NOTIFICATIONS_V18_SCHEMA_OBJECTS_SQL
).replace(
    "__RETURN_NOTIFICATIONS_V18_MARKER__", RETURN_NOTIFICATIONS_V18_MARKER_SQL
).replace(
    "__DOCUMENT_TEMPLATES_V19_SCHEMA_OBJECTS__", DOCUMENT_TEMPLATES_V19_SCHEMA_OBJECTS_SQL
).replace(
    "__DOCUMENT_TEMPLATES_V19_MARKER__", DOCUMENT_TEMPLATES_V19_MARKER_SQL
).replace(
    "__ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS__", ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS_SQL
).replace(
    "__ADMIN_FILE_FORMATS_V20_MARKER__", ADMIN_FILE_FORMATS_V20_MARKER_SQL
)


#: The head script without the v20 statements (one contiguous block: the two
#: ARQUIVOS custody triggers and the two storage-table rebuilds) and migration
#: row 20: the frozen v19 object authority.
assert PROD1_SCHEMA_SQL.count(ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS_SQL) == 1
_PRE_V20_SCHEMA_SQL = PROD1_SCHEMA_SQL.replace(ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS_SQL, "", 1).replace(
    ADMIN_FILE_FORMATS_V20_MARKER_SQL, "", 1
).replace("PRAGMA user_version=20;", "PRAGMA user_version=19;", 1)


#: The head script without the v19 additions (two tables, one index, three
#: triggers and migration row 19, each one contiguous block): the frozen v18
#: object authority.
assert PROD1_SCHEMA_SQL.count(DOCUMENT_TEMPLATES_V19_SCHEMA_OBJECTS_SQL) == 1
_PRE_V19_SCHEMA_SQL = _PRE_V20_SCHEMA_SQL.replace(DOCUMENT_TEMPLATES_V19_SCHEMA_OBJECTS_SQL, "", 1).replace(
    DOCUMENT_TEMPLATES_V19_MARKER_SQL, "", 1
).replace("PRAGMA user_version=19;", "PRAGMA user_version=18;", 1)

_PRE_V18_SCHEMA_SQL = _PRE_V19_SCHEMA_SQL.replace(RETURN_NOTIFICATIONS_V18_SCHEMA_OBJECTS_SQL, "", 1).replace(
    RETURN_NOTIFICATIONS_V18_MARKER_SQL, "", 1
).replace("PRAGMA user_version=18;", "PRAGMA user_version=17;", 1)

#: The head script without the v17 statements: the frozen v16 object authority
#: (used by the test-only v17 -> v16 inverse).  v17 drops and recreates one
#: trigger in one contiguous block, so removing it leaves the v16 trigger.
assert PROD1_SCHEMA_SQL.count(REQUEST_RECLASSIFICATION_V17_SCHEMA_OBJECTS_SQL) == 1
_PRE_V17_SCHEMA_SQL = _PRE_V18_SCHEMA_SQL.replace(REQUEST_RECLASSIFICATION_V17_SCHEMA_OBJECTS_SQL, "", 1)

#: The head script without the v16 (and v17) additions: the frozen v15 object
#: authority (used by the test-only v16 -> v15 inverse).  v16 only adds two
#: tables and their indexes, one contiguous block.
assert _PRE_V17_SCHEMA_SQL.count(EPHEMERAL_STATE_V16_SCHEMA_OBJECTS_SQL) == 1
_PRE_V16_SCHEMA_SQL = _PRE_V17_SCHEMA_SQL.replace(EPHEMERAL_STATE_V16_SCHEMA_OBJECTS_SQL, "", 1)

#: The head script without the v15 (and v16) additions: the frozen v14 object
#: authority (used by the test-only v15 -> v14 inverse).  v15 replaces the
#: request custody triggers and rebuilds ``admin_arquivos``; its statements are
#: one contiguous block, so removing it yields the published v14 objects exactly.
assert _PRE_V16_SCHEMA_SQL.count(DOCUMENT_CUSTODY_V15_SCHEMA_OBJECTS_SQL) == 1
_PRE_V15_SCHEMA_SQL = _PRE_V16_SCHEMA_SQL.replace(DOCUMENT_CUSTODY_V15_SCHEMA_OBJECTS_SQL, "", 1)

#: The head script without the v14 (and v15) additions.  The v3 -> v4 and
#: v4 -> v5 rebuilds of ``requisicao_arquivos`` / ``admin_arquivos`` predate
#: v14 and must recreate those tables WITHOUT ``storage_object_id`` (v14 adds
#: that column itself) and with their v4 / v5 custody triggers (v15 replaces
#: them itself), so the pre-v14 DDL is the head DDL minus exactly the v15 and
#: v14 statements.  Their frozen v4 / v5 digests prove the result.
assert _PRE_V15_SCHEMA_SQL.count(STORAGE_V14_SCHEMA_OBJECTS_SQL) == 1
_PRE_V14_SCHEMA_SQL = _PRE_V15_SCHEMA_SQL.replace(STORAGE_V14_SCHEMA_OBJECTS_SQL, "", 1)


def _probe_object_sql(script: str, kind: str, name: str) -> str:
    probe = sqlite3.connect(":memory:")
    try:
        probe.executescript(script)
        row = probe.execute(
            "SELECT sql FROM sqlite_master WHERE type=? AND name=?", (kind, name)
        ).fetchone()
        if not row or not row[0]:
            raise Prod1SchemaError(f"canonical schema object missing: {kind} {name}")
        return str(row[0])
    finally:
        probe.close()


def canonical_prod1_object_sql(kind: str, name: str) -> str:
    """Return DDL from the single canonical current schema authority."""
    return _probe_object_sql(PROD1_SCHEMA_SQL, kind, name)


def canonical_prod1_pre_v17_object_sql(kind: str, name: str) -> str:
    """DDL of the same authority before the v17 statements (the frozen v16 objects)."""
    return _probe_object_sql(_PRE_V17_SCHEMA_SQL, kind, name)


def canonical_prod1_pre_v18_object_sql(kind: str, name: str) -> str:
    """Frozen v17 object authority, before the return notification CHECK."""
    return _probe_object_sql(_PRE_V18_SCHEMA_SQL, kind, name)


def canonical_prod1_pre_v19_object_sql(kind: str, name: str) -> str:
    """Frozen v18 object authority, before the document-template tables."""
    return _probe_object_sql(_PRE_V19_SCHEMA_SQL, kind, name)


def canonical_prod1_pre_v16_object_sql(kind: str, name: str) -> str:
    """DDL of the same authority before the v16 additions (the frozen v15 objects)."""
    return _probe_object_sql(_PRE_V16_SCHEMA_SQL, kind, name)


def canonical_prod1_pre_v15_object_sql(kind: str, name: str) -> str:
    """DDL of the same authority before the v15 additions (the frozen v14 objects)."""
    return _probe_object_sql(_PRE_V15_SCHEMA_SQL, kind, name)


def canonical_prod1_pre_v14_object_sql(kind: str, name: str) -> str:
    """DDL of the same authority before the v14 additions (v4 / v5 rebuilds)."""
    return _probe_object_sql(_PRE_V14_SCHEMA_SQL, kind, name)


def _names(conn: sqlite3.Connection, kind: str) -> set[str]:
    return {str(row[0]) for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%'", (kind,)
    )}


def _user_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _marker(conn: sqlite3.Connection):
    if "schema_migrations" not in _names(conn, "table"):
        return None
    cols = {str(row[1]) for row in conn.execute("PRAGMA table_info(schema_migrations)")}
    if not {"version", "name", "schema_epoch"} <= cols:
        return None
    return [(int(r[0]), str(r[1]), str(r[2])) for r in conn.execute(
        "SELECT version,name,schema_epoch FROM schema_migrations ORDER BY version"
    )]


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def _normalize_schema_sql(value: str | None) -> str | None:
    """Normalize formatting while preserving every schema-relevant token."""
    if value is None:
        return None
    return re.sub(r"\s+", " ", value.strip().rstrip(";")).strip()


def _physical_schema_signature(conn: sqlite3.Connection) -> dict[str, object]:
    """Return a deterministic semantic signature of the SQLite schema.

    The reference signature is generated from ``PROD1_SCHEMA_SQL`` itself, so
    bootstrap and validation cannot silently acquire independent authorities.
    """
    objects = conn.execute(
        """SELECT type,name,tbl_name,sql
             FROM sqlite_master
            WHERE type IN ('table','index','trigger')
              AND name NOT LIKE 'sqlite_%'
         ORDER BY type,name"""
    ).fetchall()
    tables = sorted(str(row[1]) for row in objects if row[0] == "table")
    table_details: dict[str, object] = {}
    for table in tables:
        quoted = _quote_identifier(table)
        columns = [
            tuple(row)
            for row in conn.execute(f"PRAGMA table_xinfo({quoted})").fetchall()
        ]
        foreign_keys = [
            tuple(row)
            for row in conn.execute(f"PRAGMA foreign_key_list({quoted})").fetchall()
        ]
        indexes = []
        for index_row in conn.execute(f"PRAGMA index_list({quoted})").fetchall():
            index_name = str(index_row[1])
            index_quoted = _quote_identifier(index_name)
            index_sql_row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' AND name=?",
                (index_name,),
            ).fetchone()
            indexes.append(
                {
                    "metadata": tuple(index_row),
                    "columns": [
                        tuple(row)
                        for row in conn.execute(
                            f"PRAGMA index_xinfo({index_quoted})"
                        ).fetchall()
                    ],
                    "sql": _normalize_schema_sql(
                        index_sql_row[0] if index_sql_row else None
                    ),
                }
            )
        indexes.sort(key=lambda item: str(item["metadata"][1]))
        table_sql = next(
            (row[3] for row in objects if row[0] == "table" and row[1] == table),
            None,
        )
        table_details[table] = {
            "sql": _normalize_schema_sql(table_sql),
            "columns": columns,
            "foreign_keys": foreign_keys,
            "indexes": indexes,
        }
    triggers = [
        (str(row[1]), str(row[2]), _normalize_schema_sql(row[3]))
        for row in objects
        if row[0] == "trigger"
    ]
    return {"tables": table_details, "triggers": triggers}


_EXPECTED_PHYSICAL_SIGNATURE: dict[str, object] | None = None
_PROD1_V1_SIGNATURE_SHA256 = "58b2e8b5dadc8381e03350cb3972a9590844f88c56e1f793e4036e4e6481a877"
_PROD1_V2_SIGNATURE_SHA256 = "af842dbf7a4a6d93a933463ccfe18f7b4040a0a3a09e9fc799a27c9219ba3df6"
_PROD1_V3_SIGNATURE_SHA256 = "51b2d17cf814e64e34ccd47360a57bea4e676c30c1023e167a3295c7cea77a41"
_PROD1_V4_SIGNATURE_SHA256 = "616872df5c5bc29ececce46c361df7a60eaa8a579db3080827028ffddf7f5a57"
_PROD1_V5_SIGNATURE_SHA256 = "1c0c4fcaf32b1109f0c7ca5c4959c5af241b9ca81987df0f34e12a4a3459ab25"
_PROD1_V6_SIGNATURE_SHA256 = "6a9fee84c940016527594fe3d0d944f74dad58657288e3f3015e6e581aca7ac6"
_PROD1_V7_SIGNATURE_SHA256 = "61df106683b3a382199c2bd7147a3d05ac3974acefcbb9c0a09f62a69f31da03"
_PROD1_V8_SIGNATURE_SHA256 = "a2e91848fa577ddf98c3c0fee4d8d292cf8e6385db2bb46e8f6d3dd8eee7b4ba"
_PROD1_V9_SIGNATURE_SHA256 = "05e327387c1bf09a0020b331fc6453362a319c1e9484bc35a3b600a6b4e06b02"
_PROD1_V10_SIGNATURE_SHA256 = "a6f0e818c60aa3f3834694f2b326fa7e5b1c89c40cb346328923eba2080828c5"
_PROD1_V11_SIGNATURE_SHA256 = "15cb8e68b915f99b6fb687596cd3b7f4158fb7901403fd55ece7abddd5d0bff5"
_PROD1_V12_SIGNATURE_SHA256 = "4aa56698a58bdf29b7bd0580afbd49f55ae060e1c3a2d94aaf7d59e7accda85c"
_PROD1_V13_SIGNATURE_SHA256 = "cf7c550cd6f02a799850ad2b2c6263598049f79228b9a12e867271d94972db00"
_PROD1_V14_SIGNATURE_SHA256 = "96339ae9cf58f94be3af59338db9d1491dfea7d6de4faee64bccfd954480f3d9"
_PROD1_V15_SIGNATURE_SHA256 = "01053f9071f348c4b83f32742cb4eb020fc9d3eeaf0177ff678b041570a0f817"
_PROD1_V16_SIGNATURE_SHA256 = "fec016723ce0dfb207ec97c6a06886076677347661544a38143b7b462151f108"
_PROD1_V17_SIGNATURE_SHA256 = "31bc8c594739245216a2a686d1c23ecb1b0e964cc4f818c6584b4501931455c8"
_PROD1_V18_SIGNATURE_SHA256 = "77cf9fe3c4562df206c9d8f9ed44c6e46cd70396da8fe55fcfcdbebcff8db161"
_PROD1_V19_SIGNATURE_SHA256 = "52c4593ef133f0456b8b3543a637c0adda02ac705a3693abb57818024f55129e"
_PROD1_V20_SIGNATURE_SHA256 = "6fc0a4c8253644ec25de87714128e35819a152de20cbc4471250733f93ebdcba"


def _expected_physical_schema_signature() -> dict[str, object]:
    global _EXPECTED_PHYSICAL_SIGNATURE
    if _EXPECTED_PHYSICAL_SIGNATURE is None:
        reference = sqlite3.connect(":memory:")
        try:
            reference.execute("PRAGMA foreign_keys=ON")
            reference.executescript(PROD1_SCHEMA_SQL)
            _EXPECTED_PHYSICAL_SIGNATURE = _physical_schema_signature(reference)
        finally:
            reference.close()
    return _EXPECTED_PHYSICAL_SIGNATURE


def _physical_schema_digest(conn: sqlite3.Connection) -> str:
    payload = json.dumps(
        _physical_schema_signature(conn),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _validate_prod1_v1_schema(conn: sqlite3.Connection) -> None:
    """Recognize the sole supported previous physical contract exactly."""
    if _user_version(conn) != 1:
        raise Prod1SchemaError("prod-1/v1 user_version mismatch")
    if _marker(conn) != [(1, BASELINE_MARKER, SCHEMA_EPOCH)]:
        raise Prod1SchemaError("prod-1/v1 baseline marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V1_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v1 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v1 foreign key violations: {violations!r}")


def _validate_prod1_v2_schema(conn: sqlite3.Connection) -> None:
    """Recognize the sole supported prod-1/v2 physical contract exactly."""
    if _user_version(conn) != 2:
        raise Prod1SchemaError("prod-1/v2 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v2 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V2_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v2 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v2 foreign key violations: {violations!r}")


def _validate_prod1_v3_schema(conn: sqlite3.Connection) -> None:
    """Recognize the sole supported prod-1/v3 physical contract exactly."""
    if _user_version(conn) != 3:
        raise Prod1SchemaError("prod-1/v3 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v3 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V3_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v3 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v3 foreign key violations: {violations!r}")


def _validate_prod1_v4_schema(conn: sqlite3.Connection) -> None:
    if _user_version(conn) != 4:
        raise Prod1SchemaError("prod-1/v4 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v4 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V4_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v4 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v4 foreign key violations: {violations!r}")


def _validate_prod1_v5_schema(conn: sqlite3.Connection) -> None:
    if _user_version(conn) != 5:
        raise Prod1SchemaError("prod-1/v5 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v5 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V5_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v5 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v5 foreign key violations: {violations!r}")


def _validate_prod1_v6_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v6 predecessor exactly.

    v6 is no longer reproducible from ``PROD1_SCHEMA_SQL`` (which now describes
    v7), so the contract is pinned by its historical digest, exactly as v1-v5
    are.
    """
    if _user_version(conn) != 6:
        raise Prod1SchemaError("prod-1/v6 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v6 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V6_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v6 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v6 foreign key violations: {violations!r}")


def _validate_prod1_v7_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v7 predecessor exactly."""
    if _user_version(conn) != 7:
        raise Prod1SchemaError("prod-1/v7 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v7 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V7_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v7 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v7 foreign key violations: {violations!r}")


def _validate_prod1_v8_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v8 predecessor exactly."""
    if _user_version(conn) != 8:
        raise Prod1SchemaError("prod-1/v8 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v8 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V8_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v8 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v8 foreign key violations: {violations!r}")


def _validate_prod1_v9_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v9 predecessor exactly."""
    if _user_version(conn) != 9:
        raise Prod1SchemaError("prod-1/v9 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v9 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V9_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v9 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v9 foreign key violations: {violations!r}")


def _validate_prod1_v10_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v10 predecessor exactly."""
    if _user_version(conn) != 10:
        raise Prod1SchemaError("prod-1/v10 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v10 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V10_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v10 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v10 foreign key violations: {violations!r}")


def _validate_prod1_v11_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v11 predecessor exactly."""
    if _user_version(conn) != 11:
        raise Prod1SchemaError("prod-1/v11 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v11 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V11_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v11 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v11 foreign key violations: {violations!r}")


def _validate_prod1_v12_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v12 predecessor exactly."""
    if _user_version(conn) != 12:
        raise Prod1SchemaError("prod-1/v12 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
        (12, EXTENSION_HOURS_DEFAULT_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v12 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V12_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v12 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v12 foreign key violations: {violations!r}")


def _validate_prod1_v13_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v13 predecessor exactly."""
    if _user_version(conn) != 13:
        raise Prod1SchemaError("prod-1/v13 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
        (12, EXTENSION_HOURS_DEFAULT_MARKER, SCHEMA_EPOCH),
        (13, IMAGE_STORAGE_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v13 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V13_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v13 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v13 foreign key violations: {violations!r}")


def _validate_prod1_v14_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v14 predecessor exactly."""
    if _user_version(conn) != 14:
        raise Prod1SchemaError("prod-1/v14 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
        (12, EXTENSION_HOURS_DEFAULT_MARKER, SCHEMA_EPOCH),
        (13, IMAGE_STORAGE_MARKER, SCHEMA_EPOCH),
        (14, CANONICAL_STORAGE_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v14 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V14_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v14 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v14 foreign key violations: {violations!r}")


def _validate_prod1_v15_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v15 predecessor exactly."""
    if _user_version(conn) != 15:
        raise Prod1SchemaError("prod-1/v15 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
        (12, EXTENSION_HOURS_DEFAULT_MARKER, SCHEMA_EPOCH),
        (13, IMAGE_STORAGE_MARKER, SCHEMA_EPOCH),
        (14, CANONICAL_STORAGE_MARKER, SCHEMA_EPOCH),
        (15, CANONICAL_DOCUMENT_CUSTODY_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v15 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V15_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v15 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v15 foreign key violations: {violations!r}")


def _validate_prod1_v16_schema(conn: sqlite3.Connection) -> None:
    """Recognize the frozen prod-1/v16 predecessor exactly."""
    if _user_version(conn) != 16:
        raise Prod1SchemaError("prod-1/v16 user_version mismatch")
    if _marker(conn) != [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
        (12, EXTENSION_HOURS_DEFAULT_MARKER, SCHEMA_EPOCH),
        (13, IMAGE_STORAGE_MARKER, SCHEMA_EPOCH),
        (14, CANONICAL_STORAGE_MARKER, SCHEMA_EPOCH),
        (15, CANONICAL_DOCUMENT_CUSTODY_MARKER, SCHEMA_EPOCH),
        (16, EPHEMERAL_STATE_MARKER, SCHEMA_EPOCH),
    ]:
        raise Prod1SchemaError("prod-1/v16 migration marker mismatch")
    if _physical_schema_digest(conn) != _PROD1_V16_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v16 physical schema contract mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1/v16 foreign key violations: {violations!r}")


_ATIVIDADE_VERSAO_V2_SQL = """
CREATE TABLE _atividade_versao_v2 (
 id INTEGER PRIMARY KEY AUTOINCREMENT, atividade_base_id INTEGER NOT NULL,
 eixo TEXT NOT NULL CHECK(eixo IN ('AAC','AEU')), grupo TEXT,
 ch_por_evento REAL CHECK(ch_por_evento IS NULL OR ch_por_evento>=0),
 limite_semestre REAL CHECK(limite_semestre IS NULL OR limite_semestre>=0),
 limite_total REAL CHECK(limite_total IS NULL OR limite_total>=0),
 observacao_aluno TEXT, observacao_admin TEXT,
 documentos_json TEXT CHECK(documentos_json IS NULL OR json_valid(documentos_json)),
 vigencia_inicio TEXT, vigencia_fim TEXT,
 numero_versao INTEGER NOT NULL DEFAULT 1 CHECK(numero_versao>=1),
 status TEXT NOT NULL DEFAULT 'rascunho' CHECK(status IN ('rascunho','ativa','inativa','descontinuada','substituida')),
 versao_anterior_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(atividade_base_id) REFERENCES atividade_base(id) ON DELETE RESTRICT,
 FOREIGN KEY(versao_anterior_id) REFERENCES atividade_versao(id) ON DELETE RESTRICT,
 UNIQUE(atividade_base_id,numero_versao), UNIQUE(id,atividade_base_id)
)
"""

_REQUISICOES_V2_SQL = """
CREATE TABLE _requisicoes_v2 (
 id INTEGER PRIMARY KEY AUTOINCREMENT, aluno_id INTEGER, atividade_versao_id INTEGER NOT NULL,
 data_solicitacao TEXT NOT NULL, data_evento TEXT NOT NULL,
 horas_solicitadas REAL NOT NULL CHECK(horas_solicitadas>=0), nome_evento TEXT,
 status TEXT NOT NULL CHECK(status IN ('Pendente','Deferida','Deferida Parcialmente','Indeferida','Devolvida','Encerrada')),
 horas_deferidas REAL CHECK(horas_deferidas IS NULL OR horas_deferidas>=0), observacao TEXT,
 data_processamento TEXT, admin_id INTEGER, aluno_update_notified_at TEXT,
 aluno_update_seen_at TEXT,
 regra_snapshot_json TEXT NOT NULL CHECK(json_valid(regra_snapshot_json) AND json_type(regra_snapshot_json)='object'),
 FOREIGN KEY(aluno_id) REFERENCES alunos(id) ON DELETE SET NULL ON UPDATE CASCADE,
 FOREIGN KEY(atividade_versao_id) REFERENCES atividade_versao(id) ON DELETE RESTRICT ON UPDATE CASCADE,
 FOREIGN KEY(admin_id) REFERENCES usuarios(id) ON DELETE SET NULL ON UPDATE CASCADE
)
"""


def migrate_prod1_v1_to_v2(conn: sqlite3.Connection) -> dict[str, object]:
    """Transactionally remove Norma while preserving every surviving row identity."""
    if conn.in_transaction:
        raise Prod1SchemaError("prod-1/v2 migration requires a clean connection")
    _validate_prod1_v1_schema(conn)
    foreign_keys_enabled = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        for name in (
            "trg_requisicoes_snapshot_immutable",
            "trg_atividade_versao_eixo_norma_insert",
            "trg_atividade_versao_eixo_norma_update",
            "trg_atividade_versao_prev_same_eixo_insert",
            "trg_atividade_versao_prev_same_eixo_update",
            "idx_requisicoes_atividade_versao_id",
            "idx_reqs_aluno",
            "idx_reqs_status",
            "idx_reqs_aluno_update_pending",
            "idx_atividade_versao_base",
            "idx_atividade_versao_norma",
            "idx_atividade_versao_eixo",
            "idx_atividade_versao_status",
        ):
            kind = "TRIGGER" if name.startswith("trg_") else "INDEX"
            conn.execute(f"DROP {kind} IF EXISTS {_quote_identifier(name)}")

        conn.execute(_REQUISICOES_V2_SQL)
        conn.execute(
            """INSERT INTO _requisicoes_v2 (
                   id,aluno_id,atividade_versao_id,data_solicitacao,data_evento,
                   horas_solicitadas,nome_evento,status,horas_deferidas,observacao,
                   data_processamento,admin_id,aluno_update_notified_at,
                   aluno_update_seen_at,regra_snapshot_json)
               SELECT id,aluno_id,atividade_versao_id,data_solicitacao,data_evento,
                      horas_solicitadas,nome_evento,status,horas_deferidas,observacao,
                      data_processamento,admin_id,aluno_update_notified_at,
                      aluno_update_seen_at,
                      json_set(
                          json_remove(
                              regra_snapshot_json,
                              '$.norma_id','$.codigo_normativo',
                              '$.norma_codigo','$.norma_revisao'
                          ),
                          '$.schema_version','prod-1-request-v2'
                      )
                 FROM requisicoes"""
        )
        conn.execute("DROP TABLE requisicoes")
        conn.execute(_REQUISICOES_V2_SQL.replace("_requisicoes_v2", "requisicoes", 1))
        conn.execute(
            """INSERT INTO requisicoes (
                   id,aluno_id,atividade_versao_id,data_solicitacao,data_evento,
                   horas_solicitadas,nome_evento,status,horas_deferidas,observacao,
                   data_processamento,admin_id,aluno_update_notified_at,
                   aluno_update_seen_at,regra_snapshot_json)
               SELECT id,aluno_id,atividade_versao_id,data_solicitacao,data_evento,
                      horas_solicitadas,nome_evento,status,horas_deferidas,observacao,
                      data_processamento,admin_id,aluno_update_notified_at,
                      aluno_update_seen_at,regra_snapshot_json
                 FROM _requisicoes_v2"""
        )
        conn.execute("DROP TABLE _requisicoes_v2")

        conn.execute(_ATIVIDADE_VERSAO_V2_SQL)
        conn.execute(
            """INSERT INTO _atividade_versao_v2 (
                   id,atividade_base_id,eixo,grupo,ch_por_evento,limite_semestre,
                   limite_total,observacao_aluno,observacao_admin,documentos_json,
                   vigencia_inicio,vigencia_fim,numero_versao,status,
                   versao_anterior_id,created_at)
               SELECT id,atividade_base_id,eixo,grupo,ch_por_evento,limite_semestre,
                      limite_total,observacao_aluno,observacao_admin,documentos_json,
                      vigencia_inicio,vigencia_fim,numero_versao,status,
                      versao_anterior_id,created_at
                 FROM atividade_versao"""
        )
        conn.execute("DROP TABLE atividade_versao")
        conn.execute(_ATIVIDADE_VERSAO_V2_SQL.replace("_atividade_versao_v2", "atividade_versao", 1))
        conn.execute(
            """INSERT INTO atividade_versao (
                   id,atividade_base_id,eixo,grupo,ch_por_evento,limite_semestre,
                   limite_total,observacao_aluno,observacao_admin,documentos_json,
                   vigencia_inicio,vigencia_fim,numero_versao,status,
                   versao_anterior_id,created_at)
               SELECT id,atividade_base_id,eixo,grupo,ch_por_evento,limite_semestre,
                      limite_total,observacao_aluno,observacao_admin,documentos_json,
                      vigencia_inicio,vigencia_fim,numero_versao,status,
                      versao_anterior_id,created_at
                 FROM _atividade_versao_v2"""
        )
        conn.execute("DROP TABLE _atividade_versao_v2")
        conn.execute("DROP TABLE matriz_norma")
        conn.execute("DROP TABLE norma_atividade")

        surviving_schema = (
            "CREATE INDEX idx_atividade_versao_base ON atividade_versao(atividade_base_id)",
            "CREATE INDEX idx_atividade_versao_eixo ON atividade_versao(eixo)",
            "CREATE INDEX idx_atividade_versao_status ON atividade_versao(status)",
            "CREATE INDEX idx_reqs_aluno ON requisicoes(aluno_id)",
            "CREATE INDEX idx_reqs_status ON requisicoes(status)",
            "CREATE INDEX idx_requisicoes_atividade_versao_id ON requisicoes(atividade_versao_id)",
            "CREATE INDEX idx_reqs_aluno_update_pending ON requisicoes(aluno_id,aluno_update_seen_at,aluno_update_notified_at)",
            """CREATE TRIGGER trg_atividade_versao_prev_same_eixo_insert BEFORE INSERT ON atividade_versao
               FOR EACH ROW WHEN NEW.versao_anterior_id IS NOT NULL AND EXISTS(SELECT 1 FROM atividade_versao p WHERE p.id=NEW.versao_anterior_id AND p.eixo<>NEW.eixo)
               BEGIN SELECT RAISE(ABORT,'Mudança de eixo exige atividade_transicao'); END""",
            """CREATE TRIGGER trg_atividade_versao_prev_same_eixo_update BEFORE UPDATE OF versao_anterior_id,eixo ON atividade_versao
               FOR EACH ROW WHEN NEW.versao_anterior_id IS NOT NULL AND EXISTS(SELECT 1 FROM atividade_versao p WHERE p.id=NEW.versao_anterior_id AND p.eixo<>NEW.eixo)
               BEGIN SELECT RAISE(ABORT,'Mudança de eixo exige atividade_transicao'); END""",
            """CREATE TRIGGER trg_requisicoes_snapshot_immutable
               BEFORE UPDATE OF atividade_versao_id,regra_snapshot_json ON requisicoes
               FOR EACH ROW WHEN NEW.atividade_versao_id<>OLD.atividade_versao_id OR NEW.regra_snapshot_json<>OLD.regra_snapshot_json
               BEGIN SELECT RAISE(ABORT,'request snapshot authority is immutable'); END""",
        )
        for statement in surviving_schema:
            conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_migrations(version,name,schema_epoch,details_json) VALUES(?,?,?,?)",
            (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH, '{"schema_epoch":"prod-1","removed_domain":"norma"}'),
        )
        conn.execute("PRAGMA user_version=2")
        _validate_prod1_v2_schema(conn)
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Prod1SchemaError("prod-1/v2 integrity check failed")
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys_enabled else 'OFF'}")
    _validate_prod1_v2_schema(conn)
    return {"schema_epoch": SCHEMA_EPOCH, "schema_version": 2,
            "baseline_marker": BASELINE_MARKER, "table_count": len(_names(conn, "table"))}


_MATRIZES_ATIVIDADES_V3_SQL = """
CREATE TABLE _matrizes_atividades_v3 (
 id INTEGER PRIMARY KEY AUTOINCREMENT, curso_id INTEGER NOT NULL, nome TEXT NOT NULL,
 descricao TEXT,
 status TEXT NOT NULL DEFAULT 'rascunho' CHECK(status IN ('rascunho','vigente','encerrada','ativa','inativa')),
 data_inicio_vigencia TEXT, data_fim_vigencia TEXT,
 horas_aac_obrigatorias INTEGER NOT NULL DEFAULT 160 CHECK(horas_aac_obrigatorias>=0),
 horas_extensao_obrigatorias INTEGER NOT NULL DEFAULT 80 CHECK(horas_extensao_obrigatorias>=0),
 created_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(curso_id) REFERENCES cursos(id) ON DELETE RESTRICT
)
"""


def migrate_prod1_v2_to_v3(conn: sqlite3.Connection) -> dict[str, object]:
    """Transactionally remove matrix version/lineage metadata while preserving
    every surviving matrix row, ID, field and relationship exactly."""
    if conn.in_transaction:
        raise Prod1SchemaError("prod-1/v3 migration requires a clean connection")
    _validate_prod1_v2_schema(conn)
    foreign_keys_enabled = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(_MATRIZES_ATIVIDADES_V3_SQL)
        conn.execute(
            """INSERT INTO _matrizes_atividades_v3 (
                   id,curso_id,nome,descricao,status,data_inicio_vigencia,data_fim_vigencia,
                   horas_aac_obrigatorias,horas_extensao_obrigatorias,created_at)
               SELECT id,curso_id,nome,descricao,status,data_inicio_vigencia,data_fim_vigencia,
                      horas_aac_obrigatorias,horas_extensao_obrigatorias,created_at
                 FROM matrizes_atividades"""
        )
        conn.execute("DROP TABLE matrizes_atividades")
        conn.execute(_MATRIZES_ATIVIDADES_V3_SQL.replace("_matrizes_atividades_v3", "matrizes_atividades", 1))
        conn.execute(
            """INSERT INTO matrizes_atividades (
                   id,curso_id,nome,descricao,status,data_inicio_vigencia,data_fim_vigencia,
                   horas_aac_obrigatorias,horas_extensao_obrigatorias,created_at)
               SELECT id,curso_id,nome,descricao,status,data_inicio_vigencia,data_fim_vigencia,
                      horas_aac_obrigatorias,horas_extensao_obrigatorias,created_at
                 FROM _matrizes_atividades_v3"""
        )
        conn.execute("DROP TABLE _matrizes_atividades_v3")
        for statement in (
            "CREATE INDEX idx_matrizes_curso ON matrizes_atividades(curso_id)",
            "CREATE INDEX idx_matrizes_status ON matrizes_atividades(status)",
        ):
            conn.execute(statement)
        conn.execute(
            "INSERT INTO schema_migrations(version,name,schema_epoch,details_json) VALUES(?,?,?,?)",
            (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH,
             '{"schema_epoch":"prod-1","removed_fields":["matrizes_atividades.versao","matrizes_atividades.matriz_origem_id"]}'),
        )
        conn.execute("PRAGMA user_version=3")
        _validate_prod1_v3_schema(conn)
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Prod1SchemaError("prod-1/v3 integrity check failed")
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys_enabled else 'OFF'}")
    _validate_prod1_v3_schema(conn)
    return {"schema_epoch": SCHEMA_EPOCH, "schema_version": 3,
            "baseline_marker": BASELINE_MARKER, "table_count": len(_names(conn, "table"))}


def migrate_prod1_v3_to_v4(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_comprovantes_v4 import migrate_prod1_v3_to_v4 as migrate
    return migrate(conn)


def migrate_prod1_v4_to_v5(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_arquivos_v5 import migrate_prod1_v4_to_v5 as migrate
    return migrate(conn)


def migrate_prod1_v5_to_v6(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_student_matrix_v6 import migrate_prod1_v5_to_v6 as migrate
    return migrate(conn)


def migrate_prod1_v6_to_v7(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_notifications_v7 import migrate_prod1_v6_to_v7 as migrate
    return migrate(conn)


def migrate_prod1_v7_to_v8(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_password_foundation_v8 import migrate_prod1_v7_to_v8 as migrate
    return migrate(conn)


def migrate_prod1_v8_to_v9(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_access_status_v9 import migrate_prod1_v8_to_v9 as migrate
    return migrate(conn)


def migrate_prod1_v9_to_v10(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_access_delivery_v10 import migrate_prod1_v9_to_v10 as migrate
    return migrate(conn)


def migrate_prod1_v10_to_v11(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_credential_pending_v11 import migrate_prod1_v10_to_v11 as migrate
    return migrate(conn)


def migrate_prod1_v11_to_v12(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_extension_hours_v12 import migrate_prod1_v11_to_v12 as migrate
    return migrate(conn)


def migrate_prod1_v12_to_v13(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_images_v13 import migrate_prod1_v12_to_v13 as migrate
    return migrate(conn)


def migrate_prod1_v13_to_v14(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_storage_v14 import migrate_prod1_v13_to_v14 as migrate
    return migrate(conn)


def migrate_prod1_v14_to_v15(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_document_custody_v15 import migrate_prod1_v14_to_v15 as migrate
    return migrate(conn)


def migrate_prod1_v15_to_v16(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_ephemeral_state_v16 import migrate_prod1_v15_to_v16 as migrate
    return migrate(conn)


def migrate_prod1_v16_to_v17(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_request_reclassification_v17 import migrate_prod1_v16_to_v17 as migrate
    return migrate(conn)


def _validate_prod1_v17_schema(conn):
    if _user_version(conn) != 17 or _physical_schema_digest(conn) != _PROD1_V17_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v17 physical schema contract mismatch")
    reference = sqlite3.connect(":memory:")
    try:
        reference.executescript(_PRE_V18_SCHEMA_SQL)
        if _marker(conn) != _marker(reference):
            raise Prod1SchemaError("prod-1/v17 migration marker mismatch")
    finally:
        reference.close()
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise Prod1SchemaError("prod-1/v17 foreign key violations")


def migrate_prod1_v17_to_v18(conn):
    from app.prod1_return_notifications_v18 import migrate_prod1_v17_to_v18 as migrate
    return migrate(conn)


def _validate_prod1_v18_schema(conn):
    if _user_version(conn) != 18 or _physical_schema_digest(conn) != _PROD1_V18_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v18 physical schema contract mismatch")
    reference = sqlite3.connect(":memory:")
    try:
        reference.executescript(_PRE_V19_SCHEMA_SQL)
        if _marker(conn) != _marker(reference):
            raise Prod1SchemaError("prod-1/v18 migration marker mismatch")
    finally:
        reference.close()
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise Prod1SchemaError("prod-1/v18 foreign key violations")


def migrate_prod1_v18_to_v19(conn):
    from app.prod1_document_templates_v19 import migrate_prod1_v18_to_v19 as migrate
    return migrate(conn)


def _validate_prod1_v19_schema(conn):
    if _user_version(conn) != 19 or _physical_schema_digest(conn) != _PROD1_V19_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v19 physical schema contract mismatch")
    reference = sqlite3.connect(":memory:")
    try:
        reference.executescript(_PRE_V20_SCHEMA_SQL)
        if _marker(conn) != _marker(reference):
            raise Prod1SchemaError("prod-1/v19 migration marker mismatch")
    finally:
        reference.close()
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise Prod1SchemaError("prod-1/v19 foreign key violations")


def migrate_prod1_v19_to_v20(conn):
    from app.prod1_admin_file_formats_v20 import migrate_prod1_v19_to_v20 as migrate
    return migrate(conn)


def _migrate_prod1_v18_to_head(conn):
    previous = migrate_prod1_v18_to_v19(conn)
    return {**previous, **migrate_prod1_v19_to_v20(conn)}


def _migrate_prod1_v17_to_head(conn):
    previous = migrate_prod1_v17_to_v18(conn)
    return {**previous, **_migrate_prod1_v18_to_head(conn)}


def _migrate_prod1_v16_to_head(conn):
    previous = migrate_prod1_v16_to_v17(conn)
    return {**previous, **_migrate_prod1_v17_to_head(conn)}


def validate_prod1_schema(conn: sqlite3.Connection) -> dict[str, object]:
    tables = _names(conn, "table")
    missing, unexpected = EXPECTED_TABLES - tables, tables - EXPECTED_TABLES
    if _user_version(conn) != SCHEMA_VERSION:
        raise Prod1SchemaError("prod-1 user_version mismatch")
    expected_markers = [
        (1, BASELINE_MARKER, SCHEMA_EPOCH),
        (2, NORMA_REMOVAL_MARKER, SCHEMA_EPOCH),
        (3, MATRIX_VERSION_REMOVAL_MARKER, SCHEMA_EPOCH),
        (4, COMPROVANTES_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (5, ARQUIVOS_GOOGLE_DRIVE_MARKER, SCHEMA_EPOCH),
        (6, STUDENT_MATRIX_AUTHORITY_MARKER, SCHEMA_EPOCH),
        (7, REQUEST_EMAIL_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (8, PASSWORD_FOUNDATION_MARKER, SCHEMA_EPOCH),
        (9, ACCESS_STATUS_MARKER, SCHEMA_EPOCH),
        (10, ACCESS_DELIVERY_MARKER, SCHEMA_EPOCH),
        (11, CREDENTIAL_PENDING_MARKER, SCHEMA_EPOCH),
        (12, EXTENSION_HOURS_DEFAULT_MARKER, SCHEMA_EPOCH),
        (13, IMAGE_STORAGE_MARKER, SCHEMA_EPOCH),
        (14, CANONICAL_STORAGE_MARKER, SCHEMA_EPOCH),
        (15, CANONICAL_DOCUMENT_CUSTODY_MARKER, SCHEMA_EPOCH),
        (16, EPHEMERAL_STATE_MARKER, SCHEMA_EPOCH),
        (17, REQUEST_RECLASSIFICATION_MARKER, SCHEMA_EPOCH),
        (18, RETURN_NOTIFICATIONS_MARKER, SCHEMA_EPOCH),
        (19, DOCUMENT_TEMPLATES_MARKER, SCHEMA_EPOCH),
        (20, ADMIN_FILE_FORMATS_MARKER, SCHEMA_EPOCH),
    ]
    if _marker(conn) != expected_markers:
        raise Prod1SchemaError("prod-1 migration marker mismatch")
    if missing or unexpected:
        raise Prod1SchemaError(f"prod-1 table census mismatch: missing={sorted(missing)!r} unexpected={sorted(unexpected)!r}")
    if tables & LEGACY_TABLES or _names(conn, "index") & LEGACY_INDEXES:
        raise Prod1SchemaError("legacy activity schema is forbidden in prod-1")
    actual_signature = _physical_schema_signature(conn)
    expected_signature = _expected_physical_schema_signature()
    if actual_signature != expected_signature:
        raise Prod1SchemaError("prod-1 physical schema contract mismatch")
    if _physical_schema_digest(conn) != _PROD1_V20_SIGNATURE_SHA256:
        raise Prod1SchemaError("prod-1/v20 physical schema digest mismatch")
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise Prod1SchemaError(f"prod-1 foreign key violations: {violations!r}")
    return {"schema_epoch": SCHEMA_EPOCH, "schema_version": SCHEMA_VERSION,
            "baseline_marker": BASELINE_MARKER, "table_count": len(tables)}


def bootstrap_prod1_schema(conn: sqlite3.Connection) -> dict[str, object]:
    if _names(conn, "table") or _names(conn, "index") or _names(conn, "trigger") or _user_version(conn):
        if _user_version(conn) == 1:
            migrate_prod1_v1_to_v2(conn)
            migrate_prod1_v2_to_v3(conn)
            migrate_prod1_v3_to_v4(conn)
            migrate_prod1_v4_to_v5(conn)
            migrate_prod1_v5_to_v6(conn)
            migrate_prod1_v6_to_v7(conn)
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 2:
            migrate_prod1_v2_to_v3(conn)
            migrate_prod1_v3_to_v4(conn)
            migrate_prod1_v4_to_v5(conn)
            migrate_prod1_v5_to_v6(conn)
            migrate_prod1_v6_to_v7(conn)
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 3:
            migrate_prod1_v3_to_v4(conn)
            migrate_prod1_v4_to_v5(conn)
            migrate_prod1_v5_to_v6(conn)
            migrate_prod1_v6_to_v7(conn)
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 4:
            migrate_prod1_v4_to_v5(conn)
            migrate_prod1_v5_to_v6(conn)
            migrate_prod1_v6_to_v7(conn)
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 5:
            migrate_prod1_v5_to_v6(conn)
            migrate_prod1_v6_to_v7(conn)
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 6:
            migrate_prod1_v6_to_v7(conn)
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 7:
            migrate_prod1_v7_to_v8(conn)
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 8:
            migrate_prod1_v8_to_v9(conn)
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 9:
            migrate_prod1_v9_to_v10(conn)
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 10:
            migrate_prod1_v10_to_v11(conn)
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 11:
            migrate_prod1_v11_to_v12(conn)
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 12:
            migrate_prod1_v12_to_v13(conn)
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 13:
            migrate_prod1_v13_to_v14(conn)
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 14:
            migrate_prod1_v14_to_v15(conn)
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 15:
            migrate_prod1_v15_to_v16(conn)
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 16:
            return _migrate_prod1_v16_to_head(conn)
        if _user_version(conn) == 17:
            return _migrate_prod1_v17_to_head(conn)
        if _user_version(conn) == 18:
            return _migrate_prod1_v18_to_head(conn)
        if _user_version(conn) == 19:
            return migrate_prod1_v19_to_v20(conn)
        try:
            return validate_prod1_schema(conn)
        except Prod1SchemaError as exc:
            raise Prod1SchemaError("nonempty database is not a supported prod-1 database") from exc
    try:
        conn.executescript("BEGIN IMMEDIATE;\n" + PROD1_SCHEMA_SQL + "\nCOMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return validate_prod1_schema(conn)


def get_prod1_schema_status(conn: sqlite3.Connection) -> dict[str, object]:
    status = validate_prod1_schema(conn)
    row = conn.execute(
        "SELECT applied_at,details_json FROM schema_migrations WHERE version=?",
        (SCHEMA_VERSION,),
    ).fetchone()
    details = None
    if row and row[1]:
        try: details = json.loads(row[1])
        except (TypeError, ValueError): pass
    return {**status, "migration": {"version": SCHEMA_VERSION, "name": LATEST_MIGRATION_MARKER,
        "schema_epoch": SCHEMA_EPOCH, "applied_at": row[0] if row else None, "details": details}}
