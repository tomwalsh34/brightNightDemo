"""Raw file storage: a Unity Catalog Volume in Databricks, ./data/raw locally."""
from __future__ import annotations

import io
from pathlib import Path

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


DROP_ROOT = config.ROOT / "data" / "file_drop"


def _volume_ok(path: str) -> bool:
    """Only this catalog's Volumes, no '..' segments."""
    return path.startswith(f"/Volumes/{config.CATALOG}/") and ".." not in path.split("/")


def _local(path: str) -> Path:
    """Resolve a local drop path and refuse anything outside data/file_drop (no /etc, /proc, '..')."""
    p = Path(path)
    p = (p if p.is_absolute() else config.ROOT / p).resolve()
    root = DROP_ROOT.resolve()
    if p != root and root not in p.parents:
        raise PermissionError(f"file drops must live under {DROP_ROOT.relative_to(config.ROOT)}/ "
                              f"or /Volumes/{config.CATALOG}/; refused {path}")
    return p


def list_drop(folder: str) -> list[str]:
    """Files waiting in a drop folder (under data/file_drop, or a Volume path in this catalog)."""
    if folder.startswith("/Volumes"):
        if not _volume_ok(folder):
            raise PermissionError(f"only /Volumes/{config.CATALOG}/... drop folders are allowed; refused {folder}")
        from databricks.sdk import WorkspaceClient

        return [e.path for e in WorkspaceClient().files.list_directory_contents(folder) if not e.is_directory]
    p = _local(folder)
    return sorted(str(f) for f in p.glob("*") if f.is_file()) if p.exists() else []


def read_drop(path: str) -> bytes:
    if path.startswith("/Volumes"):
        if not _volume_ok(path):
            raise PermissionError(f"refused {path}")
        from databricks.sdk import WorkspaceClient

        return WorkspaceClient().files.download(path).contents.read()
    return _local(path).read_bytes()
