"""prod-1 v19 -> v20: editable document formats for admin ARQUIVOS.

The same statements the bootstrap executes (``app.prod1_admin_file_formats_ddl``),
inside one ``BEGIN IMMEDIATE`` transaction with foreign-key enforcement OFF: the
rebuild drops ``storage_objects``, a parent of both business file tables and of
the upload intents, and with enforcement ON its implicit DELETE would be refused
or cascade.  Every row is digested before and after, the ``storage_objects``
AUTOINCREMENT high-water mark is restored, and ``integrity_check``,
``foreign_key_check`` and the v20 head contract are checked before COMMIT.  Any
failure rolls back schema, data, ``user_version`` and ``schema_migrations``
together.  Nothing is backfilled.
"""

from __future__ import annotations

import sqlite3

from app.prod1_admin_file_formats_ddl import (
    ADMIN_FILE_FORMATS_V20_MARKER_SQL,
    ADMIN_FILE_FORMATS_V20_STATEMENTS,
    SCRATCH_TABLES,
)
from app.prod1_storage_v14 import _columns, _data_digest, _sequences, _table_names


def migrate_prod1_v19_to_v20(conn: sqlite3.Connection) -> dict[str, object]:
    from app.prod1_schema import Prod1SchemaError, _validate_prod1_v19_schema, validate_prod1_schema

    if conn.in_transaction:
        raise Prod1SchemaError("prod-1/v20 migration requires a clean connection")
    _validate_prod1_v19_schema(conn)
    foreign_keys_enabled = bool(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        tables = _table_names(conn)
        if set(SCRATCH_TABLES) & set(tables):
            raise Prod1SchemaError("prod-1/v20 scratch table already exists on a v19 database")
        columns = {t: _columns(conn, t) for t in tables if t != "schema_migrations"}
        before, sequences = _data_digest(conn, columns), _sequences(conn)
        for statement in ADMIN_FILE_FORMATS_V20_STATEMENTS:
            conn.execute(statement)
        conn.execute("DELETE FROM main.sqlite_sequence WHERE name='storage_objects'")
        for name, seq in sequences:
            if name == "storage_objects":
                conn.execute("INSERT INTO main.sqlite_sequence(name,seq) VALUES(?,?)", (name, seq))
        conn.execute(ADMIN_FILE_FORMATS_V20_MARKER_SQL)
        conn.execute("PRAGMA user_version=20")
        if {t: _columns(conn, t) for t in columns} != columns:
            raise Prod1SchemaError("prod-1/v20 migration changed a column list")
        if _data_digest(conn, columns) != before or _sequences(conn) != sequences:
            raise Prod1SchemaError("prod-1/v20 migration changed existing rows or counters")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Prod1SchemaError("prod-1/v20 integrity check failed")
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise Prod1SchemaError(f"prod-1/v20 foreign key violations: {violations!r}")
        validate_prod1_schema(conn)
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys_enabled else 'OFF'}")
    return {
        **validate_prod1_schema(conn),
        "admin_file_formats": "enabled",
        "backfill": "none",
        "rows_preserved": {table: rows for table, (rows, _digest) in before.items()},
    }


__all__ = ["migrate_prod1_v19_to_v20"]
