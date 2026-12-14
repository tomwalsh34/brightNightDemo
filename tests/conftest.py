"""Tests always run locally, whatever .env says: SQLite, and raw files in a throwaway directory.

This runs before any `core` import, so config never selects the Databricks backend and
files.save_raw never uploads test fixtures to the Unity Catalog Volume.
"""
import os
import tempfile

os.environ["LEDGER_BACKEND"] = "sqlite"
os.environ["LEDGER_LOCAL_DATA"] = tempfile.mkdtemp(prefix="ledger-tests-")
os.environ["DATABRICKS_WAREHOUSE_ID"] = ""
os.environ.pop("LEDGER_RUNTIME", None)
