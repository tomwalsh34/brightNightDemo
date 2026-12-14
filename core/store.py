"""Storage behind one small interface: SQLite for local dev/tests, Databricks SQL warehouse in prod.

    store = get_store()
    store.query("SELECT * FROM {ledger.records} WHERE project_id = :p", {"p": "DSB"})
    store.upsert("ledger.records", rows)

Databricks auth uses the standard SDK chain (PAT via DATABRICKS_TOKEN, a CLI profile, or the
Databricks App service principal). Pass `access_token=` for on-behalf-of-user (OBO) writes
from the app.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import date, datetime
from typing import Any, Iterable

from core import config
from core.schema import APPEND_ONLY, TABLES, ddl, render


def _clean(v: Any) -> Any:
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


class Store:
    dialect: str

    def name(self, logical: str) -> str:  # pragma: no cover - abstract
        raise NotImplementedError

    def sql(self, text: str) -> str:
        return render(text, self.name)

    # ---- implemented by subclasses
    def execute(self, sql: str, params: dict | None = None) -> None: ...
    def query(self, sql: str, params: dict | None = None) -> list[dict]: ...
    def upsert(self, table: str, rows: Iterable[dict]) -> int: ...

    def insert(self, table: str, rows: Iterable[dict]) -> int:
        return self.upsert(table, rows)

    def scalar(self, sql: str, params: dict | None = None) -> Any:
        rows = self.query(sql, params)
        return next(iter(rows[0].values())) if rows else None

    def init_schema(self) -> None:
        for stmt in ddl(self.dialect, self.name):
            self.execute(stmt)


# --------------------------------------------------------------------------- SQLite
class SQLiteStore(Store):
    dialect = "sqlite"

    def __init__(self, path: str | None = None):
        path = path or str(config.LOCAL_DATA / "ledger.db")
        if path != ":memory:":
            config.LOCAL_DATA.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self.init_schema()

    def name(self, logical: str) -> str:
        return logical.replace(".", "__")

    def execute(self, sql: str, params: dict | None = None) -> None:
        with self._lock:
            self._conn.execute(self.sql(sql), {k: _clean(v) for k, v in (params or {}).items()})
            self._conn.commit()

    def query(self, sql: str, params: dict | None = None) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(self.sql(sql), {k: _clean(v) for k, v in (params or {}).items()})
            return [dict(r) for r in cur.fetchall()]

    def upsert(self, table: str, rows: Iterable[dict]) -> int:
        rows = list(rows)
        if not rows:
            return 0
        spec = TABLES[table]
        cols = [c for c in spec["cols"] if any(c in r for r in rows)]
        updates = [] if table in APPEND_ONLY else [c for c in cols if c not in spec["pk"]]
        sql = (
            f"INSERT INTO {self.name(table)} ({', '.join(cols)}) "
            f"VALUES ({', '.join(':' + c for c in cols)}) "
            f"ON CONFLICT ({', '.join(spec['pk'])}) DO "
            + (f"UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in updates)}" if updates else "NOTHING")
        )
        with self._lock:
            self._conn.executemany(sql, [{c: _clean(r.get(c)) for c in cols} for r in rows])
            self._conn.commit()
        return len(rows)


# --------------------------------------------------------------------------- Databricks
class DatabricksStore(Store):
    dialect = "databricks"
    _CAST = {"STR": "STRING", "INT": "BIGINT", "REAL": "DOUBLE", "TS": "TIMESTAMP", "DATE": "DATE"}

    def __init__(self, access_token: str | None = None, warehouse_id: str | None = None):
        from databricks import sql as dbsql
        from databricks.sdk.core import Config

        self.catalog = config.CATALOG
        wh = warehouse_id or config.env("DATABRICKS_WAREHOUSE_ID")
        if not wh:
            raise RuntimeError("DATABRICKS_WAREHOUSE_ID is not set")
        cfg = Config()
        host = cfg.host.replace("https://", "").rstrip("/")
        kwargs: dict[str, Any] = {
            "server_hostname": host, "http_path": f"/sql/1.0/warehouses/{wh}",
            # Bounded waits: a dead host or network must fail a tool call, not hang the run.
            "_socket_timeout": 180, "_retry_stop_after_attempts_duration": 300,
            # Results are small; skip Cloud Fetch so no cloud-storage hosts need network access.
            "use_cloud_fetch": False,
        }
        if access_token:  # on-behalf-of-user token
            kwargs["access_token"] = access_token
        else:
            kwargs["credentials_provider"] = lambda: cfg.authenticate
        self._dbsql, self._kwargs = dbsql, kwargs
        self._conn = dbsql.connect(**kwargs)
        self._lock = threading.Lock()

    def _reconnect(self) -> None:
        try:
            self._conn.close()
        except Exception:  # noqa: BLE001  (already dead)
            pass
        self._conn = self._dbsql.connect(**self._kwargs)

    def _is_connection_error(self, e: Exception) -> bool:
        exc = self._dbsql.exc
        if isinstance(e, (exc.RequestError, exc.InterfaceError, exc.CursorAlreadyClosedError)):
            return True
        return isinstance(e, exc.ServerOperationError) and "session" in str(e).lower()

    def name(self, logical: str) -> str:
        return f"{self.catalog}.{logical}"

    def _run(self, sql: str, params: dict | None, fetch: bool):
        """Run one statement. If the session died (warehouse auto-stopped overnight, network blip),
        reconnect once and retry. Every write here is a MERGE or CREATE OR REPLACE, so a retry is safe."""
        bound = {k: _clean(v) for k, v in (params or {}).items()} or None
        with self._lock:
            for attempt in (1, 2):
                try:
                    with self._conn.cursor() as cur:
                        cur.execute(self.sql(sql), bound)
                        if fetch:
                            cols = [d[0] for d in cur.description or []]
                            return [dict(zip(cols, r)) for r in cur.fetchall()]
                        return None
                except Exception as e:  # noqa: BLE001
                    if attempt == 2 or not self._is_connection_error(e):
                        raise
                    self._reconnect()

    def execute(self, sql: str, params: dict | None = None) -> None:
        self._run(sql, params, False)

    def query(self, sql: str, params: dict | None = None) -> list[dict]:
        rows = self._run(sql, params, True) or []
        return [{k: (v.isoformat() if isinstance(v, (datetime, date)) else v) for k, v in r.items()} for r in rows]

    def upsert(self, table: str, rows: Iterable[dict], batch: int = 40) -> int:
        rows = list(rows)
        if not rows:
            return 0
        spec = TABLES[table]
        # Delta has no primary key: collapse same-key rows (last wins) so MERGE matches SQLite's ON CONFLICT.
        rows = list({tuple(r.get(k) for k in spec["pk"]): r for r in rows}.values())
        cols = [c for c in spec["cols"] if any(c in r for r in rows)]
        on = " AND ".join(f"t.{k} = s.{k}" for k in spec["pk"])
        updates = "" if table in APPEND_ONLY else ", ".join(f"t.{c} = s.{c}" for c in cols if c not in spec["pk"])
        for i in range(0, len(rows), batch):
            chunk = rows[i : i + batch]
            params: dict[str, Any] = {}
            selects = []
            for j, r in enumerate(chunk):
                parts = []
                for c in cols:
                    p = f"p{j}_{c}"
                    params[p] = _clean(r.get(c))
                    parts.append(f"CAST(:{p} AS {self._CAST[spec['cols'][c]]}) AS {c}")
                selects.append("SELECT " + ", ".join(parts))
            src = " UNION ALL ".join(selects)
            sql = (
                f"MERGE INTO {self.name(table)} t USING ({src}) s ON {on} "
                + (f"WHEN MATCHED THEN UPDATE SET {updates} " if updates else "")
                + f"WHEN NOT MATCHED THEN INSERT ({', '.join(cols)}) VALUES ({', '.join('s.' + c for c in cols)})"
            )
            self._run(sql, params, False)
        return len(rows)


_store: Store | None = None


def get_store() -> Store:
    global _store
    if _store is None:
        _store = DatabricksStore() if config.backend() == "databricks" else SQLiteStore()
    return _store


def set_store(store: Store) -> None:
    """Tests inject an in-memory store."""
    global _store
    _store = store
