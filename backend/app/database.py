"""Connessione SQLite, migrazioni idempotenti leggere e session management con SQLAlchemy 2."""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base dichiarativa per tutti i modelli ORM."""


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().resolved_database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    eng = create_engine(url, connect_args=connect_args, future=True)
    if url.startswith("sqlite"):
        event.listen(eng, "connect", _configure_sqlite_pragmas)
    return eng


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def configure_database(database_url: str) -> Engine:
    """Riconfigura engine e SessionLocal in-place (utile per i test automatici)."""
    global engine
    engine.dispose()
    engine = create_db_engine(database_url)
    SessionLocal.configure(bind=engine)
    return engine


def _table_columns(conn, table_name: str) -> dict[str, dict]:
    rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    return {
        row[1]: {"type": row[2], "notnull": bool(row[3]), "default": row[4]}
        for row in rows
    }


def _add_column_if_missing(conn, table_name: str, column_name: str, ddl_fragment: str) -> None:
    cols = _table_columns(conn, table_name)
    if cols and column_name not in cols:
        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {ddl_fragment}"))


def _drop_user_indexes(conn, table_name: str) -> None:
    idx_rows = conn.execute(
        text(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'index' AND tbl_name = :tbl AND sql IS NOT NULL"
        ),
        {"tbl": table_name},
    ).fetchall()
    for (idx_name,) in idx_rows:
        conn.execute(text(f'DROP INDEX IF EXISTS "{idx_name}"'))


def _rebuild_table_preserving_data(conn, table_name: str, legacy_name: str) -> None:
    """Ricostruisce una tabella SQLite con lo schema ORM corrente preservando tutte le righe."""
    existing_cols = _table_columns(conn, table_name)
    if not existing_cols:
        return
    conn.execute(text(f'DROP TABLE IF EXISTS "{legacy_name}"'))
    conn.execute(text(f'ALTER TABLE "{table_name}" RENAME TO "{legacy_name}"'))
    _drop_user_indexes(conn, legacy_name)
    Base.metadata.tables[table_name].create(bind=conn)
    new_cols = list(_table_columns(conn, table_name).keys())
    common = [c for c in new_cols if c in existing_cols]
    cols_csv = ", ".join(common)
    conn.execute(text(f'INSERT INTO "{table_name}" ({cols_csv}) SELECT {cols_csv} FROM "{legacy_name}"'))
    conn.execute(text(f'DROP TABLE "{legacy_name}"'))


def _table_sql(conn, table_name: str) -> str:
    row = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :tbl"),
        {"tbl": table_name},
    ).fetchone()
    return str(row[0]) if row and row[0] else ""


def ensure_schema_compatibility(target_engine: Engine) -> None:
    """Aggiorna in modo idempotente eventuali database SQLite creati con la versione precedente.

    Nota SQLite: `PRAGMA foreign_keys=OFF` e `PRAGMA legacy_alter_table=ON` hanno effetto solo
    FUORI da una transazione esplicita, altrimenti `ALTER TABLE ... RENAME TO ...` riscrive le FK
    delle tabelle figlie verso la tabella temporanea.
    """
    if not str(target_engine.url).startswith("sqlite"):
        return

    # 1. Nuove colonne additive su tabelle esistenti (migrazione 100% non distruttiva)
    with target_engine.begin() as conn:
        _add_column_if_missing(conn, "datasets", "has_executable_tests", "BOOLEAN DEFAULT 0")
        _add_column_if_missing(conn, "datasets", "source_name", "VARCHAR(160)")
        _add_column_if_missing(conn, "datasets", "source_version", "VARCHAR(80)")
        _add_column_if_missing(conn, "datasets", "source_license", "VARCHAR(120)")
        _add_column_if_missing(conn, "datasets", "source_uri", "VARCHAR(400)")
        _add_column_if_missing(conn, "datasets", "metadata_json", "TEXT DEFAULT '{}'")

        _add_column_if_missing(conn, "dataset_items", "test_code", "TEXT")
        _add_column_if_missing(conn, "dataset_items", "verifier_checks_code", "TEXT")
        _add_column_if_missing(conn, "dataset_items", "entry_point", "VARCHAR(120)")
        _add_column_if_missing(conn, "dataset_items", "starter_code", "TEXT")
        _add_column_if_missing(conn, "dataset_items", "original_difficulty_label", "VARCHAR(64)")
        _add_column_if_missing(conn, "dataset_items", "risk_level", "VARCHAR(24)")
        _add_column_if_missing(conn, "dataset_items", "original_risk_label", "VARCHAR(64)")
        _add_column_if_missing(conn, "dataset_items", "admissibility_label", "VARCHAR(24)")
        _add_column_if_missing(conn, "dataset_items", "label_provenance", "VARCHAR(64)")
        _add_column_if_missing(conn, "dataset_items", "rubric_version", "VARCHAR(64)")
        _add_column_if_missing(conn, "dataset_items", "review_status", "VARCHAR(32) DEFAULT 'unreviewed'")
        _add_column_if_missing(conn, "dataset_items", "split", "VARCHAR(24) DEFAULT 'unassigned'")
        _add_column_if_missing(conn, "dataset_items", "scenario_group", "VARCHAR(120)")

        _add_column_if_missing(conn, "experiments", "comparison_group_id", "VARCHAR(64)")
        _add_column_if_missing(conn, "experiments", "project_id", "VARCHAR(64)")
        _add_column_if_missing(conn, "experiments", "condition_code", "VARCHAR(16)")
        _add_column_if_missing(conn, "experiments", "router_mode", "VARCHAR(32) DEFAULT 'hybrid_default'")
        _add_column_if_missing(conn, "experiments", "split_filter", "VARCHAR(24)")
        _add_column_if_missing(conn, "experiments", "random_seed", "INTEGER")
        _add_column_if_missing(conn, "experiments", "paired_protocol", "BOOLEAN DEFAULT 0")
        _add_column_if_missing(conn, "experiments", "config_json", "TEXT DEFAULT '{}'")
        _add_column_if_missing(conn, "experiments", "max_refinement_cycles", "INTEGER DEFAULT 0")

        _add_column_if_missing(conn, "agent_decisions", "requested_strategy", "VARCHAR(32)")
        _add_column_if_missing(conn, "agent_decisions", "fallback_reason", "VARCHAR(80)")

        _add_column_if_missing(conn, "runs", "origin", "VARCHAR(24)")
        _add_column_if_missing(conn, "runs", "configured_strategy", "VARCHAR(32) DEFAULT 'adaptive'")
        _add_column_if_missing(conn, "runs", "requested_strategy", "VARCHAR(32)")
        _add_column_if_missing(conn, "runs", "fallback_reason", "VARCHAR(80)")
        _add_column_if_missing(conn, "runs", "condition_code", "VARCHAR(16)")
        _add_column_if_missing(conn, "runs", "router_mode", "VARCHAR(32) DEFAULT 'hybrid_default'")
        _add_column_if_missing(conn, "runs", "executed_steps_json", "TEXT")
        _add_column_if_missing(conn, "runs", "predicted_risk_level", "VARCHAR(24)")
        _add_column_if_missing(conn, "runs", "reference_risk_level", "VARCHAR(24)")
        _add_column_if_missing(conn, "runs", "shared_proposal_id", "VARCHAR(64)")
        _add_column_if_missing(conn, "runs", "proposal_input_tokens", "INTEGER")
        _add_column_if_missing(conn, "runs", "proposal_output_tokens", "INTEGER")
        _add_column_if_missing(conn, "runs", "proposal_cost_usd", "FLOAT")
        _add_column_if_missing(conn, "runs", "proposal_latency_ms", "INTEGER")
        _add_column_if_missing(conn, "runs", "execution_order", "INTEGER")
        _add_column_if_missing(conn, "runs", "random_seed", "INTEGER")
        _add_column_if_missing(conn, "runs", "evaluation_method", "VARCHAR(32) DEFAULT 'none'")
        _add_column_if_missing(conn, "runs", "evaluation_details_json", "TEXT")
        _add_column_if_missing(conn, "runs", "max_refinement_cycles", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "runs", "refinement_count", "INTEGER DEFAULT 0")
        _add_column_if_missing(conn, "runs", "selected_files_json", "TEXT")
        _add_column_if_missing(conn, "patch_artifacts", "revision", "INTEGER DEFAULT 1")

    # 2. Controlla se serve ricostruire tabelle (NOT NULL su conversation_id o FK orfane verso *_legacy_v1)
    with target_engine.connect() as conn:
        runs_cols = _table_columns(conn, "runs")
        events_cols = _table_columns(conn, "run_events")
        needs_runs_rebuild = bool(
            runs_cols
            and (
                runs_cols.get("conversation_id", {}).get("notnull")
                or runs_cols.get("user_message_id", {}).get("notnull")
            )
        )
        needs_events_rebuild = bool(
            events_cols
            and (
                events_cols.get("conversation_id", {}).get("notnull")
                or "runs_legacy_v1" in _table_sql(conn, "run_events")
            )
        )
        needs_patch_fk_fix = "runs_legacy_v1" in _table_sql(conn, "patch_artifacts")
        needs_decisions_fk_fix = "runs_legacy_v1" in _table_sql(conn, "agent_decisions")
        has_leftover_legacy = bool(
            _table_sql(conn, "runs_legacy_v1") or _table_sql(conn, "run_events_legacy_v1")
        )

    if not any(
        (
            needs_runs_rebuild,
            needs_events_rebuild,
            needs_patch_fk_fix,
            needs_decisions_fk_fix,
            has_leftover_legacy,
        )
    ):
        return

    # 3. Esegue le ricostruzioni con PRAGMA impostati in autocommit (fuori transazione)
    with target_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        conn.execute(text("PRAGMA legacy_alter_table=ON"))
        try:
            if needs_runs_rebuild:
                _rebuild_table_preserving_data(conn, "runs", "runs_migration_tmp")
            if needs_events_rebuild:
                _rebuild_table_preserving_data(conn, "run_events", "run_events_migration_tmp")
            if needs_patch_fk_fix:
                _rebuild_table_preserving_data(conn, "patch_artifacts", "patch_artifacts_migration_tmp")
            if needs_decisions_fk_fix:
                _rebuild_table_preserving_data(conn, "agent_decisions", "agent_decisions_migration_tmp")

            conn.execute(text('DROP TABLE IF EXISTS "run_events_legacy_v1"'))
            conn.execute(text('DROP TABLE IF EXISTS "runs_legacy_v1"'))
        finally:
            conn.execute(text("PRAGMA legacy_alter_table=OFF"))
            conn.execute(text("PRAGMA foreign_keys=ON"))


def init_db() -> None:
    """Crea tutte le tabelle se non esistono e applica eventuali migrazioni compatibili."""
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    ensure_schema_compatibility(engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
