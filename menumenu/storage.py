"""Read and atomically replace versioned, declarative panel files."""

import json
import os
from pathlib import Path
import re
import tempfile
import threading
from functools import wraps

from menumenu.model import DocumentError, Panel

MAX_BYTES = 512 * 1024
MAX_PREFERENCES_BYTES = 512 * 1024
MAX_FAVORITE_CHOICES = 100
MAX_FAVORITE_TEXT = 200
MAX_SAVED_FORMS = 100
MAX_SAVED_FORM_FIELDS = 30
MAX_SAVED_FORM_ID = 64
MAX_SAVED_FORM_VALUE = 1024
_SECRET_FIELD_RE = re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|credential|auth)")
_PREFERENCES_LOCK = threading.RLock()


def _serialized_preferences_write(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        with _PREFERENCES_LOCK:
            return function(*args, **kwargs)
    return wrapper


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


def _load_preferences_for_update(path: Path) -> dict:
    """Strictly load preferences for a read-modify-write update.

    A malformed or oversized existing file must never be silently replaced by a
    partial preferences document; the save caller reports the failure instead.
    """
    if not path.exists():
        return {}
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_PREFERENCES_BYTES + 1)
    except OSError:
        raise
    if len(raw) > MAX_PREFERENCES_BYTES:
        raise ValueError("Preferences file is too large.")
    try:
        data = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("Preferences file is invalid.") from exc
    if not isinstance(data, dict):
        raise ValueError("Preferences file is invalid.")
    return data


@_serialized_preferences_write
def save_preference(path: Path, key: str, value) -> None:
    if key not in ("tab_overflow", "skin"):
        raise ValueError("Unknown preference key.")
    data = _load_preferences_for_update(path)
    data[key] = value
    encoded = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if len(encoded.encode("utf-8")) > MAX_PREFERENCES_BYTES:
        raise ValueError("Preferences file would be too large.")
    _atomic_write(path, encoded)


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
    if not isinstance(choice_id, str):
        return None
    choice_id = "".join(ch if ch.isprintable() else " " for ch in choice_id).strip()
    if not choice_id or len(choice_id) > MAX_FAVORITE_TEXT:
        return None
    cleaned = {"id": choice_id}
    for key in ("label", "detail", "group"):
        value = entry.get(key, "")
        if not isinstance(value, str):
            return None
        value = "".join(ch if ch.isprintable() else " " for ch in value)
        value = " ".join(value.split())
        if len(value) > MAX_FAVORITE_TEXT:
            value = value[:MAX_FAVORITE_TEXT - 3] + "..."
        cleaned[key] = value
    cleaned["label"] = cleaned["label"] or cleaned["id"]
    return cleaned


def _clean_favorite_domain(domain) -> str:
    if (not isinstance(domain, str) or not domain or len(domain) > 120
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*", domain)):
        raise ValueError("Invalid favorite domain.")
    return domain


def _clean_favorite_entries(entries) -> list[dict]:
    if not isinstance(entries, (list, tuple)):
        return []
    cleaned = []
    seen = set()
    for entry in entries[:MAX_FAVORITE_CHOICES]:
        item = _clean_favorite_entry(entry)
        if item is None or item["id"] in seen:
            continue
        seen.add(item["id"])
        cleaned.append(item)
    return cleaned


def _favorite_book(path: Path) -> dict:
    data = load_preferences(path)
    book = data.get("favorite_choices")
    return book if isinstance(book, dict) else {}


def load_favorite_choices(path: Path, adapter_id: str, domain=None) -> list[dict]:
    """Return bounded, sanitized favorite metadata for one adapter/domain.

    Without a domain the legacy adapter-level list is read for compatibility;
    domain-scoped callers always pass an explicit domain. An unmigrated legacy
    list is never silently assigned to a domain here: use
    migrate_legacy_favorite_choices() with known domain inventories first.
    """
    book = _favorite_book(path)
    raw = book.get(adapter_id)
    if domain is None:
        return _clean_favorite_entries(raw) if isinstance(raw, list) else []
    domain = _clean_favorite_domain(domain)
    if not isinstance(raw, dict):
        return []
    return _clean_favorite_entries(raw.get(domain))


def load_legacy_favorite_choices(path: Path, adapter_id: str) -> list[dict]:
    """Return cleaned legacy or archived favorite entries for one adapter."""
    book = _favorite_book(path)
    raw = book.get(adapter_id)
    if isinstance(raw, list):
        return _clean_favorite_entries(raw)
    if isinstance(raw, dict):
        return _clean_favorite_entries(raw.get("_legacy"))
    return []


def load_unmigrated_favorite_choices(path: Path, adapter_id: str) -> list[dict]:
    """Return legacy entries that still await a safe migration attempt.

    This includes the old adapter-level list and unresolved entries preserved
    under the private ``_legacy`` archive (for example after a deferred
    migration or when a domain was saved before migration finished).
    """
    book = _favorite_book(path)
    raw = book.get(adapter_id)
    if isinstance(raw, list):
        return _clean_favorite_entries(raw)
    if isinstance(raw, dict):
        return _clean_favorite_entries(raw.get("_legacy"))
    return []


@_serialized_preferences_write
def save_favorite_choices(path: Path, adapter_id: str, entries, domain=None) -> None:
    """Persist favorite choices in MenuMenu preferences only (never adapter config).

    Saving with an explicit domain preserves all other domains for the adapter
    and keeps any unresolved legacy archive intact. Saving without a domain is
    kept only for the legacy adapter-level format and refuses to overwrite a
    migrated domain map.
    """
    if not isinstance(adapter_id, str) or not adapter_id.strip() or len(adapter_id) > 120:
        raise ValueError("Invalid adapter id.")
    if isinstance(entries, str) and isinstance(domain, (list, tuple)):
        # Accept both (entries, domain) and (domain, entries) call styles.
        entries, domain = domain, entries
    if not isinstance(entries, (list, tuple)):
        raise ValueError("Favorite choices must be a list.")
    cleaned = _clean_favorite_entries(entries)
    data = _load_preferences_for_update(path)
    book = data.get("favorite_choices")
    if not isinstance(book, dict):
        book = {}
    if domain is None:
        existing = book.get(adapter_id)
        if isinstance(existing, dict):
            raise ValueError("Favorite domain is required for domain-scoped favorites.")
        if cleaned:
            book[adapter_id] = cleaned
        else:
            book.pop(adapter_id, None)
    else:
        domain = _clean_favorite_domain(domain)
        existing = book.get(adapter_id)
        if isinstance(existing, dict):
            domains = dict(existing)
        elif isinstance(existing, list):
            # Preserve an old adapter-level list as unresolved legacy data
            # rather than guessing a domain for it.
            legacy = _clean_favorite_entries(existing)
            domains = {"_legacy": legacy} if legacy else {}
        else:
            domains = {}
        if cleaned:
            domains[domain] = cleaned
        else:
            domains.pop(domain, None)
        if isinstance(domains.get("_legacy"), list) and not domains["_legacy"]:
            domains.pop("_legacy", None)
        if domains:
            book[adapter_id] = domains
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


@_serialized_preferences_write
def migrate_legacy_favorite_choices(path: Path, adapter_id: str, domain_choices) -> dict:
    """Safely migrate legacy adapter-level favorites to domain buckets.

    ``domain_choices`` maps each current favorite domain to the choice IDs
    currently offered by that domain. A collection (including an empty set or
    empty list/tuple) is a complete inventory; ``None`` or any other value is
    an unavailable inventory and is never treated as evidence that an ID is
    absent from that domain. While any inventory is unavailable, no rewrite is
    performed and all legacy entries are preserved unchanged so a later call
    can retry safely.

    Once every current domain inventory is available, a legacy entry is
    migrated only when the destination is unambiguous:
      - the adapter currently has exactly one favorite domain, or
      - the entry ID is offered by exactly one current domain.
    Every ambiguous entry (offered by several domains or none) is retained
    unchanged in the adapter's private ``_legacy`` archive instead of being
    guessed into a domain. Existing domain favorites are never removed.
    """
    if not isinstance(adapter_id, str) or not adapter_id.strip() or len(adapter_id) > 120:
        raise ValueError("Invalid adapter id.")
    domains_known: dict[str, set[str]] = {}
    unavailable: set[str] = set()
    for domain, ids in (domain_choices or {}).items():
        clean_domain = _clean_favorite_domain(domain)
        if ids is None or not isinstance(ids, (list, tuple, set, frozenset)):
            unavailable.add(clean_domain)
            domains_known[clean_domain] = set()
            continue
        clean_ids = {item for item in ids if isinstance(item, str) and item}
        domains_known[clean_domain] = clean_ids
    unavailable_domains = sorted(unavailable)
    data = _load_preferences_for_update(path)
    book = data.get("favorite_choices")
    if not isinstance(book, dict):
        return {"migrated": {}, "archived": [], "pending": [],
                "unavailable": unavailable_domains, "complete": not unavailable}
    raw = book.get(adapter_id)
    if isinstance(raw, list):
        legacy_entries = _clean_favorite_entries(raw)
        domains = {}
        extras = {}
    elif isinstance(raw, dict):
        legacy_entries = _clean_favorite_entries(raw.get("_legacy"))
        domains = {key: _clean_favorite_entries(value) for key, value in raw.items()
                   if key != "_legacy" and isinstance(value, list)}
        extras = {key: value for key, value in raw.items()
                  if key != "_legacy" and not isinstance(value, list)}
    else:
        return {"migrated": {}, "archived": [], "pending": [],
                "unavailable": unavailable_domains, "complete": not unavailable}
    if not legacy_entries:
        return {"migrated": {}, "archived": [], "pending": [],
                "unavailable": unavailable_domains, "complete": not unavailable}
    if unavailable:
        # A failed/unknown inventory could contain any legacy identifier.
        # Preserve the exact legacy data and leave preferences untouched.
        return {"migrated": {}, "archived": [],
                "pending": [entry["id"] for entry in legacy_entries],
                "unavailable": unavailable_domains, "complete": False}

    known_domains = sorted(domains_known)
    assigned: dict[str, list[dict]] = {}
    archived: list[dict] = []
    for entry in legacy_entries:
        if len(known_domains) == 1:
            matches = known_domains
        else:
            matches = [domain for domain in known_domains
                       if entry["id"] in domains_known[domain]]
        if len(matches) == 1:
            assigned.setdefault(matches[0], []).append(entry)
        else:
            archived.append(entry)

    for domain, entries in assigned.items():
        target = domains.setdefault(domain, [])
        existing_ids = {item["id"] for item in target}
        for entry in entries:
            if entry["id"] in existing_ids:
                continue
            if len(target) >= MAX_FAVORITE_CHOICES:
                archived.append(entry)
                continue
            target.append(entry)
            existing_ids.add(entry["id"])
    preserved_legacy = []
    seen_archived = set()
    for entry in archived:
        if entry["id"] in seen_archived:
            continue
        seen_archived.add(entry["id"])
        preserved_legacy.append(entry)
    if preserved_legacy:
        domains["_legacy"] = preserved_legacy
    if extras:
        new_raw = {**extras, **domains}
    else:
        new_raw = domains
    if new_raw == raw:
        return {"migrated": {}, "archived": [entry["id"] for entry in preserved_legacy],
                "pending": [], "unavailable": [], "complete": True}
    if new_raw:
        book[adapter_id] = new_raw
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
    migrated_ids = {domain: [entry["id"] for entry in entries]
                    for domain, entries in assigned.items() if entries}
    return {"migrated": migrated_ids,
            "archived": [entry["id"] for entry in preserved_legacy],
            "pending": [], "unavailable": [], "complete": True}


def _clean_saved_form_entry(entry) -> dict | None:
    if not isinstance(entry, dict):
        return None
    entry_id = entry.get("id")
    label = entry.get("label")
    values = entry.get("values")
    if (not isinstance(entry_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", entry_id)
            or not isinstance(label, str) or not isinstance(values, dict)):
        return None
    clean_label = " ".join("".join(ch if ch.isprintable() else " " for ch in label).split())
    if not clean_label:
        return None
    clean_values = {}
    for key, value in values.items():
        if len(clean_values) >= MAX_SAVED_FORM_FIELDS:
            break
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", key)
                or not isinstance(value, str) or _SECRET_FIELD_RE.search(key)):
            return None
        text = "".join(ch if ch.isprintable() else " " for ch in value)
        if len(text) > MAX_SAVED_FORM_VALUE:
            text = text[:MAX_SAVED_FORM_VALUE]
        clean_values[key] = text
    return {"id": entry_id, "label": clean_label[:MAX_FAVORITE_TEXT],
            "values": clean_values}


def load_saved_forms(path: Path, adapter_id: str, action_id: str) -> list[dict]:
    """Return bounded sanitized saved form definitions from MenuMenu preferences."""
    data = load_preferences(path)
    book = data.get("saved_forms")
    if not isinstance(book, dict):
        return []
    adapter_book = book.get(adapter_id)
    if not isinstance(adapter_book, dict):
        return []
    raw = adapter_book.get(action_id)
    if not isinstance(raw, list):
        return []
    result = []
    seen = set()
    for entry in raw[:MAX_SAVED_FORMS]:
        cleaned = _clean_saved_form_entry(entry)
        if cleaned is None or cleaned["id"] in seen:
            continue
        seen.add(cleaned["id"])
        result.append(cleaned)
    return result


@_serialized_preferences_write
def save_saved_forms(path: Path, adapter_id: str, action_id: str, entries) -> None:
    """Persist sanitized saved form definitions in MenuMenu preferences only."""
    if (not isinstance(adapter_id, str) or not adapter_id.strip() or len(adapter_id) > 120
            or not isinstance(action_id, str) or not action_id.strip()
            or len(action_id) > 160):
        raise ValueError("Invalid saved form scope.")
    if not isinstance(entries, (list, tuple)):
        raise ValueError("Saved form definitions must be a list.")
    cleaned = []
    seen = set()
    for entry in entries:
        item = _clean_saved_form_entry(entry)
        if item is None or item["id"] in seen:
            continue
        seen.add(item["id"])
        cleaned.append(item)
        if len(cleaned) > MAX_SAVED_FORMS:
            raise ValueError(
                f"Saved definitions are limited to {MAX_SAVED_FORMS}; remove one before "
                "adding another. Existing saved definitions were preserved.")
    data = _load_preferences_for_update(path)
    book = data.get("saved_forms")
    if not isinstance(book, dict):
        book = {}
    adapter_book = book.get(adapter_id)
    if not isinstance(adapter_book, dict):
        adapter_book = {}
    if cleaned:
        adapter_book[action_id] = cleaned
    else:
        adapter_book.pop(action_id, None)
    if adapter_book:
        book[adapter_id] = adapter_book
    else:
        book.pop(adapter_id, None)
    if book:
        data["saved_forms"] = book
    else:
        data.pop("saved_forms", None)
    encoded = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if len(encoded.encode("utf-8")) > MAX_PREFERENCES_BYTES:
        raise ValueError("Preferences file would be too large.")
    _atomic_write(path, encoded)
