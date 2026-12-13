"""Validate and set up the Databricks side, step 0 of the build order.

    python -m core.setup_databricks --check          # auth, Unity Catalog, warehouses, Apps
    python -m core.setup_databricks --apply          # create catalog/schemas/volume/tables/views + seed registry
    python -m core.setup_databricks --migrate-local  # copy the local SQLite ledger into Databricks
    python -m core.setup_databricks --print          # print the DDL

Auth comes from the standard SDK chain: DATABRICKS_HOST + DATABRICKS_TOKEN (PAT), or
DATABRICKS_CONFIG_PROFILE pointing at a ~/.databrickscfg profile.
"""
from __future__ import annotations

import argparse
import os
import sys

from core import config
from core.schema import TABLES, ddl


def check() -> str | None:
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient()
    me = w.current_user.me()
    print(f"✓ auth: {w.config.host} as {me.user_name}")
    try:
        cats = [c.name for c in w.catalogs.list()]
        print(f"✓ unity catalog: {len(cats)} catalogs visible; target '{config.CATALOG}' "
              f"{'exists' if config.CATALOG in cats else 'will be created'}")
    except Exception as e:  # noqa: BLE001
        print(f"✗ unity catalog: {e}")
    whs = list(w.warehouses.list())
    for wh in whs:
        print(f"  warehouse {wh.id}  {wh.name}  serverless={wh.enable_serverless_compute}  state={wh.state}")
    chosen = os.environ.get("DATABRICKS_WAREHOUSE_ID") or next(
        (wh.id for wh in whs if wh.enable_serverless_compute), whs[0].id if whs else None)
    print(f"{'✓' if chosen else '✗'} warehouse: {chosen or 'none: create a serverless SQL warehouse'}")
    try:
        apps = list(w.apps.list())
        print(f"✓ databricks apps enabled ({len(apps)} apps)")
    except Exception as e:  # noqa: BLE001
        print(f"? databricks apps: {e}")
    if chosen and not os.environ.get("DATABRICKS_WAREHOUSE_ID"):
        print(f"\n→ export DATABRICKS_WAREHOUSE_ID={chosen}")
    return chosen


def apply() -> None:
    from core.store import DatabricksStore
    from core.tools.context import seed_registry
    from core import store as store_mod

    s = DatabricksStore()
    for stmt in ddl("databricks", s.name):
        print("·", stmt.split("(")[0][:100])
        s.execute(stmt)
    store_mod.set_store(s)
    seed_registry()
    print("✓ schema applied and project registry seeded")


def migrate_local() -> None:
    from core.store import DatabricksStore, SQLiteStore

    src, dst = SQLiteStore(), DatabricksStore()
    for t in TABLES:
        rows = src.query(f"SELECT * FROM {{{t}}}")
        if rows:
            dst.upsert(t, rows)
        print(f"  {t}: {len(rows)} rows")
    print("✓ local ledger copied to Databricks")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--migrate-local", action="store_true")
    ap.add_argument("--print", action="store_true")
    a = ap.parse_args()
    if a.print:
        print(";\n".join(ddl("databricks", lambda t: f"{config.CATALOG}.{t}")) + ";")
    if a.check:
        check()
    if a.apply:
        apply()
    if a.migrate_local:
        migrate_local()
    return 0


if __name__ == "__main__":
    sys.exit(main())
