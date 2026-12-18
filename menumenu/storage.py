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
    _atomic_write(path, data)


def save_new_panel(path: Path, panel: Panel) -> None:
    """Atomically create a new panel file; never replace an existing path (race-safe)."""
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
        os.link(name, path)
    finally:
        if name is not None:
            try:
                name.unlink()
            except FileNotFoundError:
                pass


def _atomic_write(path: Path, data: str) -> None:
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

def load_tab_mode(path: Path) -> str:
    """Invalid preferences never prevent the application from starting."""
    try:
        with path.open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            return "wrap"
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("tab_overflow") in ("wrap", "scroll"):
            return data["tab_overflow"]
    except (OSError, ValueError, RecursionError):
        pass
    return "wrap"


def save_tab_mode(path: Path, mode: str) -> None:
    if mode not in ("wrap", "scroll"):
        raise ValueError("Invalid tab overflow mode.")
    _atomic_write(path, json.dumps({"tab_overflow": mode}, indent=2) + "\n")
