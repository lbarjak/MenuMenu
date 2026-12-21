"""Read and atomically replace versioned, declarative panel files."""

import json
import os
from pathlib import Path
import tempfile

from menumenu.model import DocumentError, Panel

MAX_BYTES = 512 * 1024
MAX_PREFERENCES_BYTES = 64 * 1024
MAX_FAVORITE_CHOICES = 100
MAX_FAVORITE_TEXT = 200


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
            raw = stream.read(MAX_PREFERENCES_BYTES + 1)
        if len(raw) > MAX_PREFERENCES_BYTES:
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


def _clean_favorite_entry(entry) -> dict | None:
    if isinstance(entry, str):
        entry = {"id": entry, "label": entry}
    if not isinstance(entry, dict):
        return None
    choice_id = entry.get("id")
    if not isinstance(choice_id, str) or not choice_id.strip() or len(choice_id) > MAX_FAVORITE_TEXT:
        return None
    cleaned = {"id": choice_id}
    for key in ("label", "detail", "group"):
        value = entry.get(key, "")
        if not isinstance(value, str):
            return None
        value = " ".join(value.split())
        if len(value) > MAX_FAVORITE_TEXT:
            value = value[:MAX_FAVORITE_TEXT - 3] + "..."
        cleaned[key] = value
    cleaned["label"] = cleaned["label"] or choice_id
    return cleaned


def load_favorite_choices(path: Path, adapter_id: str) -> list[dict]:
    """Return bounded, sanitized MenuMenu favorite choice metadata for one adapter."""
    data = load_preferences(path)
    book = data.get("favorite_choices")
    if not isinstance(book, dict):
        return []
    raw = book.get(adapter_id)
    if not isinstance(raw, list):
        return []
    result = []
    seen = set()
    for entry in raw[:MAX_FAVORITE_CHOICES]:
        cleaned = _clean_favorite_entry(entry)
        if cleaned is None or cleaned["id"] in seen:
            continue
        seen.add(cleaned["id"])
        result.append(cleaned)
    return result


def save_favorite_choices(path: Path, adapter_id: str, entries) -> None:
    """Persist favorite choices in MenuMenu preferences only (never adapter config)."""
    if not isinstance(adapter_id, str) or not adapter_id.strip() or len(adapter_id) > 120:
        raise ValueError("Invalid adapter id.")
    if not isinstance(entries, (list, tuple)):
        raise ValueError("Favorite choices must be a list.")
    cleaned = []
    seen = set()
    for entry in entries:
        item = _clean_favorite_entry(entry)
        if item is None or item["id"] in seen:
            continue
        seen.add(item["id"])
        cleaned.append(item)
        if len(cleaned) >= MAX_FAVORITE_CHOICES:
            break
    data = load_preferences(path)
    book = data.get("favorite_choices")
    if not isinstance(book, dict):
        book = {}
    if cleaned:
        book[adapter_id] = cleaned
    else:
        book.pop(adapter_id, None)
    if book:
        data["favorite_choices"] = book
    else:
        data.pop("favorite_choices", None)
    encoded = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if len(encoded.encode("utf-8")) > MAX_PREFERENCES_BYTES:
        raise ValueError("Preferences file would be too large.")
    _atomic_write(path, encoded)
