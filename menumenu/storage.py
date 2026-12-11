"""Read and atomically replace versioned, declarative panel files."""

import json
import os
from pathlib import Path
import tempfile

from menumenu.model import DocumentError, Panel

MAX_BYTES = 512 * 1024


def default_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    directory = Path(base) if base and Path(base).is_absolute() else Path.home() / ".config"
    return directory / "menumenu" / "panel.json"


def load_panel(path: Path) -> Panel:
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise DocumentError("Panel file is too large.")
    try:
        return Panel.from_dict(json.loads(raw))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise DocumentError("Invalid panel JSON.") from exc


def save_panel(path: Path, panel: Panel) -> None:
    data = json.dumps(panel.validated().to_dict(), indent=2, ensure_ascii=False) + "\n"
    if len(data.encode("utf-8")) > MAX_BYTES:
        raise DocumentError("Panel file is too large.")
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            name = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if name is not None and name.exists():
            name.unlink()
