"""Real PostgreSQL (E-PG1): schema v20, editable document types for admin ARQUIVOS.

* the provisioned head is v20 and validates;
* ``upgrade_pg_schema`` moves the exact frozen v19 contract to v20 once (a
  second run is a validated no-op), keeping every existing row;
* a v19 whose widened CHECK or custody function is not the frozen one is
  refused and nothing is written;
* database verdicts: an editable document is a legal canonical ARQUIVOS object
  and intent, never a comprovante; no other type becomes legal.

Run-owned databases only (``tests.storage_mp1_pg_support.Registry``).
"""
from __future__ import annotations

import pytest

from app import pg_schema
from app.admin_file_formats import DOCX, XLSX
from tests.prod1_v20_support import drop_pg_v20_objects
from tests.storage_mp1_pg_support import PG_URL, Registry, raw_connection
from tests.storage_s3a_support import canonical_admin_row, canonical_request_row, insert_sql, object_row_for

pytestmark = pytest.mark.skipif(not PG_URL, reason="SGAA_PG_TEST_URL is required")

INTENT = dict(
    actor_user_id=1, operation_id="op:1", storage_bucket="sgaa-documentos",
    storage_key="arquivos/2026/12/" + "a" * 32, declared_size_bytes=10, declared_sha256="b" * 64,
    issued_at="2026-12-02 10:00:00", expires_at="2026-12-02 12:00:00", sweep_after="2026-12-03 12:00:00",
)
SEED = (
    "INSERT INTO usuarios(id,nome,email,senha,tipo) VALUES(1,'Coordenação','coord@example.test','x','admin')",
    "INSERT INTO usuarios(id,nome,email,senha,tipo) VALUES(2,'Estudante','estudante@example.test','x','aluno')",
    "INSERT INTO atividade_base(id,nome_conceito) VALUES(1,'Monitoria')",
    "INSERT INTO atividade_versao(id,atividade_base_id,eixo) VALUES(1,1,'AAC')",
    "INSERT INTO requisicoes(id,atividade_versao_id,data_solicitacao,data_evento,horas_solicitadas,status,"
    "regra_snapshot_json) VALUES(1,1,'2026-01-01','2026-01-01',1,'Pendente','{}')",
)


@pytest.fixture(scope="module")
def registry():
    registry = Registry("arqfmt20")
    try:
        registry.provision_template()
        yield registry
    finally:
        assert registry.close() == 0


@pytest.fixture
def database(registry):
    name, url = registry.create(template=registry.template)
    try:
        raw = raw_connection(url)
        try:
            for statement in SEED:
                raw.execute(statement + " ON CONFLICT (id) DO NOTHING")
            raw.commit()
        finally:
            raw.close()
        yield url
    finally:
        registry.drop(name)


def _meta(url):
    raw = raw_connection(url)
    try:
        return tuple(raw.execute(
            f"SELECT schema_version, contract_sha256 FROM {pg_schema.PG_SCHEMA_META_TABLE}").fetchone())
    finally:
        raw.close()


def _insert(raw, table, row):
    sql, params = insert_sql(table, row, placeholder="%s")
    return raw.execute(sql + " RETURNING id", params).fetchone()[0]


def _verdict(url, table, row, *, object_mime=None) -> bool:
    raw = raw_connection(url)
    try:
        if object_mime is not None:
            row = {**row, "storage_object_id": _insert(raw, "storage_objects",
                                                       object_row_for("f" * 32, mime_type=object_mime))}
        _insert(raw, table, row)
        return True
    except Exception as exc:  # psycopg CheckViolation / RaiseException (SG001)
        assert getattr(exc, "sqlstate", None) in ("23514", "SG001"), exc
        return False
    finally:
        raw.rollback()
        raw.close()


def _as_v19_with_rows(url):
    raw = raw_connection(url)
    try:
        drop_pg_v20_objects(raw)
        object_id = _insert(raw, "storage_objects", object_row_for("0" * 32))
        row = {**canonical_admin_row(), "storage_object_id": object_id}
        _insert(raw, "admin_arquivos", row)
        raw.execute(*insert_sql("storage_upload_intents", dict(
            INTENT, id="c" * 32, purpose="comprovante", declared_mime_type="application/pdf"), placeholder="%s"))
        raw.commit()
    finally:
        raw.close()


def _snapshot(url):
    raw = raw_connection(url)
    try:
        return {table: raw.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                for table in ("storage_objects", "storage_upload_intents", "admin_arquivos")}
    finally:
        raw.close()


def test_the_provisioned_head_is_v20_and_validates(database):
    assert pg_schema.validate_database(database)["schema_version"] == 20
    assert _meta(database) == (20, pg_schema.PG_CONTRACT_SHA256)


def test_the_frozen_v19_is_upgraded_once_and_keeps_every_row(database):
    _as_v19_with_rows(database)
    assert _meta(database) == (19, pg_schema._PG_V19_CONTRACT_SHA256)
    with pytest.raises(pg_schema.PostgresSchemaError):
        pg_schema.validate_database(database)
    before = _snapshot(database)
    result = pg_schema.upgrade_database(database)
    assert (result["status"], result["from_version"], result["schema_version"]) == ("upgraded", 19, 20)
    assert _meta(database) == (20, pg_schema.PG_CONTRACT_SHA256)
    assert _snapshot(database) == before
    assert pg_schema.upgrade_database(database)["status"] == "already_current"


@pytest.mark.parametrize("tamper", ["check", "function"])
def test_a_v19_that_is_not_the_frozen_one_is_refused_untouched(database, tamper):
    _as_v19_with_rows(database)
    raw = raw_connection(database)
    try:
        if tamper == "check":
            raw.execute('ALTER TABLE storage_objects DROP CONSTRAINT "ck_storage_objects_mime_type", '
                        'ADD CONSTRAINT "ck_storage_objects_mime_type" CHECK (mime_type IN '
                        "('application/pdf','image/png','image/jpeg','text/html'))")
        else:
            raw.execute(pg_schema.PG_TRIGGER_FUNCTIONS["fn_admin_arquivos_custody"].strip().replace(
                "CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))
        raw.commit()
    finally:
        raw.close()
    with pytest.raises(pg_schema.PostgresSchemaIncompatibleError):
        pg_schema.upgrade_database(database)
    assert _meta(database) == (19, pg_schema._PG_V19_CONTRACT_SHA256)


@pytest.mark.parametrize("mime", [DOCX, XLSX])
def test_an_editable_document_is_an_arquivo_never_a_comprovante(database, mime):
    assert _verdict(database, "admin_arquivos", canonical_admin_row(mime_type=mime), object_mime=mime)
    assert _verdict(database, "storage_upload_intents",
                    dict(INTENT, id="d" * 32, purpose="admin_arquivo", declared_mime_type=mime))
    assert not _verdict(database, "requisicao_arquivos", canonical_request_row(mime_type=mime), object_mime=mime)
    assert not _verdict(database, "storage_upload_intents",
                        dict(INTENT, id="e" * 32, purpose="comprovante", declared_mime_type=mime))


@pytest.mark.parametrize("mime", ["application/x-msdownload", "text/html", "application/msword"])
def test_no_other_type_becomes_legal(database, mime):
    assert not _verdict(database, "storage_upload_intents",
                        dict(INTENT, id="f" * 32, purpose="admin_arquivo", declared_mime_type=mime))
    assert not _verdict(database, "admin_arquivos", canonical_admin_row(mime_type=mime),
                        object_mime="application/pdf")
