"""Transactional, single-writer PostgreSQL release operations."""
import os
import sys
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from events import configure, emit
from init_db import seed
from migrations.versions.baseline import DDL

LOCK = 729341051


class MigrationBusy(Exception):
    pass


class SchemaMismatch(Exception):
    pass


def signature(conn, schema):
    # Resolve regclass expressions and foreign keys relative to each schema.
    conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema}"')
    queries = [
        """SELECT table_name, column_name, data_type, is_nullable, column_default,
                  numeric_precision, numeric_scale, character_maximum_length,
                  is_identity, is_generated, collation_name
           FROM information_schema.columns WHERE table_schema=current_schema()""",
        """SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid), convalidated
           FROM pg_constraint WHERE connamespace=current_schema()::regnamespace""",
        """SELECT tablename,indexname,indexdef FROM pg_indexes
           WHERE schemaname=current_schema()""",
        """SELECT relname,relkind FROM pg_class
           WHERE relnamespace=current_schema()::regnamespace""",
    ]
    return [sorted(tuple(str(v).replace(" ON " + schema + ".", " ON ") for v in row)
                   for row in conn.exec_driver_sql(q)) for q in queries]


def verify_baseline(conn):
    actual = signature(conn, "public")
    probe = conn.begin_nested()
    conn.exec_driver_sql("CREATE SCHEMA shop_baseline_probe")
    conn.exec_driver_sql("SET LOCAL search_path TO shop_baseline_probe")
    for statement in DDL:
        conn.exec_driver_sql(statement)
    expected = signature(conn, "shop_baseline_probe")
    probe.rollback()
    if actual != expected:
        raise SchemaMismatch("Review schema before adopting revision 0001")


def migrate(url, adopt=False):
    engine = create_engine("postgresql+psycopg://", poolclass=NullPool,
                           creator=lambda: psycopg.connect(url, connect_timeout=5))
    cfg = Config(str(Path(__file__).with_name("alembic.ini")))
    with engine.begin() as conn:
        if not conn.exec_driver_sql(f"SELECT pg_try_advisory_xact_lock({LOCK})").scalar_one():
            raise MigrationBusy()
        conn.exec_driver_sql("SET LOCAL lock_timeout = '25s'")
        conn.exec_driver_sql("SET LOCAL search_path TO public")
        cfg.attributes["connection"] = conn
        if adopt:
            verify_baseline(conn)
            command.stamp(cfg, "0001")
        command.upgrade(cfg, "head")
        revision = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
    return revision


def main(action):
    configure(action)
    emit(action + "_started")
    try:
        url = os.environ["DATABASE_URL"]
        if action == "seed":
            seed(url)
            emit("seed_completed")
        else:
            revision = migrate(url, adopt=action == "adopt")
            emit(action + "_completed", revision=revision)
    except Exception as exc:
        emit(action + "_failed", level="ERROR", error_type=type(exc).__name__)
        return 2 if isinstance(exc, MigrationBusy) else 1
    return 0


if __name__ == "__main__":
    if sys.argv[1:] not in (["migrate"], ["adopt"], ["seed"]):
        sys.exit(64)
    sys.exit(main(sys.argv[1]))
