"""Config loading shared by every agent, tool and the app."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader (no dependency). Real environment variables win over the file."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        if v and not os.environ.get(k.strip()):
            os.environ[k.strip()] = v


_load_dotenv()


def _load(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache
def projects() -> dict[str, dict[str, Any]]:
    data = _load(ROOT / "config" / "projects.yaml")
    return {p["project_id"]: p for p in data["projects"]}


@lru_cache
def pipeline(name: str) -> dict[str, Any]:
    return _load(ROOT / "pipelines" / name / "pipeline.yaml")


@lru_cache
def taxonomy(name: str = "objection_ledger") -> dict[str, Any]:
    return _load(ROOT / pipeline(name)["taxonomy"])


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def backend() -> str:
    """'databricks' when a warehouse is configured, else 'sqlite' (local dev / tests).

    An unattended cloud run (LEDGER_RUNTIME=cloud) must never fall back to SQLite: the container's
    disk is thrown away after the run, so the run would "succeed" while storing nothing.
    """
    b = env("LEDGER_BACKEND") or ("databricks" if env("DATABRICKS_WAREHOUSE_ID") else "sqlite")
    if env("LEDGER_RUNTIME") == "cloud" and b != "databricks":
        raise RuntimeError("LEDGER_RUNTIME=cloud requires the Databricks backend: set DATABRICKS_HOST, "
                           "DATABRICKS_TOKEN (or OAuth M2M) and DATABRICKS_WAREHOUSE_ID in the cloud environment")
    return b


CATALOG = env("LEDGER_CATALOG", "brightnight_demo")
RAW_VOLUME = f"/Volumes/{CATALOG}/shared/raw"
LOCAL_DATA = Path(env("LEDGER_LOCAL_DATA", str(ROOT / "data")))
