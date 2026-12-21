#!/usr/bin/env python3
"""Safely reset operational demo data in ``backend/delos.db``.

Deletes ONLY operational/test rows:
  * leads
  * chat_messages (and legacy ``messages`` if present)
  * admin_notifications / notifications
  * session_usage
  * any LangGraph SQLite checkpointer tables (``checkpoints``, ``writes``, ...)

Strictly preserves:
  * the 4 real showrooms
  * all scraped catalog items
  * the SQLite FTS5 catalog index and its shadow tables / triggers

Usage (required --yes confirmation):

    backend/.venv/bin/python scripts/reset_demo_db.py --yes
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "backend" / "delos.db"

OPERATIONAL_TABLES = (
    "admin_notifications",
    "notifications",
    "chat_messages",
    "messages",
    "session_usage",
    "leads",
)

LANGGRAPH_CHECKPOINT_TABLES = (
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
    "writes",
)


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _existing_tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {row[0] for row in rows}


def _row_count(conn: sqlite3.Connection, table: str) -> int:
    return int(
        conn.execute(f"SELECT COUNT(*) FROM {_quote_identifier(table)}").fetchone()[0]
    )


def _detect_checkpoint_tables(existing: set[str]) -> list[str]:
    return sorted(
        name
        for name in existing
        if name in LANGGRAPH_CHECKPOINT_TABLES or name.startswith("checkpoint")
    )


def _counts(conn: sqlite3.Connection, tables: list[str]) -> dict[str, int]:
    return {table: _row_count(conn, table) for table in tables}


def _print_report(
    title: str,
    conn: sqlite3.Connection,
    operational_present: list[str],
    operational_absent: list[str],
    checkpoint_tables: list[str],
    preserved_tables: list[str],
) -> None:
    print(title)
    print("  Operational tables:")
    for table in operational_present:
        print(f"    {table}: {_row_count(conn, table)}")
    for table in operational_absent:
        print(f"    {table}: (absent)")
    if checkpoint_tables:
        for table in checkpoint_tables:
            print(f"    {table}: {_row_count(conn, table)}")
    else:
        print("    langgraph checkpoint tables: (none present)")
    print("  Preserved tables:")
    for table in preserved_tables:
        print(f"    {table}: {_row_count(conn, table)}")


def reset_database(db_path: Path) -> int:
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}")
        return 1

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        existing = _existing_tables(conn)

        checkpoint_tables = _detect_checkpoint_tables(existing)
        operational_present = [
            table for table in OPERATIONAL_TABLES if table in existing and table != "leads"
        ]
        operational_absent = [
            table for table in OPERATIONAL_TABLES if table not in existing
        ]
        operational_present.extend(
            table for table in checkpoint_tables if table not in operational_present
        )
        if "leads" in existing:
            operational_present.append("leads")

        cleared_set = set(operational_present)
        preserved_tables = sorted(name for name in existing if name not in cleared_set)

        # Delete children before parents (notifications -> leads).
        delete_order = [
            table for table in operational_present if table != "leads"
        ]
        if "leads" in operational_present:
            delete_order.append("leads")

        before = _counts(conn, operational_present + preserved_tables)

        print(f"Database: {db_path}")
        _print_report(
            "Before reset:",
            conn,
            operational_present,
            operational_absent,
            checkpoint_tables,
            preserved_tables,
        )

        with conn:
            for table in delete_order:
                conn.execute(f"DELETE FROM {_quote_identifier(table)}")

        after = _counts(conn, operational_present + preserved_tables)

        _print_report(
            "After reset:",
            conn,
            operational_present,
            operational_absent,
            checkpoint_tables,
            preserved_tables,
        )

        broken_preserved = [
            table
            for table in preserved_tables
            if before.get(table) != after.get(table)
        ]
        leftover_operational = [
            table for table in operational_present if after.get(table, 0) != 0
        ]
        if broken_preserved or leftover_operational:
            if broken_preserved:
                print(f"ERROR: preserved tables changed: {broken_preserved}")
            if leftover_operational:
                print(f"ERROR: operational tables not empty: {leftover_operational}")
            return 1

        print(
            f"Reset OK — cleared {sum(before[t] for t in operational_present)} operational rows; "
            f"preserved {len(preserved_tables)} tables intact."
        )
        return 0
    finally:
        conn.close()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Delete operational demo rows (leads, chats, notifications, session usage, "
            "checkpoint tables) from backend/delos.db while preserving showrooms, "
            "catalog items and the FTS5 search index."
        )
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Required confirmation flag: actually perform the reset.",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to the SQLite database (default: {DEFAULT_DB_PATH})",
    )
    args = parser.parse_args(argv)
    if not args.yes:
        parser.error(
            "Refusing to reset without --yes (this deletes demo leads/chats/notifications)."
        )
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return reset_database(args.db.expanduser().resolve())


if __name__ == "__main__":
    raise SystemExit(main())
