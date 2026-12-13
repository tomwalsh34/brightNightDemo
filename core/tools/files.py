"""Raw file storage: a Unity Catalog Volume in Databricks, ./data/raw locally."""
from __future__ import annotations

import io

from core import config


def save_raw(content: bytes, rel_path: str) -> str:
    if config.backend() == "databricks":
        from databricks.sdk import WorkspaceClient

        path = f"{config.RAW_VOLUME}/{rel_path}"
        WorkspaceClient().files.upload(path, io.BytesIO(content), overwrite=True)
        return path
    path = config.LOCAL_DATA / "raw" / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return str(path)


def list_drop(folder: str) -> list[str]:
    """Files waiting in a drop folder (local path, or a Volume path when it starts with /Volumes)."""
    if folder.startswith("/Volumes"):
        from databricks.sdk import WorkspaceClient

        return [e.path for e in WorkspaceClient().files.list_directory_contents(folder) if not e.is_directory]
    p = config.ROOT / folder
    return sorted(str(f) for f in p.glob("*") if f.is_file()) if p.exists() else []


def read_drop(path: str) -> bytes:
    if path.startswith("/Volumes"):
        from databricks.sdk import WorkspaceClient

        return WorkspaceClient().files.download(path).contents.read()
    with open(path, "rb") as f:
        return f.read()
