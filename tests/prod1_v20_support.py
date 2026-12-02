"""Test-only v20 -> v19 inverse for frozen predecessor fixtures.

v20 only widens the business document domain (two storage-table CHECKs, one
added intent CHECK, the ARQUIVOS custody triggers), so the inverse restores the
v19 objects on a database that holds no editable document.  It is not
production code: v20 has no shipped downgrade path.
"""
from app.prod1_document_custody_ddl import _arquivo_custody_trigger
from app.prod1_storage_ddl import (
    COMPROVANTE_MIME_TYPES,
    DRIVE_ACCOUNT_BOUND_TRIGGER_SQL,
    STORAGE_OBJECTS_V14_TABLE_SQL,
    STORAGE_UPLOAD_INTENTS_V14_TABLE_SQL,
    STORAGE_V14_INDEX_SQL,
    _intent_transition_trigger,
)

_COMPROVANTE_LIST = ",".join(f"'{m}'" for m in COMPROVANTE_MIME_TYPES)


def drop_pg_v20_objects(raw):
    """PostgreSQL: put the frozen v19 domain back on a provisioned v20 head, inside the
    caller's transaction (meta row set to v19 with its frozen digest)."""
    from app import pg_schema

    version = raw.execute(f"SELECT schema_version FROM {pg_schema.PG_SCHEMA_META_TABLE}").fetchone()[0]
    if int(version) != 20:
        return
    raw.execute("ALTER TABLE storage_upload_intents DROP CONSTRAINT ck_storage_upload_intents_comprovante_type")
    for table, name in pg_schema._PG_V20_WIDENED_CHECKS:
        column = name.split(f"ck_{table}_", 1)[1]
        raw.execute(f'ALTER TABLE {table} DROP CONSTRAINT "{name}", '
                    f'ADD CONSTRAINT "{name}" CHECK ({column} IN ({_COMPROVANTE_LIST}))')
    raw.execute(pg_schema._PG_V19_ARQUIVOS_CUSTODY_DEFINITION.strip().replace(
        "CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))
    raw.execute("DELETE FROM schema_migrations WHERE version >= 20")
    raw.execute(f"UPDATE {pg_schema.PG_SCHEMA_META_TABLE} SET schema_version = 19, "
                f"contract_sha256 = '{pg_schema._PG_V19_CONTRACT_SHA256}'")


def _rebuild(conn, table, create_sql, dependents):
    conn.execute(f"CREATE TABLE _{table}_v19 AS SELECT * FROM {table}")
    conn.execute(f"DROP TABLE {table}")
    conn.execute(create_sql)
    conn.execute(f"INSERT INTO {table} SELECT * FROM _{table}_v19")
    conn.execute(f"DROP TABLE _{table}_v19")
    for statement in dependents:
        conn.execute(statement)


def revert_prod1_v20_to_v19(conn):
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 20
    for sql in (
        f"SELECT count(*) FROM storage_objects WHERE mime_type NOT IN ({_COMPROVANTE_LIST})",
        f"SELECT count(*) FROM storage_upload_intents WHERE declared_mime_type NOT IN ({_COMPROVANTE_LIST})",
    ):
        assert conn.execute(sql).fetchone()[0] == 0, sql
    conn.commit()
    foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    conn.execute("PRAGMA foreign_keys=OFF")
    sequences = conn.execute("SELECT name,seq FROM sqlite_sequence WHERE name='storage_objects'").fetchall()
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DROP TRIGGER trg_admin_arquivos_custody_insert")
        conn.execute("DROP TRIGGER trg_admin_arquivos_custody_update")
        conn.execute(_arquivo_custody_trigger("insert"))
        conn.execute(_arquivo_custody_trigger("update"))
        _rebuild(conn, "storage_objects", STORAGE_OBJECTS_V14_TABLE_SQL,
                 [s for s in STORAGE_V14_INDEX_SQL if " ON storage_objects(" in s] + [DRIVE_ACCOUNT_BOUND_TRIGGER_SQL])
        _rebuild(conn, "storage_upload_intents", STORAGE_UPLOAD_INTENTS_V14_TABLE_SQL,
                 [s for s in STORAGE_V14_INDEX_SQL if " ON storage_upload_intents(" in s]
                 + [_intent_transition_trigger()])
        conn.execute("DELETE FROM sqlite_sequence WHERE name='storage_objects'")
        for name, seq in sequences:
            conn.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (name, seq))
        conn.execute("DELETE FROM schema_migrations WHERE version=20")
        conn.execute("PRAGMA user_version=19")
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys else 'OFF'}")
