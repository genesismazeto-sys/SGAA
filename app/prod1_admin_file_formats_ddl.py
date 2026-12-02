"""prod-1/v20: editable document formats for admin ARQUIVOS (SQLite authority).

WHAT CHANGES
    * ``storage_objects.mime_type`` and ``storage_upload_intents.declared_mime_type``
      accept every business document type (``BUSINESS_DOCUMENT_MIME_TYPES``: the
      comprovante types plus the editable documents of ``app.admin_file_formats``).
    * ``storage_upload_intents`` gains
      ``CHECK(purpose='admin_arquivo' OR declared_mime_type IN (PDF, PNG, JPEG))``:
      a comprovante intent keeps the comprovante types.
    * The canonical (``supabase``) branch of the ``admin_arquivos`` custody rule
      accepts the business document types.  The legacy ``google`` /
      ``local_legacy`` branches, the replacement metadata and every
      ``requisicao_arquivos`` rule keep PDF / PNG / JPEG.

WHY A REBUILD
    The two domains are column CHECKs, which SQLite cannot alter in place.  As in
    v15 / v18, each table is copied through a scratch table and recreated, with
    its indexes and triggers, from the v14 DDL with only the domain changed.  The
    fresh bootstrap runs the very same statements (on empty tables), so a migrated
    and a fresh database store identical DDL.  No column, row or counter changes.

The PostgreSQL authority (``app.pg_schema``) declares the same contract.
"""

from __future__ import annotations

from app.prod1_document_custody_ddl import _MIMES as _V15_MIMES
from app.prod1_document_custody_ddl import _arquivo_custody_trigger
from app.prod1_storage_ddl import (
    BUSINESS_DOCUMENT_MIME_TYPES,
    COMPROVANTE_MIME_TYPES,
    DRIVE_ACCOUNT_BOUND_TRIGGER_SQL,
    STORAGE_OBJECTS_V14_TABLE_SQL,
    STORAGE_UPLOAD_INTENTS_V14_TABLE_SQL,
    STORAGE_V14_INDEX_SQL,
    STORAGE_V14_MIME_TYPES,
    _in,
    _intent_transition_trigger,
)

_V14_LIST = _in(STORAGE_V14_MIME_TYPES)
_V20_LIST = _in(BUSINESS_DOCUMENT_MIME_TYPES)
_COMPROVANTE_LIST = _in(COMPROVANTE_MIME_TYPES)


def _replace_once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise AssertionError(f"v20 DDL anchor not unique: {old!r}")
    return text.replace(old, new)


STORAGE_OBJECTS_V20_TABLE_SQL = _replace_once(
    STORAGE_OBJECTS_V14_TABLE_SQL, f"CHECK(mime_type IN ({_V14_LIST}))", f"CHECK(mime_type IN ({_V20_LIST}))"
)

STORAGE_UPLOAD_INTENTS_V20_TABLE_SQL = _replace_once(
    _replace_once(
        STORAGE_UPLOAD_INTENTS_V14_TABLE_SQL,
        f"CHECK(declared_mime_type IN ({_V14_LIST}))",
        f"CHECK(declared_mime_type IN ({_V20_LIST}))",
    ),
    " CHECK(purpose='admin_arquivo' OR admin_arquivo_id IS NULL),\n",
    " CHECK(purpose='admin_arquivo' OR admin_arquivo_id IS NULL),\n"
    f" CHECK(purpose='admin_arquivo' OR declared_mime_type IN ({_COMPROVANTE_LIST})),\n",
)

#: The canonical metadata clause of the ARQUIVOS custody trigger is the only one
#: written ``NEW.mime_type IS NULL OR NEW.mime_type NOT IN (...)``.
_CANONICAL_MIME_CLAUSE = "NEW.mime_type IS NULL OR NEW.mime_type NOT IN ({mimes})"


def arquivo_custody_trigger_v20(event: str) -> str:
    return _replace_once(
        _arquivo_custody_trigger(event),
        _CANONICAL_MIME_CLAUSE.format(mimes=_V15_MIMES),
        _CANONICAL_MIME_CLAUSE.format(mimes=_V20_LIST),
    )


def _rebuild(table: str, create_sql: str, dependents: tuple[str, ...]) -> tuple[str, ...]:
    scratch = f"_{table}_v20"
    return (
        f"CREATE TABLE {scratch} AS SELECT * FROM {table}",
        f"DROP TABLE {table}",
        create_sql,
        f"INSERT INTO {table} SELECT * FROM {scratch}",
        f"DROP TABLE {scratch}",
        *dependents,
    )


def _indexes_on(table: str) -> tuple[str, ...]:
    return tuple(sql for sql in STORAGE_V14_INDEX_SQL if f" ON {table}(" in sql)


SCRATCH_TABLES = ("_storage_objects_v20", "_storage_upload_intents_v20")

#: Every v20 statement in execution order -- shared verbatim by the fresh
#: bootstrap and the v19 -> v20 migration.
ADMIN_FILE_FORMATS_V20_STATEMENTS = (
    "DROP TRIGGER trg_admin_arquivos_custody_insert",
    "DROP TRIGGER trg_admin_arquivos_custody_update",
    arquivo_custody_trigger_v20("insert"),
    arquivo_custody_trigger_v20("update"),
    *_rebuild("storage_objects", STORAGE_OBJECTS_V20_TABLE_SQL,
              _indexes_on("storage_objects") + (DRIVE_ACCOUNT_BOUND_TRIGGER_SQL,)),
    *_rebuild("storage_upload_intents", STORAGE_UPLOAD_INTENTS_V20_TABLE_SQL,
              _indexes_on("storage_upload_intents") + (_intent_transition_trigger(),)),
)
assert len(_indexes_on("storage_objects")) == 3 and len(_indexes_on("storage_upload_intents")) == 1
ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS_SQL = ";\n".join(ADMIN_FILE_FORMATS_V20_STATEMENTS) + ";"

ADMIN_FILE_FORMATS_V20_DETAILS_JSON = (
    '{"schema_epoch":"prod-1","business_document_types":"admin_arquivos_editable",'
    '"comprovante_types":["application/pdf","image/png","image/jpeg"],"backfill":"none"}'
)
ADMIN_FILE_FORMATS_V20_MARKER_SQL = (
    "INSERT INTO schema_migrations(version,name,schema_epoch,details_json)\n"
    "VALUES(20,'admin_file_formats','prod-1','" + ADMIN_FILE_FORMATS_V20_DETAILS_JSON + "');"
)

__all__ = [
    "ADMIN_FILE_FORMATS_V20_DETAILS_JSON",
    "ADMIN_FILE_FORMATS_V20_MARKER_SQL",
    "ADMIN_FILE_FORMATS_V20_SCHEMA_OBJECTS_SQL",
    "ADMIN_FILE_FORMATS_V20_STATEMENTS",
    "SCRATCH_TABLES",
    "STORAGE_OBJECTS_V20_TABLE_SQL",
    "STORAGE_UPLOAD_INTENTS_V20_TABLE_SQL",
    "arquivo_custody_trigger_v20",
]
