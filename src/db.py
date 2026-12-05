"""Shared helpers: database path, query runner, named-query loader."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "processed" / "pharma.db"
SQL = ROOT / "sql"


def connect() -> sqlite3.Connection:
    if not DB.exists():
        raise FileNotFoundError(f"{DB} not found. Run: python src/load_to_sql.py")
    return sqlite3.connect(DB)


def query(sql: str, params: tuple | dict = ()) -> pd.DataFrame:
    with connect() as con:
        return pd.read_sql_query(sql, con, params=params)


def named_queries(filename: str) -> dict[str, str]:
    """Split a .sql file into {name: sql} using '-- name: <name>' markers."""
    text = (SQL / filename).read_text()
    parts = re.split(r"^-- name:\s*(\w+)\s*$", text, flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}
