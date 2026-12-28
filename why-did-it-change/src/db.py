"""SQLite helpers to load CSV data and run named queries from sql/kpi_queries.sql."""

from pathlib import Path
import sqlite3
import pandas as pd


SQL_FILE = Path(__file__).resolve().parent.parent / "sql" / "kpi_queries.sql"


def load_quarterly_to_sqlite(csv_path: str | Path, db_path: str = ":memory:") -> sqlite3.Connection:
    """Load quarterly CSV into a SQLite table named 'quarterly_metrics'."""
    df = pd.read_csv(csv_path)
    conn = sqlite3.connect(db_path)
    df.to_sql("quarterly_metrics", conn, if_exists="replace", index=False)
    return conn


def load_transactions_to_sqlite(
    csv_path: str | Path | None = None,
    df: pd.DataFrame | None = None,
    db_path: str = ":memory:",
) -> sqlite3.Connection:
    """Load transaction CSV or DataFrame into SQLite table 'transactions'."""
    if df is None:
        if csv_path is None:
            raise ValueError("Provide either csv_path or df.")
        df = pd.read_csv(csv_path)
    conn = sqlite3.connect(db_path)
    df.to_sql("transactions", conn, if_exists="replace", index=False)
    return conn


def read_named_query(name: str, sql_path: Path = SQL_FILE) -> str:
    """Read a query marked with '-- name: <name>' from kpi_queries.sql."""
    text = sql_path.read_text(encoding="utf-8")
    marker = f"-- name: {name}"
    if marker not in text:
        raise KeyError(f"Query '{name}' not found in {sql_path}")

    section = text.split(marker, maxsplit=1)[1]
    # Stop at the next named query marker, if any.
    if "-- name:" in section:
        section = section.split("-- name:", maxsplit=1)[0]
    return section.strip()


def run_named_query(
    conn: sqlite3.Connection,
    name: str,
    params: dict | tuple | None = None,
    sql_path: Path = SQL_FILE,
) -> pd.DataFrame:
    """Execute a named query and return results as a pandas DataFrame."""
    query = read_named_query(name, sql_path=sql_path)
    return pd.read_sql_query(query, conn, params=params)
