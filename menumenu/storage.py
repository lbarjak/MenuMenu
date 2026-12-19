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

def load_preferences(path: Path) -> dict:
    """Read small UI preferences; malformed files never prevent startup."""
    try:
        with path.open("rb") as stream:
            raw = stream.read(4097)
        if len(raw) > 4096:
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def save_preference(path: Path, key: str, value) -> None:
    if key not in ("tab_overflow", "skin"):
        raise ValueError("Unknown preference key.")
    data = load_preferences(path)
    data[key] = value
    _atomic_write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")


def load_tab_mode(path: Path) -> str:
    """Invalid preferences never prevent the application from starting."""
    data = load_preferences(path)
    return data["tab_overflow"] if data.get("tab_overflow") in ("wrap", "scroll") else "wrap"


def save_tab_mode(path: Path, mode: str) -> None:
    if mode not in ("wrap", "scroll"):
        raise ValueError("Invalid tab overflow mode.")
    save_preference(path, "tab_overflow", mode)


def load_skin_id(path: Path) -> str:
    data = load_preferences(path)
    return data["skin"] if data.get("skin") in ("light", "dark") else "dark"


def save_skin_id(path: Path, skin_id: str) -> None:
    if skin_id not in ("light", "dark"):
        raise ValueError("Invalid visual skin.")
    save_preference(path, "skin", skin_id)
