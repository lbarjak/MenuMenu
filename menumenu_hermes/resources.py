"""Guarded read-only discovery and fixed-argv helpers for Hermes resources.

Skills are scanned from the profile's local ``skills`` directory without loading
or executing skill code. Tools and MCP servers come from fixed, non-interactive
Hermes CLI list commands; MCP server ``get`` calls never carry ``--probe`` and
only their configured tool filter is read. No server is started, no tool is
executed and no secret, URL, argument or environment value is retained.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import stat

MAX_SKILL_FILES = 2000
MAX_SKILL_BYTES = 262144
MAX_SKILL_DIRS = 2000
MAX_SKILL_DEPTH = 8
MAX_SKILL_TEXT = 160
MAX_CONFIG_BYTES = 2 * 1024 * 1024
MAX_TOOLSETS = 300
MAX_MCP_SERVERS = 100
MAX_RESOURCE_TEXT = 120
MAX_MCP_TOOL_NAMES = 12
MAX_SKILL_CHOICES = 500
MAX_TOOL_CHOICES = 300
MAX_MCP_CHOICES = 100
ESSENTIAL_SKILLS = frozenset({"hermes-agent"})

SKILLS_STATE_IDS = (
    "hermes_skills_overview",
    "hermes_skills_list",
    "hermes_skills_scope",
    "hermes_skills_selected",
    "hermes_skills_selected_status",
    "hermes_skills_selected_category",
    "hermes_skills_selected_source",
    "hermes_skills_selected_description",
)
TOOLS_STATE_IDS = (
    "hermes_tools_overview",
    "hermes_tools_list",
    "hermes_tools_scope",
    "hermes_tools_selected",
    "hermes_tools_selected_status",
    "hermes_tools_selected_kind",
    "hermes_tools_selected_description",
    "hermes_tools_selected_dependencies",
)
MCP_STATE_IDS = (
    "hermes_mcp_overview",
    "hermes_mcp_list",
    "hermes_mcp_scope",
    "hermes_mcp_selected",
    "hermes_mcp_selected_transport",
    "hermes_mcp_selected_status",
    "hermes_mcp_selected_connection",
    "hermes_mcp_selected_runtime",
    "hermes_mcp_selected_tools",
)

_SKILL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@:-]{0,159}$")
_SKILL_SOURCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
_TOOL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_MCP_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _clean(value, limit: int = MAX_RESOURCE_TEXT) -> str | None:
    if not isinstance(value, str):
        return None
    text = _ANSI.sub("", value)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = " ".join(text.split())
    return text[:limit] if text else None


def _limited_join(entries: list[str], limit: int) -> str:
    for keep in range(len(entries), 0, -1):
        extra = len(entries) - keep
        text = "; ".join(entries[:keep])
        if extra:
            text += f"; +{extra} more"
        if len(text) <= limit:
            return _clean(text, limit) or ""
    return _clean(entries[0], limit) or "" if entries else ""


def _guard_dir(path: Path, *, private: bool = False) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid != os.getuid():
        return False
    if info.st_mode & 0o002:
        return False
    if private and info.st_mode & 0o077:
        return False
    return True


def _read_text(path: Path, limit: int, *, guard_parent: bool = False) -> tuple[bool, str]:
    try:
        if guard_parent and not _guard_dir(path.parent, private=True):
            return False, ""
        info = path.lstat()
    except OSError:
        return False, ""
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o002 or info.st_size > limit):
        return False, ""
    try:
        raw = path.read_bytes()
    except OSError:
        return False, ""
    if len(raw) > limit:
        return False, ""
    try:
        return True, raw.decode("utf-8-sig")
    except UnicodeError:
        return False, ""


def _yaml_scalar(raw: str):
    text = raw.strip()
    if not text:
        return None
    quote = None
    cut = len(text)
    for index, char in enumerate(text):
        if quote:
            if char == quote and (quote == "'" or index == 0 or text[index - 1] != "\\"):
                quote = None
        elif char in ("'", '"'):
            quote = char
        elif char == "#" and (index == 0 or text[index - 1].isspace()):
            cut = index
            break
    text = text[:cut].strip()
    if not text:
        return None
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        if text[0] == '"':
            try:
                value = json.loads(text)
                return value if isinstance(value, str) else text[1:-1]
            except ValueError:
                return text[1:-1]
        return text[1:-1].replace("''", "'")
    if text.lower() in {"null", "~"}:
        return None
    return text


def _parse_simple_yaml(text: str) -> dict:
    """Small indentation parser for skill frontmatter/config scalar/list keys."""
    root: dict = {}
    stack: list[tuple[int, dict]] = [(0, root)]
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if ":" not in stripped:
            continue
        key, rest = stripped.split(":", 1)
        key = key.strip()
        if not key:
            continue
        rest = rest.strip()
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if rest in (">", ">-", ">+", "|", "|-", "|+"):
            block: list[str] = []
            while index < len(lines):
                nxt = lines[index]
                if nxt.strip() and len(nxt) - len(nxt.lstrip(" ")) <= indent:
                    break
                block.append(nxt.strip())
                index += 1
            joiner = " " if rest.startswith(">") else "\n"
            parent[key] = joiner.join(part for part in block if part).strip()
        elif not rest or rest.startswith("#"):
            child: dict = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _yaml_scalar(rest)
    return root


def _parse_skill_document(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        return {}, text
    return _parse_simple_yaml("\n".join(lines[1:end])), "\n".join(lines[end + 1:])


def _yaml_indent(line: str) -> int | None:
    """Leading-space indentation; None when a tab appears in indentation."""
    count = 0
    for char in line:
        if char == " ":
            count += 1
        elif char == "\t":
            return None
        else:
            break
    return count


def _yaml_direct_key(stripped: str) -> tuple[str | None, str | None]:
    """Return (normalized key, rest) for a simple mapping line, or (None, None)."""
    if ":" not in stripped:
        return None, None
    raw_key, rest = stripped.split(":", 1)
    raw_key = raw_key.strip()
    if not raw_key:
        return None, None
    if raw_key[0] in ("'", '"'):
        if len(raw_key) < 2 or raw_key[-1] != raw_key[0]:
            return None, None
        key = _yaml_scalar(raw_key)
        if not isinstance(key, str) or not key:
            return None, None
        return key, rest
    if any(ch in raw_key for ch in "[]{}"):
        return None, None
    return raw_key, rest


def _parse_flow_name_list(raw: str) -> tuple[bool, set[str]]:
    """Parse a simple YAML flow list of skill names, including plain scalars."""
    cleaned = _yaml_scalar(raw)
    if not isinstance(cleaned, str) or not cleaned.startswith("[") or not cleaned.endswith("]"):
        return False, set()
    try:
        parsed = ast.literal_eval(cleaned)
    except (ValueError, SyntaxError):
        parsed = None
    if isinstance(parsed, list):
        if not all(isinstance(value, str) for value in parsed):
            return False, set()
        return True, {value.strip() for value in parsed if value.strip()}
    inner = cleaned[1:-1].strip()
    if not inner:
        return True, set()
    items: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    for char in inner:
        if quote:
            current.append(char)
            if escaped:
                escaped = False
            elif char == "\\" and quote == '"':
                escaped = True
            elif char == quote:
                quote = None
        elif char in ("'", '"'):
            quote = char
            current.append(char)
        elif char == ",":
            items.append("".join(current).strip())
            current = []
        elif char in "[]{}":
            return False, set()
        else:
            current.append(char)
    if quote:
        return False, set()
    items.append("".join(current).strip())
    values: set[str] = set()
    for item in items:
        if not item:
            return False, set()
        scalar = _yaml_scalar(item)
        if not isinstance(scalar, str) or not scalar.strip():
            return False, set()
        values.add(scalar.strip())
    return True, values


def _parse_disabled_block(lines: list[str], index: int, child_indent: int) -> tuple[bool, set[str], int]:
    """Parse the value of a direct skills.disabled key starting at ``index``."""
    values: set[str] = set()
    seq_indent: int | None = None
    while index < len(lines):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        indent = _yaml_indent(line)
        if indent is None:
            return False, set(), index
        if indent == 0:
            break
        if indent < child_indent:
            return False, set(), index
        stripped = line.strip()
        is_item = stripped == "-" or stripped.startswith("- ") or stripped.startswith("-\t")
        if not is_item:
            if indent == child_indent:
                break
            # Nested content inside a disabled list is not a supported skill name list.
            return False, set(), index
        if stripped == "-" or stripped == "-" or not stripped.startswith("- "):
            return False, set(), index
        if seq_indent is None:
            seq_indent = indent
        elif indent != seq_indent:
            return False, set(), index
        item = _yaml_scalar(stripped[2:])
        if not isinstance(item, str) or not item.strip():
            return False, set(), index
        values.add(item.strip())
        index += 1
    return True, values, index


def _read_disabled_skills_text(text: str) -> tuple[bool, set[str]]:
    """Parse top-level ``skills.disabled`` conservatively from config YAML text.

    Both YAML block-sequence indentation forms are accepted: items at the same
    indentation as ``disabled:`` and items indented below it. Nested ``disabled``
    keys, duplicate direct keys, tabs in indentation, flow mappings and other
    ambiguous or malformed structure return unavailable rather than a guessed
    set so a later toggle can never discard unrelated entries.
    """
    lines = text.splitlines()
    # Detect duplicate top-level skills keys first; either one could be authoritative.
    skills_lines: list[int] = []
    for number, line in enumerate(lines):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = _yaml_indent(line)
        if indent is None:
            return False, set()
        if indent != 0:
            continue
        key, rest = _yaml_direct_key(line.strip())
        if key == "skills":
            skills_lines.append(number)
    if len(skills_lines) > 1:
        return False, set()
    if not skills_lines:
        return True, set()

    start = skills_lines[0]
    head = lines[start].strip()
    if ":" not in head:
        return False, set()
    rest = head.split(":", 1)[1].strip()
    if rest and not rest.startswith("#"):
        if rest.lower() in {"null", "~", "[]"}:
            return True, set()
        # Flow mappings or scalars are refused; never guess disabled entries.
        return False, set()

    index = start + 1
    child_indent: int | None = None
    disabled_values: set[str] | None = None
    disabled_seen = False
    while index < len(lines):
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        indent = _yaml_indent(line)
        if indent is None:
            return False, set()
        if indent == 0:
            break
        if child_indent is None:
            child_indent = indent
        if indent != child_indent:
            return False, set()
        stripped = line.strip()
        key, rest = _yaml_direct_key(stripped)
        if key is None:
            return False, set()
        index += 1
        rest = (rest or "").strip()
        if key != "disabled":
            # Skip nested content belonging to this sibling key; any nested
            # ``disabled`` key is therefore never mistaken for skills.disabled.
            while index < len(lines):
                nxt = lines[index]
                if not nxt.strip() or nxt.lstrip().startswith("#"):
                    index += 1
                    continue
                nxt_indent = _yaml_indent(nxt)
                if nxt_indent is None:
                    return False, set()
                if nxt_indent <= child_indent:
                    break
                index += 1
            continue
        if disabled_seen:
            return False, set()
        disabled_seen = True
        if rest and not rest.startswith("#"):
            if rest.lower() in {"null", "~", "[]"}:
                disabled_values = set()
            elif rest.startswith("["):
                ok, disabled_values = _parse_flow_name_list(rest)
                if not ok:
                    return False, set()
            else:
                if rest.lstrip().startswith(("{", "|", ">")):
                    return False, set()
                scalar = _yaml_scalar(rest)
                if not isinstance(scalar, str) or not scalar.strip():
                    return False, set()
                disabled_values = {scalar.strip()}
            # Inline values cannot continue onto indented child lines.
            while index < len(lines):
                nxt = lines[index]
                if not nxt.strip() or nxt.lstrip().startswith("#"):
                    index += 1
                    continue
                nxt_indent = _yaml_indent(nxt)
                if nxt_indent is None:
                    return False, set()
                if nxt_indent > child_indent:
                    return False, set()
                break
        else:
            ok, disabled_values, index = _parse_disabled_block(lines, index, child_indent)
            if not ok:
                return False, set()
    return True, disabled_values if disabled_values is not None else set()

def read_disabled_skills(home: Path) -> tuple[str, set[str]]:
    """Return (state, disabled names): ok, missing or unavailable."""
    path = home / "config.yaml"
    try:
        path.lstat()
    except FileNotFoundError:
        return "missing", set()
    except OSError:
        return "unavailable", set()
    ok, text = _read_text(path, MAX_CONFIG_BYTES, guard_parent=True)
    if not ok:
        return "unavailable", set()
    ok, names = _read_disabled_skills_text(text)
    return ("ok", names) if ok else ("unavailable", set())


def _read_manifest_names(home: Path) -> set[str]:
    path = home / "skills" / ".bundled_manifest"
    ok, text = _read_text(path, MAX_CONFIG_BYTES)
    if not ok:
        return set()
    names = set()
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        name = line.split(":", 1)[0].strip()
        if name and _SKILL_NAME.fullmatch(name):
            names.add(name)
    return names


def _read_hub_sources(home: Path) -> dict[str, str]:
    hub_dir = home / "skills" / ".hub"
    if not _guard_dir(hub_dir):
        return {}
    path = hub_dir / "lock.json"
    ok, text = _read_text(path, MAX_CONFIG_BYTES)
    if not ok:
        return {}
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    installed = data.get("installed") if isinstance(data, dict) else None
    if not isinstance(installed, dict) or len(installed) > MAX_SKILL_FILES:
        return {}
    result = {}
    for name, entry in installed.items():
        if not isinstance(name, str) or not _SKILL_NAME.fullmatch(name) or not isinstance(entry, dict):
            continue
        raw = entry.get("source")
        safe = raw.strip() if isinstance(raw, str) and _SKILL_SOURCE.fullmatch(raw.strip()) else "hub"
        result[name] = f"hub:{safe}"
    return result


def _skill_directory_rows(home: Path) -> tuple[str, list[dict[str, str]], bool]:
    """Return (state, raw skill rows, truncated) from <home>/skills/SKILL.md files."""
    root = home / "skills"
    try:
        root.lstat()
    except FileNotFoundError:
        return "missing", [], False
    except OSError:
        return "unavailable", [], False
    if not _guard_dir(root):
        return "unavailable", [], False
    rows: list[dict[str, str]] = []
    truncated = False
    dirs_visited = 0
    stack: list[tuple[Path, int, int]] = [(root, 0, 0)]
    while stack:
        directory, depth, relative_depth = stack.pop()
        if depth > MAX_SKILL_DEPTH or dirs_visited >= MAX_SKILL_DIRS:
            truncated = True
            continue
        dirs_visited += 1
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError:
            truncated = True
            continue
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name in {"__pycache__", "node_modules"}:
                continue
            path = Path(entry.path)
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                truncated = True
                continue
            if stat.S_ISLNK(info.st_mode):
                continue
            if stat.S_ISDIR(info.st_mode):
                if not _guard_dir(path) or len(rows) >= MAX_SKILL_FILES:
                    truncated = True
                    continue
                stack.append((path, depth + 1, relative_depth + 1))
                continue
            if name != "SKILL.md" or not stat.S_ISREG(info.st_mode):
                continue
            if info.st_uid != os.getuid() or info.st_mode & 0o002:
                truncated = True
                continue
            if info.st_size > MAX_SKILL_BYTES or len(rows) >= MAX_SKILL_FILES:
                truncated = True
                continue
            try:
                raw = path.read_bytes()
            except OSError:
                truncated = True
                continue
            if len(raw) > MAX_SKILL_BYTES:
                truncated = True
                continue
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeError:
                truncated = True
                continue
            frontmatter, body = _parse_skill_document(text)
            skill_dir = path.parent
            try:
                relative = skill_dir.relative_to(root).as_posix()
            except ValueError:
                truncated = True
                continue
            if relative == ".":
                relative = ""
            declared = frontmatter.get("name")
            if not isinstance(declared, str) or not declared.strip():
                declared = skill_dir.name
            declared = declared.strip()
            if not _SKILL_NAME.fullmatch(declared):
                truncated = True
                continue
            description = frontmatter.get("description")
            if not isinstance(description, str) or not description.strip():
                description = next((line.strip() for line in body.splitlines()
                                    if line.strip() and not line.strip().startswith("#")), "")
            description = _clean(description, MAX_SKILL_TEXT) or ""
            category = ""
            metadata = frontmatter.get("metadata")
            if isinstance(metadata, dict):
                hermes = metadata.get("hermes")
                if isinstance(hermes, dict):
                    raw_category = hermes.get("category")
                    if isinstance(raw_category, str):
                        category = _clean(raw_category, 40) or ""
            if not category and "/" in relative:
                first = relative.split("/", 1)[0]
                category = _clean(first, 40) or ""
            if not category:
                category = "Uncategorized"
            rows.append({
                "name": declared,
                "description": description,
                "category": category,
                "relative": relative,
                "parent_depth": relative_depth,
            })
    return "ok", rows, truncated


def profile_scope_text(profile: str, current_profile: str | None = None) -> str:
    """Explicit target profile, plus Hermes' sticky current profile when it differs."""
    label = f"Profile {profile}"
    current = current_profile.strip() if isinstance(current_profile, str) else ""
    if current and current != profile:
        label += f" · Hermes current profile {current}"
    return label


def scan_skills(home: Path, profile: str, current_profile: str | None = None) -> dict:
    """Safe installed-skill inventory for one profile home."""
    profile = profile if isinstance(profile, str) and profile else "default"
    profile_label = profile_scope_text(profile, current_profile)
    scope = f"{profile_label} · skills.disabled (all platforms) · future sessions"
    result = {
        "available": False,
        "rows": (),
        "disabled_state": "unavailable",
        "disabled_names": set(),
        "values": {key: "Unavailable" for key in SKILLS_STATE_IDS},
        "scope": scope,
    }
    if not _guard_dir(home, private=True):
        return result
    state, raw_rows, truncated = _skill_directory_rows(home)
    if state == "unavailable":
        return result
    disabled_state, disabled_names = read_disabled_skills(home)
    if disabled_state == "unavailable":
        disabled_names = set()
    manifest = _read_manifest_names(home)
    hub = _read_hub_sources(home)
    counts: dict[str, int] = {}
    for row in raw_rows:
        counts[row["name"]] = counts.get(row["name"], 0) + 1
    rows: list[dict[str, object]] = []
    for raw in raw_rows:
        declared = raw["name"]
        load_name = declared if counts[declared] == 1 else (raw["relative"] or declared)
        if not _SKILL_NAME.fullmatch(load_name):
            continue
        essential = declared in ESSENTIAL_SKILLS or load_name in ESSENTIAL_SKILLS
        if essential:
            status = "Enabled"
        elif disabled_state != "ok":
            status = "Unknown"
        else:
            disabled = declared in disabled_names or load_name in disabled_names
            status = "Disabled" if disabled else "Enabled"
        source = hub.get(declared) or ("builtin" if declared in manifest else "local")
        rows.append({
            "id": load_name,
            "name": declared,
            "description": raw["description"],
            "category": raw["category"],
            "source": source,
            "status": status,
            "essential": essential,
        })
    rows.sort(key=lambda row: (row["category"].lower(), row["name"].lower(), row["id"]))
    total = len(rows)
    values = {key: "Unavailable" for key in SKILLS_STATE_IDS}
    values["hermes_skills_scope"] = scope
    if state == "missing" or total == 0:
        values["hermes_skills_overview"] = _clean(f"No installed skills · {profile_label}", MAX_RESOURCE_TEXT) or "Unavailable"
        values["hermes_skills_list"] = "No installed skills"
    else:
        enabled = sum(1 for row in rows if row["status"] == "Enabled")
        disabled = sum(1 for row in rows if row["status"] == "Disabled")
        unknown = sum(1 for row in rows if row["status"] == "Unknown")
        parts = [f"{total} installed", f"{enabled} enabled"]
        if disabled:
            parts.append(f"{disabled} disabled")
        if unknown:
            parts.append(f"{unknown} unknown (status unavailable)")
        parts.append(profile_label)
        values["hermes_skills_overview"] = _clean(" · ".join(parts), MAX_RESOURCE_TEXT) or "Unavailable"
        shown = [_clean(f"{row['name']} · {row['category']} · {row['status']}", 70)
                 or row["name"] for row in rows[:3]]
        hidden = max(0, total - len(shown))
        if hidden:
            shown.append(f"+{hidden} more")
        values["hermes_skills_list"] = _limited_join(shown, MAX_RESOURCE_TEXT) or "Unavailable"
    result.update({
        "available": True,
        "rows": tuple(rows),
        "disabled_state": disabled_state,
        "disabled_names": disabled_names,
        "truncated": bool(truncated),
        "values": values,
    })
    return result


def skill_selection_values(rows, selected_id: str | None) -> dict[str, str]:
    values = {
        "hermes_skills_selected": "None selected",
        "hermes_skills_selected_status": "None selected",
        "hermes_skills_selected_category": "None selected",
        "hermes_skills_selected_source": "None selected",
        "hermes_skills_selected_description": "None selected",
    }
    if not selected_id:
        return values
    row = next((item for item in rows if item["id"] == selected_id), None)
    if row is None:
        values = {key: "Unavailable" for key in values}
        values["hermes_skills_selected"] = "Selected skill is no longer available"
        return values
    essential_note = " (essential; cannot be disabled)" if row["essential"] else ""
    values["hermes_skills_selected"] = _clean(
        f"{row['name']} · {row['category']} · {row['status']}{essential_note}",
        MAX_RESOURCE_TEXT) or row["name"]
    values["hermes_skills_selected_status"] = row["status"]
    values["hermes_skills_selected_category"] = row["category"] or "Uncategorized"
    values["hermes_skills_selected_source"] = row["source"]
    values["hermes_skills_selected_description"] = row["description"] or "No description"
    return values


def skill_choice(row: dict) -> tuple[str, str, str]:
    description = row["description"] or "No description"
    detail = _clean(f"{description} · source {row['source']} · {row['status']}", 160) or description
    group = f"{row['category'] or 'Uncategorized'} · {row['status']}"
    return row["id"], detail, group


def parse_tools_output(text: str, profile: str, current_profile: str | None = None) -> dict:
    profile = profile if isinstance(profile, str) and profile else "default"
    profile_label = profile_scope_text(profile, current_profile)
    scope = f"{profile_label} · CLI platform · platform_toolsets (config.yaml) · future sessions"
    result = {
        "available": False,
        "rows": (),
        "values": {key: "Unavailable" for key in TOOLS_STATE_IDS},
        "scope": scope,
    }
    if not isinstance(text, str):
        return result
    rows: list[dict] = []
    seen: set[str] = set()
    section = "Built-in"
    header_seen = False
    truncated = False
    for line in text.splitlines():
        stripped = _ANSI.sub("", line).strip()
        if not stripped:
            continue
        if stripped.startswith("Built-in toolsets"):
            section = "Built-in"
            header_seen = True
            continue
        if stripped.startswith("Plugin toolsets"):
            section = "Plugin"
            header_seen = True
            continue
        if stripped.startswith("MCP servers"):
            section = "MCP"
            continue
        if section == "MCP":
            continue
        match = re.match(r"^([✓✗])\s*(enabled|disabled)\s+([A-Za-z0-9][A-Za-z0-9._-]{0,79})\s*(.*)$",
                         stripped, re.IGNORECASE)
        if not match:
            continue
        status = "Enabled" if match.group(1) == "✓" else "Disabled"
        name = match.group(3)
        if name in seen:
            continue
        seen.add(name)
        if len(rows) >= MAX_TOOLSETS:
            truncated = True
            continue
        description = _clean(match.group(4), 80) or "No description"
        rows.append({
            "name": name,
            "status": status,
            "kind": section if section in ("Built-in", "Plugin") else "Built-in",
            "description": description,
        })
    if not header_seen and not rows:
        return result
    total = len(rows)
    values = {key: "Unavailable" for key in TOOLS_STATE_IDS}
    values["hermes_tools_scope"] = scope
    values["hermes_tools_selected_dependencies"] = (
        "Not evaluated (managed by Hermes; may require credentials or optional components)")
    if total == 0:
        values["hermes_tools_overview"] = _clean(f"No toolsets reported · {profile_label}", MAX_RESOURCE_TEXT) or "Unavailable"
        values["hermes_tools_list"] = "No toolsets reported"
    else:
        enabled = sum(1 for row in rows if row["status"] == "Enabled")
        disabled = total - enabled
        builtin = sum(1 for row in rows if row["kind"] == "Built-in")
        plugin = total - builtin
        kind_text = f"{builtin} built-in" + (f", {plugin} plugin" if plugin else "")
        values["hermes_tools_overview"] = _clean(
            f"{total} toolsets ({kind_text}) · {enabled} enabled · {disabled} disabled · {profile_label}",
            MAX_RESOURCE_TEXT) or "Unavailable"
        shown = [_clean(f"{row['name']} · {row['status']}", 60) or row["name"] for row in rows[:3]]
        hidden = max(0, total - len(shown))
        if hidden:
            shown.append(f"+{hidden} more")
        values["hermes_tools_list"] = _limited_join(shown, MAX_RESOURCE_TEXT) or "Unavailable"
    result.update({"available": True, "rows": tuple(rows), "truncated": bool(truncated),
                   "values": values})
    return result


def tool_selection_values(rows, selected_id: str | None, scope: str) -> dict[str, str]:
    values = {
        "hermes_tools_scope": scope,
        "hermes_tools_selected": "None selected",
        "hermes_tools_selected_status": "None selected",
        "hermes_tools_selected_kind": "None selected",
        "hermes_tools_selected_description": "None selected",
        "hermes_tools_selected_dependencies": "None selected",
    }
    if not selected_id:
        return values
    row = next((item for item in rows if item["name"] == selected_id), None)
    if row is None:
        return {key: "Unavailable" for key in values}
    values["hermes_tools_selected"] = _clean(
        f"{row['name']} · {row['status']}", MAX_RESOURCE_TEXT) or row["name"]
    values["hermes_tools_selected_status"] = row["status"]
    values["hermes_tools_selected_kind"] = row["kind"]
    values["hermes_tools_selected_description"] = row["description"]
    values["hermes_tools_selected_dependencies"] = (
        "Not evaluated (managed by Hermes; may require credentials or optional components)")
    return values


def tool_choice(row: dict) -> tuple[str, str, str]:
    detail = _clean(f"{row['description']} · {row['kind']} · {row['status']}", 160) or row["status"]
    return row["name"], detail, f"{row['kind']} · {row['status']}"


def parse_mcp_list(text: str, profile: str, current_profile: str | None = None) -> dict:
    profile = profile if isinstance(profile, str) and profile else "default"
    profile_label = profile_scope_text(profile, current_profile)
    scope = f"{profile_label} · config.yaml mcp_servers · future sessions; no server is started"
    result = {
        "available": False,
        "rows": (),
        "values": {key: "Unavailable" for key in MCP_STATE_IDS},
        "scope": scope,
    }
    if not isinstance(text, str):
        return result
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return result
    if not isinstance(data, list):
        return result
    rows = []
    seen: set[str] = set()
    truncated = len(data) > MAX_MCP_SERVERS
    for item in data[:MAX_MCP_SERVERS]:
        if not isinstance(item, dict):
            truncated = True
            continue
        name = item.get("name")
        enabled = item.get("enabled")
        if (not isinstance(name, str) or not _MCP_NAME.fullmatch(name)
                or type(enabled) is not bool or name in seen):
            truncated = True
            continue
        seen.add(name)
        raw_transport = item.get("transport")
        transport = "HTTP" if raw_transport == "http" else "stdio" if raw_transport == "stdio" else "Unknown"
        rows.append({
            "name": name,
            "transport": transport,
            "enabled": enabled,
            "status": "Enabled" if enabled else "Disabled",
            "tools": "Unavailable",
        })
    rows.sort(key=lambda row: row["name"].lower())
    total = len(rows)
    values = {key: "Unavailable" for key in MCP_STATE_IDS}
    values["hermes_mcp_scope"] = scope
    if total == 0:
        values["hermes_mcp_overview"] = _clean(f"No MCP servers configured · {profile_label}", MAX_RESOURCE_TEXT) or "Unavailable"
        values["hermes_mcp_list"] = "No MCP servers configured"
    else:
        enabled = sum(1 for row in rows if row["enabled"])
        disabled = total - enabled
        values["hermes_mcp_overview"] = _clean(
            f"{total} configured · {enabled} enabled · {disabled} disabled · runtime not probed · {profile_label}",
            MAX_RESOURCE_TEXT) or "Unavailable"
        shown = [_clean(f"{row['name']} · {row['transport']} · {row['status']}", 70)
                 or row["name"] for row in rows[:3]]
        hidden = max(0, total - len(shown))
        if hidden:
            shown.append(f"+{hidden} more")
        values["hermes_mcp_list"] = _limited_join(shown, MAX_RESOURCE_TEXT) or "Unavailable"
    result.update({"available": True, "rows": tuple(rows), "truncated": bool(truncated),
                   "values": values})
    return result


def parse_mcp_tools(text: str) -> str:
    """Extract only the configured tools filter from `mcp get --json` output."""
    if not isinstance(text, str):
        return "Unavailable"
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        return "Unavailable"
    if not isinstance(payload, dict):
        return "Unavailable"
    tools = payload.get("tools")
    if tools is None:
        return "All tools (no filter; live list not probed)"
    if not isinstance(tools, dict):
        return "Unavailable"
    include = tools.get("include")
    exclude = tools.get("exclude")
    for key, values in (("Included", include), ("Excluded", exclude)):
        if isinstance(values, list):
            names = []
            for value in values:
                if not isinstance(value, str) or not _TOOL_NAME.fullmatch(value):
                    return "Unavailable"
                if value not in names:
                    names.append(value)
                if len(names) >= MAX_MCP_TOOL_NAMES:
                    break
            text_value = ", ".join(names) if names else "(none)"
            return _clean(f"{key}: {text_value}", 100) or "Unavailable"
    return "All tools (no filter; live list not probed)"


def mcp_runtime(row: dict) -> tuple[str, str]:
    if not row["enabled"]:
        return "Disabled (not running)", "Not running (disabled)"
    return "Not probed", "Unknown (not probed)"


def mcp_selection_values(rows, selected_id: str | None, scope: str) -> dict[str, str]:
    values = {
        "hermes_mcp_scope": scope,
        "hermes_mcp_selected": "None selected",
        "hermes_mcp_selected_transport": "None selected",
        "hermes_mcp_selected_status": "None selected",
        "hermes_mcp_selected_connection": "None selected",
        "hermes_mcp_selected_runtime": "None selected",
        "hermes_mcp_selected_tools": "None selected",
    }
    if not selected_id:
        return values
    row = next((item for item in rows if item["name"] == selected_id), None)
    if row is None:
        return {key: "Unavailable" for key in values}
    connection, runtime = mcp_runtime(row)
    values["hermes_mcp_selected"] = _clean(
        f"{row['name']} · {row['transport']} · {row['status']}", MAX_RESOURCE_TEXT) or row["name"]
    values["hermes_mcp_selected_transport"] = row["transport"]
    values["hermes_mcp_selected_status"] = row["status"]
    values["hermes_mcp_selected_connection"] = connection
    values["hermes_mcp_selected_runtime"] = runtime
    values["hermes_mcp_selected_tools"] = row["tools"]
    return values


def mcp_choice(row: dict) -> tuple[str, str, str]:
    connection, runtime = mcp_runtime(row)
    detail = _clean(
        f"{row['transport']} · {row['status']} · runtime {runtime} · tools {row['tools']}", 160
    ) or row["status"]
    return row["name"], detail, f"{row['transport']} · {row['status']}"
