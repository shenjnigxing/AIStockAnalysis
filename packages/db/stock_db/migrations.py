"""Versioned schema migrations.

The previous implementation created tables with create_all and then patched
columns with hand-written ALTER TABLE statements. That breaks as soon as a
column is added to any table other than the four hard-coded ones, and it
cannot express a data backfill.

This module keeps an ordered list of migrations, records the applied version
in schema_migrations and runs only what is missing. Re-running is safe.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from stock_common.clock import utcnow
from stock_db.base import Base
from stock_db.models import SchemaMigration
from stock_db.session import get_engine, get_session_factory


@dataclass(frozen=True)
class Migration:
    """One ordered schema change."""

    version: int
    name: str
    statements: tuple[str, ...] = field(default_factory=tuple)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(1, "baseline_schema", ()),
    Migration(
        2,
        "add_source_provider",
        (
            "ALTER TABLE daily_bars ADD COLUMN source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE minute_bars ADD COLUMN source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE realtime_quotes ADD COLUMN source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE screener_runs ADD COLUMN source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
        ),
    ),
    Migration(
        3,
        "add_event_feeds",
        (
            """
            CREATE TABLE IF NOT EXISTS event_feeds (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                symbol VARCHAR(16) NOT NULL,
                event_date DATE NOT NULL,
                event_type VARCHAR(32) NOT NULL DEFAULT 'announcement',
                title VARCHAR(256) NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT '',
                source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
                created_at DATETIME NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_event_feeds_symbol ON event_feeds (symbol)",
            "CREATE INDEX IF NOT EXISTS ix_event_feeds_event_date ON event_feeds (event_date)",
        ),
    ),
    Migration(
        4,
        "add_replay_comments_and_live_whitelist",
        (
            """
            CREATE TABLE IF NOT EXISTS replay_comments (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                replay_record_id INTEGER NOT NULL,
                body TEXT NOT NULL DEFAULT '',
                created_at DATETIME NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_replay_comments_record ON replay_comments (replay_record_id)",
            """
            CREATE TABLE IF NOT EXISTS strategy_live_whitelist (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                strategy_key VARCHAR(64) NOT NULL,
                enabled BOOLEAN NOT NULL DEFAULT 0,
                updated_at DATETIME NOT NULL
            )
            """,
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_live_whitelist_strategy ON strategy_live_whitelist (strategy_key)",
        ),
    ),
    Migration(
        5,
        "add_paper_account_valuation_date",
        ("ALTER TABLE paper_accounts ADD COLUMN last_valuation_date DATE",),
    ),
    Migration(
        6,
        "add_recommendation_snapshots_and_backtest_compare",
        (
            """
            CREATE TABLE IF NOT EXISTS recommendation_snapshots (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                recommendation_run_id INTEGER NOT NULL,
                symbol VARCHAR(16) NOT NULL,
                trade_date DATE NOT NULL,
                recommendation_level VARCHAR(8) NOT NULL DEFAULT 'C',
                total_score FLOAT NOT NULL DEFAULT 0,
                snapshot_json TEXT NOT NULL DEFAULT '{}',
                created_at DATETIME NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_rec_snapshots_run ON recommendation_snapshots (recommendation_run_id)",
            """
            CREATE TABLE IF NOT EXISTS backtest_compare_records (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                base_job_id INTEGER NOT NULL,
                compare_job_id INTEGER NOT NULL,
                diff_json TEXT NOT NULL DEFAULT '{}',
                created_at DATETIME NOT NULL
            )
            """,
        ),
    ),
    Migration(
        7,
        "add_live_order_broker_id",
        ("ALTER TABLE live_orders ADD COLUMN broker_order_id VARCHAR(64) NOT NULL DEFAULT ''",),
    ),
    Migration(
        8,
        "add_research_pipeline_runs",
        (
            """
            CREATE TABLE IF NOT EXISTS research_pipeline_runs (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                status VARCHAR(32) NOT NULL DEFAULT 'completed',
                market_state VARCHAR(16) NOT NULL DEFAULT 'neutral',
                provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
                universe_json TEXT NOT NULL DEFAULT '[]',
                steps_json TEXT NOT NULL DEFAULT '[]',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                started_at DATETIME NOT NULL,
                finished_at DATETIME,
                created_at DATETIME NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_pipeline_runs_created ON research_pipeline_runs (created_at)",
        ),
    ),
    Migration(
        9,
        "add_actual_upstream_provider",
        (
            "ALTER TABLE daily_bars ADD COLUMN upstream_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE minute_bars ADD COLUMN upstream_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE realtime_quotes ADD COLUMN upstream_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
        ),
    ),
    Migration(
        10,
        "add_backtest_trade_signal_provenance",
        (
            "ALTER TABLE backtest_trades ADD COLUMN signal_date DATE",
            "ALTER TABLE backtest_trades ADD COLUMN signal_price FLOAT",
        ),
    ),
    Migration(
        11,
        "add_research_snapshot_provenance",
        (
            "ALTER TABLE daily_bars ADD COLUMN adjustment_basis VARCHAR(16) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE daily_bars ADD COLUMN ingested_at DATETIME",
            "ALTER TABLE backtest_jobs ADD COLUMN data_snapshot_id INTEGER",
            "ALTER TABLE backtest_jobs ADD COLUMN data_snapshot_sha256 VARCHAR(64)",
            "ALTER TABLE backtest_jobs ADD COLUMN code_commit_sha VARCHAR(40)",
            "ALTER TABLE backtest_jobs ADD COLUMN strategy_version VARCHAR(64)",
            "ALTER TABLE backtest_jobs ADD COLUMN cost_model_version VARCHAR(64)",
        ),
    ),
    Migration(
        12,
        "add_a_share_execution_constraint_metadata",
        (
            "ALTER TABLE daily_bars ADD COLUMN is_suspended BOOLEAN",
            "ALTER TABLE daily_bars ADD COLUMN limit_up_price FLOAT",
            "ALTER TABLE daily_bars ADD COLUMN limit_down_price FLOAT",
            "ALTER TABLE daily_bars ADD COLUMN limit_rule_source VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE daily_bars ADD COLUMN limit_rule_version VARCHAR(32) NOT NULL DEFAULT 'unknown'",
        ),
    ),
    Migration(
        13,
        "add_strategy_validation_promotion_gate",
        (
            "ALTER TABLE strategy_definitions ADD COLUMN validation_status VARCHAR(16) NOT NULL DEFAULT 'disabled'",
            "ALTER TABLE strategy_definitions ADD COLUMN validation_report_json TEXT NOT NULL DEFAULT '{}'",
        ),
    ),
    Migration(
        14,
        "add_point_in_time_security_snapshots",
        (
            """
            CREATE TABLE IF NOT EXISTS security_pit_snapshots (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                symbol VARCHAR(16) NOT NULL,
                trade_date DATE NOT NULL,
                security_name VARCHAR(128) NOT NULL DEFAULT '',
                is_st BOOLEAN,
                industry_standard VARCHAR(64) NOT NULL DEFAULT '',
                industry_code VARCHAR(64) NOT NULL DEFAULT '',
                industry_name VARCHAR(128) NOT NULL DEFAULT '',
                total_market_cap FLOAT,
                float_market_cap FLOAT,
                source_as_of_date DATE,
                source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
                upstream_provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
                ingested_at DATETIME NOT NULL,
                CONSTRAINT uq_security_pit_symbol_date UNIQUE (symbol, trade_date)
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_security_pit_snapshots_symbol ON security_pit_snapshots (symbol)",
            "CREATE INDEX IF NOT EXISTS ix_security_pit_snapshots_trade_date ON security_pit_snapshots (trade_date)",
        ),
    ),
    Migration(
        15,
        "add_event_publication_time_provenance",
        (
            "ALTER TABLE event_feeds ADD COLUMN published_at DATETIME",
            "ALTER TABLE event_feeds ADD COLUMN upstream_provider VARCHAR(32) NOT NULL DEFAULT 'unknown'",
            "ALTER TABLE event_feeds ADD COLUMN source_url VARCHAR(1024) NOT NULL DEFAULT ''",
        ),
    ),
    Migration(
        16,
        "add_point_in_time_market_state_snapshots",
        (
            """
            CREATE TABLE IF NOT EXISTS market_state_snapshots (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                trade_date DATE NOT NULL,
                market_state VARCHAR(16) NOT NULL,
                benchmark_symbol VARCHAR(16) NOT NULL,
                index_return_pct FLOAT NOT NULL,
                advances INTEGER NOT NULL,
                declines INTEGER NOT NULL,
                unchanged INTEGER NOT NULL,
                total_amount FLOAT NOT NULL,
                volatility_pct FLOAT NOT NULL,
                source_as_of_at DATETIME NOT NULL,
                published_at DATETIME NOT NULL,
                source_provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
                upstream_provider VARCHAR(32) NOT NULL DEFAULT 'unknown',
                evidence_sha256 VARCHAR(64) NOT NULL,
                ingested_at DATETIME NOT NULL,
                CONSTRAINT uq_market_state_trade_date UNIQUE (trade_date)
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_market_state_snapshots_trade_date ON market_state_snapshots (trade_date)",
            "CREATE INDEX IF NOT EXISTS ix_market_state_snapshots_published_at ON market_state_snapshots (published_at)",
        ),
    ),
)

LATEST_VERSION = max(item.version for item in MIGRATIONS)


def _applied_versions(session: Session) -> set[int]:
    rows = session.query(SchemaMigration.version).all()
    return {int(row[0]) for row in rows}


def run_migrations(session: Session | None = None) -> list[int]:
    """Apply every pending migration and return the versions that ran."""
    own_session = session is None
    session = session or get_session_factory()()
    try:
        Base.metadata.create_all(bind=session.get_bind())
        applied = _applied_versions(session)
        executed: list[int] = []
        for migration in sorted(MIGRATIONS, key=lambda item: item.version):
            if migration.version in applied:
                continue
            for statement in migration.statements:
                try:
                    session.execute(text(statement))
                except OperationalError:
                    # Column or table already present: the migration is idempotent.
                    session.rollback()
                    session.add(
                        SchemaMigration(
                            version=migration.version,
                            name=migration.name,
                            applied_at=utcnow(),
                        )
                    )
                    session.commit()
                    break
            else:
                session.add(
                    SchemaMigration(
                        version=migration.version,
                        name=migration.name,
                        applied_at=utcnow(),
                    )
                )
            session.commit()
            executed.append(migration.version)
        return executed
    finally:
        if own_session:
            session.close()


def current_version() -> int:
    """Return the highest applied migration version."""
    session = get_session_factory()()
    try:
        versions = _applied_versions(session)
        return max(versions) if versions else 0
    finally:
        session.close()


def pending_versions() -> list[int]:
    """Return the migration versions that have not been applied yet."""
    session = get_session_factory()()
    try:
        applied = _applied_versions(session)
        return [m.version for m in MIGRATIONS if m.version not in applied]
    finally:
        session.close()


def init_db() -> None:
    """Create the schema and bring it up to the latest migration version."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    run_migrations()


def table_columns(table_name: str) -> set[str]:
    """Return the column names of an existing table."""
    inspector = inspect(get_engine())
    return {column["name"] for column in inspector.get_columns(table_name)}
