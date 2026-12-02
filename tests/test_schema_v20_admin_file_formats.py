# coding: utf-8
"""ADMIN-FILES-01 schema v20: editable document types for admin ARQUIVOS only.

SQLite authority: the v19 -> v20 rebuild keeps every row, id and counter and
ends byte-identical to a fresh head; a tampered v19 and a failing statement
leave v19 untouched.  Database verdicts: an editable document is legal as a
canonical ARQUIVOS object and intent, never as a comprovante (request row or
comprovante intent), and no other type becomes legal.
"""

from __future__ import annotations

import sqlite3

import pytest

from app import pg_schema, prod1_admin_file_formats_ddl, prod1_schema
from app.admin_file_formats import DOCX, ODS, PPTX
from tests.prod1_v20_support import revert_prod1_v20_to_v19
from tests.storage_s3a_support import (
    NEW_OBJECT,
    canonical_admin_row,
    canonical_request_row,
    insert_sql,
    materialize,
    object_row_for,
)
from tests.test_storage_s3a_schema_v15 import SEED_SQL

INTENT = dict(
    actor_user_id=1, operation_id="op:1", storage_bucket="sgaa-documentos",
    storage_key="arquivos/2026/12/" + "a" * 32, declared_size_bytes=10, declared_sha256="b" * 64,
    issued_at="2026-12-02 10:00:00", expires_at="2026-12-02 12:00:00", sweep_after="2026-12-03 12:00:00",
)


def _head():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys=ON")
    prod1_schema.bootstrap_prod1_schema(conn)
    conn.executescript(SEED_SQL)
    conn.commit()
    return conn


def _v19_with_rows():
    """A v19 database holding canonical comprovante and ARQUIVOS rows, objects and intents."""
    conn = _head()
    revert_prod1_v20_to_v19(conn)
    for index, (table, row) in enumerate((("requisicao_arquivos", canonical_request_row()),
                                          ("admin_arquivos", canonical_admin_row()))):
        sql, params = insert_sql("storage_objects", object_row_for(f"{index:032d}"))
        object_id = conn.execute(sql + " RETURNING id", params).fetchone()[0]
        sql, params = insert_sql(table, materialize(row, object_id))
        conn.execute(sql, params)
    sql, params = insert_sql("storage_upload_intents", dict(INTENT, id="c" * 32, purpose="admin_arquivo",
                                                            declared_mime_type="application/pdf"))
    conn.execute(sql, params)
    # The highest object is gone: the AUTOINCREMENT counter now exceeds max(id), so a rebuild that
    # lost the counter (and reused the id) fails the counter assertion.
    sql, params = insert_sql("storage_objects", object_row_for("9" * 32))
    highest = conn.execute(sql + " RETURNING id", params).fetchone()[0]
    conn.execute("DELETE FROM storage_objects WHERE id=?", (highest,))
    conn.commit()
    assert conn.execute("SELECT seq FROM sqlite_sequence WHERE name='storage_objects'").fetchone()[0] > \
        conn.execute("SELECT max(id) FROM storage_objects").fetchone()[0]
    return conn


def _rows(conn):
    return {table: conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in ("storage_objects", "storage_upload_intents", "admin_arquivos", "requisicao_arquivos")}


def _accepts(conn, table, row) -> bool:
    conn.execute("SAVEPOINT probe")
    try:
        object_id = None
        if any(value is NEW_OBJECT for value in row.values()):
            sql, params = insert_sql("storage_objects", object_row_for("f" * 32, mime_type=row["mime_type"]))
            object_id = conn.execute(sql + " RETURNING id", params).fetchone()[0]
        sql, params = insert_sql(table, materialize(row, object_id))
        conn.execute(sql, params)
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.execute("ROLLBACK TO SAVEPOINT probe")
        conn.execute("RELEASE SAVEPOINT probe")


# ---------------------------------------------------------------------- version gate


def test_both_authorities_are_v20_with_the_admin_file_formats_marker():
    assert prod1_schema.SCHEMA_VERSION == pg_schema.PG_SCHEMA_VERSION == 20
    assert prod1_schema.LATEST_MIGRATION_MARKER == "admin_file_formats"
    assert dict((v, n) for v, n, _d in pg_schema.PG_SCHEMA_MIGRATIONS_SEED)[20] == "admin_file_formats"
    assert pg_schema.PG_CONTRACT_SHA256 != pg_schema._PG_V19_CONTRACT_SHA256


def test_v19_migrates_to_the_fresh_head_and_keeps_every_row_and_counter():
    conn = _v19_with_rows()
    before = _rows(conn)
    sequences = conn.execute("SELECT name, seq FROM sqlite_sequence ORDER BY name").fetchall()
    result = prod1_schema.bootstrap_prod1_schema(conn)
    assert (result["schema_version"], result["admin_file_formats"], result["backfill"]) == (20, "enabled", "none")
    assert _rows(conn) == before
    assert conn.execute("SELECT name, seq FROM sqlite_sequence ORDER BY name").fetchall() == sequences
    assert prod1_schema._physical_schema_digest(conn) == prod1_schema._physical_schema_digest(_head())
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert prod1_schema.bootstrap_prod1_schema(conn)["schema_version"] == 20  # idempotent


def test_a_tampered_v19_is_refused_untouched():
    conn = _v19_with_rows()
    conn.execute("CREATE INDEX idx_extra ON admin_arquivos(titulo)")
    conn.commit()
    with pytest.raises(prod1_schema.Prod1SchemaError):
        prod1_schema.migrate_prod1_v19_to_v20(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 19


def test_a_failing_statement_rolls_the_whole_migration_back(monkeypatch):
    conn = _v19_with_rows()
    before = _rows(conn)
    statements = prod1_admin_file_formats_ddl.ADMIN_FILE_FORMATS_V20_STATEMENTS
    from app import prod1_admin_file_formats_v20 as migration

    monkeypatch.setattr(migration, "ADMIN_FILE_FORMATS_V20_STATEMENTS",
                        statements[:8] + ("INSERT INTO no_such_table VALUES(1)",))
    with pytest.raises(sqlite3.OperationalError):
        migration.migrate_prod1_v19_to_v20(conn)
    prod1_schema._validate_prod1_v19_schema(conn)
    assert _rows(conn) == before


# ---------------------------------------------------------------- database verdicts


@pytest.mark.parametrize("mime", [DOCX, ODS, PPTX])
def test_an_editable_document_is_a_legal_canonical_arquivo(mime):
    conn = _head()
    assert _accepts(conn, "admin_arquivos", canonical_admin_row(mime_type=mime, original_filename="anexo.x"))
    assert _accepts(conn, "storage_upload_intents", dict(INTENT, id="d" * 32, purpose="admin_arquivo",
                                                         declared_mime_type=mime))


@pytest.mark.parametrize("mime", [DOCX, ODS, PPTX])
def test_an_editable_document_is_never_a_comprovante(mime):
    conn = _head()
    assert not _accepts(conn, "requisicao_arquivos", canonical_request_row(mime_type=mime))
    assert not _accepts(conn, "storage_upload_intents", dict(INTENT, id="e" * 32, purpose="comprovante",
                                                             declared_mime_type=mime))
    assert _accepts(conn, "requisicao_arquivos", canonical_request_row())


@pytest.mark.parametrize("mime", ["application/x-msdownload", "text/html", "application/zip",
                                  "application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint",
                                  "application/vnd.ms-word.document.macroEnabled.12"])
def test_no_other_type_becomes_legal(mime):
    conn = _head()
    assert not _accepts(conn, "admin_arquivos", canonical_admin_row(mime_type=mime))
    assert not _accepts(conn, "storage_upload_intents", dict(INTENT, id="f" * 32, purpose="admin_arquivo",
                                                             declared_mime_type=mime))


def test_legacy_google_arquivos_keep_pdf_png_jpeg():
    from tests.storage_s3a_support import legacy_google_admin_row

    conn = _head()
    assert _accepts(conn, "admin_arquivos", legacy_google_admin_row())
    assert not _accepts(conn, "admin_arquivos", legacy_google_admin_row(mime_type=DOCX))


def test_pg_contract_declares_the_same_domains():
    intents = {c["name"]: c["expression"] for c in pg_schema.PG_TABLE_SPECS["storage_upload_intents"]["checks"]}
    assert intents["ck_storage_upload_intents_comprovante_type"] == (
        "purpose = 'admin_arquivo' OR declared_mime_type IN ('application/pdf','image/png','image/jpeg')")
    assert f"'{DOCX}'" in intents["ck_storage_upload_intents_declared_mime_type"]
    body = pg_schema.PG_TRIGGER_FUNCTIONS["fn_admin_arquivos_custody"]
    assert body.count(f"'{DOCX}'") == 1, "only the canonical branch widens"
    assert "fn_admin_arquivos_custody" in pg_schema.PG_UPGRADED_FUNCTIONS
