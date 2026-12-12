"""Read-only, cached SQLite access layer.

Each database is opened once per run and every query goes through a small
cache keyed by (database, sql, parameters). Tables are indexed in memory once
so per-case retrieval is O(log n) dictionary lookups rather than repeated full
table scans.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

_COLUMNS_CACHE: dict[str, list[str]] = {}
_TABLES_CACHE: dict[str, list[str]] = {}
_QUERY_CACHE: dict[tuple[str, str, tuple], tuple[tuple, ...]] = {}


def tables(db_path: str | Path) -> list[str]:
    key = str(db_path)
    if key not in _TABLES_CACHE:
        conn = sqlite3.connect(f"file:{key}?mode=ro", uri=True)
        try:
            rows = conn.execute(
                "select name from sqlite_master where type='table' order by name"
            ).fetchall()
            _TABLES_CACHE[key] = [r[0] for r in rows]
        finally:
            conn.close()
    return list(_TABLES_CACHE[key])


def columns(db_path: str | Path, table: str) -> list[str]:
    key = f"{db_path}::{table}"
    if key not in _COLUMNS_CACHE:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            rows = conn.execute(f"pragma table_info({table})").fetchall()
            _COLUMNS_CACHE[key] = [r[1] for r in rows]
        finally:
            conn.close()
    return list(_COLUMNS_CACHE[key])


def query(db_path: str | Path, sql: str, params: Iterable[Any] = ()) -> tuple[tuple, ...]:
    cache_key = (str(db_path), sql, tuple(params))
    if cache_key not in _QUERY_CACHE:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, tuple(params)).fetchall()
            _QUERY_CACHE[cache_key] = tuple(tuple(r) for r in rows)
        finally:
            conn.close()
    return _QUERY_CACHE[cache_key]


def rows_as_dicts(db_path: str | Path, table: str, where: str = "1=1",
                  params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    path = str(db_path)
    cols = columns(path, table)
    tuples = query(path, f"select * from {table} where {where}", params)
    return [dict(zip(cols, row)) for row in tuples]


def group(rows: list[dict], key_field: str) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[str(row[key_field])].append(row)
    return dict(grouped)
