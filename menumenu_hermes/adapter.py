"""Hermes Agent adapter: activity/usage monitoring and explicit model selection.

The adapter never starts the gateway and never uses WebSocket RPC. Gateway state
comes only from the read-only ``identify``, ``status`` and ``active-work``
control-socket verbs; ``active-work`` is polled in a bounded daemon worker so
snapshots stay non-blocking. Aggregate usage and context metrics come from the
local Hermes session store opened read-only with schema guards and no content or
credential reads, also in a bounded daemon worker. Model configuration reads use
fixed allowlisted CLI probes; confirmed model-selection choices update only the
persistent default in Hermes configuration on a background worker and verify the
result. Running sessions are never switched, approved or interrupted.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import socket
import sqlite3
import stat
import subprocess
import threading
import time
from datetime import datetime
from urllib.parse import quote

from menumenu.adapter import Action, Catalog, Choice, Result, Snapshot, StateField
from menumenu_hermes.taxonomy import HERMES_TAXONOMY

ADAPTER_ID = "hermes"
CONTROL_PROTOCOL = 1
MAX_SOCKET_RESPONSE = 65536
MAX_POINTER_BYTES = 1024
SOCKET_TIMEOUT = 0.3
COMMAND_TIMEOUT = 2.0
MODEL_COMMAND_TIMEOUT = 6.0
MAX_COMMAND_OUTPUT = 65536
SNAPSHOT_TTL = 1.0
ACTIVITY_CACHE_SECONDS = 1.0
ACTIVITY_SOCKET_TIMEOUT = 1.0
USAGE_CACHE_SECONDS = 2.0
VERSION_CACHE_SECONDS = 300.0
MODEL_CACHE_SECONDS = 300.0
MAX_MESSAGE = 160
MAX_MODEL_TEXT = 80
MAX_FALLBACK_TEXT = 80
MAX_ACTIVITY_UNITS = 512

CONTROL_ACTION = "hermes.refreshStatus"
VERSION_ACTION = "hermes.checkVersion"
MODELS_ACTION = "hermes.refreshModels"
CHOOSE_ACTION = "hermes.chooseDefaultModel"
FAVORITE_ACTION = "hermes.chooseFavoriteModel"
ACTIVITY_ACTION = "hermes.refreshActivity"
USAGE_ACTION = "hermes.refreshUsage"
CHOICE_ACTIONS = frozenset({CHOOSE_ACTION, FAVORITE_ACTION})

MAX_INVENTORY_CHOICES = 2000
MAX_INVENTORY_FILE_BYTES = 2 * 1024 * 1024
_SAFE_TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,159}$")

MODEL_STATE_IDS = (
    "hermes_default_model",
    "hermes_provider",
    "hermes_reasoning",
    "hermes_fallbacks",
)
ACTIVITY_STATE_IDS = (
    "hermes_agent_state",
    "hermes_work_units",
    "hermes_current_activity",
    "hermes_elapsed",
    "hermes_pending_approvals",
    "hermes_last_activity",
    "hermes_completion_status",
)
ACTIVITY_VALUES_IDS = ("hermes_session_model", *ACTIVITY_STATE_IDS)
USAGE_STATE_IDS = (
    "hermes_usage_session",
    "hermes_session_input_tokens",
    "hermes_session_output_tokens",
    "hermes_session_cached_tokens",
    "hermes_daily_input_tokens",
    "hermes_daily_output_tokens",
    "hermes_daily_cached_tokens",
    "hermes_context_used",
    "hermes_context_limit",
    "hermes_context_percent",
    "hermes_session_cost_estimated",
    "hermes_session_cost_actual",
    "hermes_daily_cost_estimated",
    "hermes_daily_cost_actual",
    "hermes_compressions",
    "hermes_usage_by_model",
    "hermes_usage_by_provider",
)
MAX_USAGE_TEXT = 120
# Fixed read-only configuration probes. No user input, paths or panel bindings
# are ever added to these argv tuples.
MODEL_PROBES = (
    ("model", ("config", "get", "model", "--json")),
    ("reasoning", ("config", "get", "agent.reasoning_effort", "--json")),
    ("fallbacks", ("config", "get", "fallback_providers", "--json")),
    ("legacy_fallbacks", ("config", "get", "fallback_model", "--json")),
)

_VERSION_PATTERN = re.compile(r"Hermes Agent v([0-9][0-9A-Za-z.+~_-]{0,39})")
_ANSI_PATTERN = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_GATEWAY_LABELS = {
    "ready": "Running",
    "running": "Running",
    "starting": "Starting",
    "draining": "Draining",
    "stopping": "Stopping",
    "stopped": "Stopped",
    "degraded": "Degraded",
    "startup_failed": "Error",
    "failed": "Error",
    "error": "Error",
    "unavailable": "Unavailable",
}


def _clean_text(value, limit: int = 80) -> str | None:
    if not isinstance(value, str):
        return None
    text = _ANSI_PATTERN.sub("", value)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = " ".join(text.split())
    return text[:limit] if text else None


def _message(value: str) -> str:
    text = " ".join(value.split())
    return text if len(text) <= MAX_MESSAGE else text[:MAX_MESSAGE - 3] + "..."


def _unavailable_activity_values() -> dict[str, str]:
    return {key: "Unavailable" for key in ACTIVITY_VALUES_IDS}


def _format_duration(seconds) -> str | None:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        return None
    value = float(seconds)
    if not math.isfinite(value) or value < 0:
        return None
    if value < 10:
        return f"{value:.1f}s"
    if value < 60:
        return f"{int(round(value))}s"
    total = int(round(value))
    minutes, sec = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {sec}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m"


def _parse_activity_result(result) -> dict[str, str] | None:
    """Build verified agent/activity display values from one active-work result."""
    if not isinstance(result, dict):
        return None
    raw_units = result.get("active_work")
    if not isinstance(raw_units, list) or len(raw_units) > MAX_ACTIVITY_UNITS:
        return None
    units = [unit for unit in raw_units if isinstance(unit, dict)]
    waiting = [unit for unit in units if unit.get("waiting_for_user") is True]
    wedged = [unit for unit in units if unit.get("wedged") is True]
    chat_units = [unit for unit in units if unit.get("kind") == "chat"]
    session_model = HermesAdapter._live_session_model(result)
    # Only whether a tool is active is displayed; tool names and arguments stay private.
    tool_count = sum(1 for unit in chat_units if _clean_text(unit.get("current_tool"), 40))
    counts = {}
    for unit in units:
        kind = _clean_text(unit.get("kind"), 20)
        if kind:
            counts[kind] = counts.get(kind, 0) + 1
    if tool_count:
        activity = "Tool activity"
        if len(chat_units) > 1:
            activity += f" ({len(chat_units)} chats)"
    elif chat_units:
        activity = "Chat turn (no tool reported)"
    elif units:
        parts = [f"{kind} {count}" for kind, count in sorted(counts.items())[:2]]
        activity = ", ".join(parts) if parts else "Active work"
        if len(counts) > 2:
            activity += f" (+{len(counts) - 2} kinds)"
    else:
        activity = "No active work"
    raw_elapsed = [float(unit.get("elapsed_s")) for unit in units
                   if _format_duration(unit.get("elapsed_s")) is not None]
    if raw_elapsed:
        # Durations are formatted from verified elapsed_s values; display the longest.
        elapsed = _format_duration(max(raw_elapsed)) or "Unavailable"
    else:
        elapsed = "None" if not units else "Unavailable"
    idle_values = []
    for unit in units:
        value = unit.get("idle_s")
        if _format_duration(value) is not None:
            idle_values.append(float(value))
    last_activity = f"{_format_duration(min(idle_values))} ago" if idle_values else "Unavailable"
    if wedged:
        agent_state = "Error"
        completion = "Error reported"
    elif waiting:
        agent_state = "Waiting for approval"
        completion = "Waiting for approval/input"
    elif units:
        agent_state = "Working"
        completion = f"In progress ({len(units)})"
    else:
        agent_state = "Idle"
        completion = "No active work"
    if waiting:
        pending = f"{len(waiting)} waiting (approval/input)"
    else:
        pending = "None"
    if not units:
        work_units = "0"
    else:
        parts = [f"{kind} {count}" for kind, count in sorted(counts.items())[:3]]
        suffix = f" (+{len(counts) - 3} kinds)" if len(counts) > 3 else ""
        work_units = f"{len(units)} total" + (f" ({', '.join(parts)}{suffix})" if parts else "")
    return {
        "hermes_session_model": session_model,
        "hermes_agent_state": _clean_text(agent_state, 40) or "Unavailable",
        "hermes_work_units": _clean_text(work_units, 80) or "Unavailable",
        "hermes_current_activity": _clean_text(activity, 80) or "Unavailable",
        "hermes_elapsed": _clean_text(elapsed, 40) or "Unavailable",
        "hermes_pending_approvals": _clean_text(pending, 80) or "Unavailable",
        "hermes_last_activity": _clean_text(last_activity, 40) or "Unavailable",
        "hermes_completion_status": _clean_text(completion, 40) or "Unavailable",
    }


def private_path(path: Path, kind) -> bool:
    """True for a path owned by this user with no group or other permissions."""
    try:
        info = path.lstat()
        return kind(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
    except OSError:
        return False


def _int_nonneg(value) -> int | None:
    if type(value) is int and value >= 0:
        return value
    return None


def _number_nonneg(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _format_estimated_cost(value: float) -> str:
    if value == 0:
        return "~$0.00"
    if value < 0.01:
        return f"~${value:.4f}"
    return f"~${value:.2f}"


def _format_actual_cost(value: float) -> str:
    if value == 0:
        return "$0.00"
    if value < 0.01:
        return f"${value:.4f}"
    return f"${value:.2f}"


def _cost_fields(status, estimated, actual) -> tuple[str, str]:
    state = status.lower() if isinstance(status, str) else ""
    if state == "included":
        return "Included", "Included"
    est = _number_nonneg(estimated)
    act = _number_nonneg(actual)
    estimated_text = (_format_estimated_cost(est)
                      if state in {"estimated", "actual"} and est is not None else "Unavailable")
    actual_text = (_format_actual_cost(act)
                   if state == "actual" and act is not None else "Unavailable")
    return estimated_text, actual_text


def _compact_tokens(value: int) -> str:
    number = float(value)
    if number < 1000:
        return str(int(number))
    if number < 1_000_000:
        text = f"{number / 1000:.1f}"
        unit = "K"
    elif number < 1_000_000_000:
        text = f"{number / 1_000_000:.1f}"
        unit = "M"
    else:
        text = f"{number / 1_000_000_000:.2f}"
        unit = "B"
    if text.endswith(".0"):
        text = text[:-2]
    return text + unit


def _usage_breakdown(rows: list[tuple[str, int]]) -> str | None:
    parts = []
    for name, tokens in rows[:2]:
        clean = _clean_text(str(name), 44) or "unknown"
        parts.append(f"{clean} {_compact_tokens(tokens)}")
    if len(rows) > 2:
        parts.append(f"+{len(rows) - 2} more")
    return _clean_text("; ".join(parts), MAX_USAGE_TEXT) if parts else None


def _read_usage_database(path: Path) -> dict[str, str]:
    """Read aggregate, numeric usage metrics from Hermes' local session store read-only."""
    values = {key: "Unavailable" for key in USAGE_STATE_IDS}
    try:
        connection = sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True, timeout=1.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 500")
    except sqlite3.Error:
        return values
    try:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "sessions" not in tables:
            return values
        session_columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
        required_session = {"id", "started_at", "input_tokens", "output_tokens",
                            "cache_read_tokens", "cache_write_tokens",
                            "estimated_cost_usd", "actual_cost_usd", "cost_status"}
        if not required_session <= session_columns:
            return values
        model_usage_columns = set()
        if "session_model_usage" in tables:
            model_usage_columns = {row[1] for row in connection.execute(
                "PRAGMA table_info(session_model_usage)")}

        latest_columns = ["id", "input_tokens", "output_tokens", "cache_read_tokens",
                          "cache_write_tokens", "estimated_cost_usd", "actual_cost_usd",
                          "cost_status"]
        for optional in ("model_config", "last_activity_at", "started_at", "archived", "hidden",
                         "source", "model"):
            if optional in session_columns:
                latest_columns.append(optional)
        conditions = []
        if "archived" in session_columns:
            conditions.append("COALESCE(archived, 0) = 0")
        if "hidden" in session_columns:
            conditions.append("COALESCE(hidden, 0) = 0")
        if "last_activity_at" in session_columns:
            order = "COALESCE(last_activity_at, started_at, 0)"
        else:
            order = "COALESCE(started_at, 0)"
        query = f"SELECT {', '.join(latest_columns)} FROM sessions"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += f" ORDER BY {order} DESC LIMIT 1"
        try:
            session = connection.execute(query).fetchone()
        except sqlite3.Error:
            session = None
        if session is not None:
            latest = dict(session)
            session_id = latest.get("id")
            if isinstance(session_id, str) and session_id:
                reference = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:8]
                parts = ["Most recent session"]
                source = _clean_text(latest.get("source"), 24)
                if source:
                    parts.append(source)
                started_at = _number_nonneg(latest.get("started_at"))
                if started_at is not None:
                    try:
                        parts.append("started " + datetime.fromtimestamp(started_at)
                                     .strftime("%Y-%m-%d %H:%M"))
                    except (OverflowError, OSError, ValueError):
                        pass
                parts.append(f"ref {reference}")
                values["hermes_usage_session"] = (_clean_text(" · ".join(parts), MAX_USAGE_TEXT)
                                                  or f"ref {reference}")
            for key, column in (("hermes_session_input_tokens", "input_tokens"),
                                ("hermes_session_output_tokens", "output_tokens")):
                number = _int_nonneg(latest.get(column))
                if number is not None:
                    values[key] = f"{number:,}"
            read_cache = _int_nonneg(latest.get("cache_read_tokens"))
            write_cache = _int_nonneg(latest.get("cache_write_tokens"))
            if read_cache is not None and write_cache is not None:
                values["hermes_session_cached_tokens"] = f"{read_cache + write_cache:,}"
            estimated, actual = _cost_fields(latest.get("cost_status"),
                                             latest.get("estimated_cost_usd"),
                                             latest.get("actual_cost_usd"))
            values["hermes_session_cost_estimated"] = estimated
            values["hermes_session_cost_actual"] = actual
            if (isinstance(session_id, str) and session_id
                    and {"session_id", "task", "api_call_count"} <= model_usage_columns):
                try:
                    row = connection.execute(
                        "SELECT COUNT(*) AS n, COUNT(CASE WHEN task = 'compression' "
                        "AND api_call_count IS NULL THEN 1 END) AS null_c, "
                        "COALESCE(SUM(CASE WHEN task = 'compression' "
                        "THEN COALESCE(api_call_count, 0) ELSE 0 END), 0) AS c "
                        "FROM session_model_usage WHERE session_id = ?", (session_id,)).fetchone()
                except sqlite3.Error:
                    row = None
                if (row is not None and int(row["n"] or 0) > 0
                        and int(row["null_c"] or 0) == 0):
                    values["hermes_compressions"] = str(int(row["c"] or 0))
            context_used = context_limit = None
            model_config = latest.get("model_config")
            document = None
            if isinstance(model_config, str) and model_config:
                try:
                    document = json.loads(model_config)
                except (ValueError, RecursionError):
                    document = None
            if isinstance(document, dict):
                anchor = document.get("_usage_anchor")
                if isinstance(anchor, dict):
                    prompt = _int_nonneg(anchor.get("prompt_tokens"))
                    completion = _int_nonneg(anchor.get("completion_tokens"))
                    if prompt is not None and prompt > 0 and completion is not None:
                        context_used = prompt + completion
                        values["hermes_context_used"] = f"{context_used:,} tokens"
                route = document.get("_context_route")
                if isinstance(route, dict):
                    limit = _int_nonneg(route.get("context_length"))
                    if limit is not None and limit > 0:
                        context_limit = limit
                        values["hermes_context_limit"] = f"{limit:,} tokens"
            if context_used is not None and context_limit is not None:
                percent = min(100, max(0, round(context_used / context_limit * 100)))
                values["hermes_context_percent"] = f"{percent}%"

        day_start = (datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
                     .timestamp())
        try:
            daily = connection.execute(
                "SELECT COUNT(*) AS n, SUM(CASE WHEN input_tokens IS NOT NULL THEN input_tokens END) "
                "AS input_sum, COUNT(input_tokens) AS input_n, "
                "SUM(CASE WHEN output_tokens IS NOT NULL THEN output_tokens END) AS output_sum, "
                "COUNT(output_tokens) AS output_n, "
                "SUM(CASE WHEN cache_read_tokens IS NOT NULL AND cache_write_tokens IS NOT NULL "
                "THEN cache_read_tokens + cache_write_tokens END) AS cached_sum, "
                "COUNT(CASE WHEN cache_read_tokens IS NOT NULL AND cache_write_tokens IS NOT NULL "
                "THEN 1 END) AS cached_n, "
                "COUNT(CASE WHEN cost_status IN ('estimated', 'actual') "
                "AND estimated_cost_usd IS NOT NULL THEN 1 END) AS est_n, "
                "SUM(CASE WHEN cost_status IN ('estimated', 'actual') "
                "AND estimated_cost_usd IS NOT NULL THEN estimated_cost_usd END) AS est_sum, "
                "COUNT(CASE WHEN cost_status = 'actual' AND actual_cost_usd IS NOT NULL THEN 1 END) "
                "AS act_n, SUM(CASE WHEN cost_status = 'actual' AND actual_cost_usd IS NOT NULL "
                "THEN actual_cost_usd END) AS act_sum, "
                "COUNT(CASE WHEN cost_status = 'included' THEN 1 END) AS included_n "
                "FROM sessions WHERE started_at IS NOT NULL AND started_at >= ?",
                (day_start,)).fetchone()
        except sqlite3.Error:
            daily = None
        sessions_today = 0
        if daily is not None:
            sessions_today = int(daily["n"] or 0)
            if sessions_today == 0:
                values["hermes_daily_input_tokens"] = "0"
                values["hermes_daily_output_tokens"] = "0"
                values["hermes_daily_cached_tokens"] = "0"
                values["hermes_daily_cost_estimated"] = _format_estimated_cost(0.0)
                values["hermes_daily_cost_actual"] = "Unavailable"
            else:
                if int(daily["input_n"] or 0) == sessions_today and daily["input_sum"] is not None:
                    values["hermes_daily_input_tokens"] = f"{int(daily['input_sum']):,}"
                if int(daily["output_n"] or 0) == sessions_today and daily["output_sum"] is not None:
                    values["hermes_daily_output_tokens"] = f"{int(daily['output_sum']):,}"
                if int(daily["cached_n"] or 0) == sessions_today and daily["cached_sum"] is not None:
                    values["hermes_daily_cached_tokens"] = f"{int(daily['cached_sum']):,}"
                estimated_daily = _number_nonneg(daily["est_sum"])
                actual_daily = _number_nonneg(daily["act_sum"])
                included_today = int(daily["included_n"] or 0)
                if int(daily["est_n"] or 0) > 0 and estimated_daily is not None:
                    text = _format_estimated_cost(estimated_daily)
                    if int(daily["est_n"] or 0) < sessions_today:
                        text += " (partial)"
                    values["hermes_daily_cost_estimated"] = text
                elif included_today == sessions_today:
                    values["hermes_daily_cost_estimated"] = "Included"
                if int(daily["act_n"] or 0) > 0 and actual_daily is not None:
                    text = _format_actual_cost(actual_daily)
                    if int(daily["act_n"] or 0) + included_today < sessions_today:
                        text += " (partial)"
                    values["hermes_daily_cost_actual"] = text
                elif included_today == sessions_today:
                    values["hermes_daily_cost_actual"] = "Included"

        usage_columns = {"session_id", "model", "billing_provider", "input_tokens",
                         "output_tokens", "cache_read_tokens", "cache_write_tokens"}
        if usage_columns <= model_usage_columns:
            tokens_expression = ("u.input_tokens + u.output_tokens + "
                                 "u.cache_read_tokens + u.cache_write_tokens")
            base = ("SELECT u.{field} AS name, SUM(" + tokens_expression + ") AS tokens "
                    "FROM session_model_usage u JOIN sessions s ON s.id = u.session_id "
                    "WHERE s.started_at IS NOT NULL AND s.started_at >= ? "
                    "AND u.{field} IS NOT NULL AND TRIM(u.{field}) != '' "
                    "AND u.input_tokens IS NOT NULL AND u.output_tokens IS NOT NULL "
                    "AND u.cache_read_tokens IS NOT NULL AND u.cache_write_tokens IS NOT NULL "
                    "GROUP BY u.{field} ORDER BY tokens DESC LIMIT 6")
            try:
                incomplete = connection.execute(
                    "SELECT COUNT(*) AS n FROM session_model_usage u "
                    "JOIN sessions s ON s.id = u.session_id "
                    "WHERE s.started_at IS NOT NULL AND s.started_at >= ? "
                    "AND (u.input_tokens IS NULL OR u.output_tokens IS NULL "
                    "OR u.cache_read_tokens IS NULL OR u.cache_write_tokens IS NULL)",
                    (day_start,)).fetchone()
                incomplete_rows = int(incomplete["n"] or 0) if incomplete is not None else 1
            except sqlite3.Error:
                incomplete_rows = 1
            if incomplete_rows == 0:
                try:
                    model_rows = [(row["name"], int(row["tokens"] or 0)) for row in
                                  connection.execute(base.format(field="model"), (day_start,))]
                except sqlite3.Error:
                    model_rows = []
                if model_rows:
                    text = _usage_breakdown(model_rows)
                    if text:
                        values["hermes_usage_by_model"] = text
                elif sessions_today == 0:
                    values["hermes_usage_by_model"] = "No sessions started today"
                try:
                    provider_rows = [(row["name"], int(row["tokens"] or 0)) for row in
                                     connection.execute(base.format(field="billing_provider"),
                                                        (day_start,))]
                except sqlite3.Error:
                    provider_rows = []
                if provider_rows:
                    text = _usage_breakdown(provider_rows)
                    if text:
                        values["hermes_usage_by_provider"] = text
                elif sessions_today == 0:
                    values["hermes_usage_by_provider"] = "No sessions started today"
        return values
    except sqlite3.Error:
        return values
    finally:
        try:
            connection.close()
        except sqlite3.Error:
            pass


def _load_manifest():
    items = json.loads((Path(__file__).with_name("commands.json")).read_text(encoding="utf-8"))
    actions = []
    argv_by_id = {}
    transport_by_id = {}
    for item in items:
        action_id = item["id"]
        if action_id in argv_by_id:
            raise ValueError("Duplicate Hermes action id in commands.json.")
        transport = item.get("transport")
        argv = item.get("argv", [])
        if not isinstance(argv, list) or not all(isinstance(arg, str) and arg for arg in argv):
            raise ValueError(f"Invalid fixed argv for Hermes action {action_id}.")
        related_state = item.get("related_state_fields", [])
        if (not isinstance(related_state, list)
                or not all(isinstance(field_id, str) and field_id for field_id in related_state)
                or len(set(related_state)) != len(related_state)):
            raise ValueError(f"Invalid related_state_fields for Hermes action {action_id}.")
        kind = item.get("kind", "action")
        favorites_only = item.get("favorites_only", False)
        if kind not in {"action", "choice"} or not isinstance(favorites_only, bool):
            raise ValueError(f"Invalid action kind metadata for Hermes action {action_id}.")
        if favorites_only and kind != "choice":
            raise ValueError(f"Only choice actions may be favorites_only: {action_id}.")
        if transport == "cli":
            if kind != "action" or not argv:
                raise ValueError(f"CLI action {action_id} needs a fixed argv.")
            argv_by_id[action_id] = tuple(argv)
        elif transport in {"control", "model_config", "activity", "usage"}:
            if kind != "action" or argv:
                raise ValueError(f"{transport} action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        elif transport == "choice":
            if kind != "choice" or argv:
                raise ValueError(f"choice action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        else:
            raise ValueError(f"Unknown transport for Hermes action {action_id}.")
        transport_by_id[action_id] = transport
        actions.append(Action(action_id, item["label"], category=tuple(item["category"]),
                              note=item.get("note", ""),
                              related_actions=tuple(item.get("related_actions", ())),
                              related_state_fields=tuple(related_state),
                              kind=kind, favorites_only=favorites_only))
    if (argv_by_id.get(VERSION_ACTION) != ("--version",)
            or argv_by_id.get(CONTROL_ACTION) is not None
            or argv_by_id.get(MODELS_ACTION) is not None
            or argv_by_id.get(CHOOSE_ACTION) is not None
            or argv_by_id.get(FAVORITE_ACTION) is not None
            or argv_by_id.get(ACTIVITY_ACTION) is not None
            or argv_by_id.get(USAGE_ACTION) is not None
            or transport_by_id.get(CONTROL_ACTION) != "control"
            or transport_by_id.get(MODELS_ACTION) != "model_config"
            or transport_by_id.get(CHOOSE_ACTION) != "choice"
            or transport_by_id.get(FAVORITE_ACTION) != "choice"
            or transport_by_id.get(ACTIVITY_ACTION) != "activity"
            or transport_by_id.get(USAGE_ACTION) != "usage"
            or set(argv_by_id) != {CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION,
                                   CHOOSE_ACTION, FAVORITE_ACTION, ACTIVITY_ACTION,
                                   USAGE_ACTION}):
        raise ValueError("Hermes command manifest does not match the allowlisted adapter actions.")
    return tuple(actions), argv_by_id, transport_by_id


ACTIONS, ACTION_ARGV, ACTION_TRANSPORT = _load_manifest()
ACTION_IDS = frozenset(ACTION_ARGV)
STATE_FIELDS = (
    StateField("hermes_version", "Hermes version"),
    StateField("hermes_profile", "Profile"),
    StateField("hermes_gateway", "Gateway status", (
        ("Running", "success"), ("Starting", "warning"), ("Draining", "warning"),
        ("Stopping", "warning"), ("Stopped", "muted"), ("Degraded", "danger"),
        ("Error*", "danger"), ("Unavailable", "muted"),
    )),
    StateField("hermes_active_agents", "Active agents"),
    StateField("hermes_session_model", "Live session model"),
    StateField("hermes_default_model", "Default model (config)"),
    StateField("hermes_provider", "Provider (config)"),
    StateField("hermes_reasoning", "Reasoning (config)"),
    StateField("hermes_fallbacks", "Fallbacks (config)"),
    StateField("hermes_agent_state", "Agent state", (
        ("Idle", "muted"), ("Working", "info"), ("Waiting for approval*", "warning"),
        ("Error", "danger"), ("Unavailable", "muted"),
    )),
    StateField("hermes_work_units", "Active work units", (("0", "muted"),)),
    StateField("hermes_current_activity", "Current activity", (("No active work", "muted"),)),
    StateField("hermes_elapsed", "Elapsed time", (("None", "muted"),)),
    StateField("hermes_pending_approvals", "Pending approvals", (
        ("None", "muted"), ("*waiting*", "warning"), ("Unavailable", "muted"),
    )),
    StateField("hermes_last_activity", "Last activity", (("Unavailable", "muted"),)),
    StateField("hermes_completion_status", "Completion status", (
        ("No active work", "muted"), ("In progress*", "info"),
        ("Waiting for approval*", "warning"), ("Error*", "danger"), ("Unavailable", "muted"),
    )),
    StateField("hermes_usage_session", "Session used for metrics"),
    StateField("hermes_session_input_tokens", "Session input tokens"),
    StateField("hermes_session_output_tokens", "Session output tokens"),
    StateField("hermes_session_cached_tokens", "Session cached tokens"),
    StateField("hermes_daily_input_tokens", "Started today: input tokens"),
    StateField("hermes_daily_output_tokens", "Started today: output tokens"),
    StateField("hermes_daily_cached_tokens", "Started today: cached tokens"),
    StateField("hermes_context_used", "Context usage"),
    StateField("hermes_context_limit", "Context limit"),
    StateField("hermes_context_percent", "Context utilization", (
        ("[0-7]*%", "info"), ("[89]*%", "warning"), ("100%", "danger"),
        ("Unavailable", "muted"),
    ), progress=True),
    StateField("hermes_session_cost_estimated", "Session cost (estimated)"),
    StateField("hermes_session_cost_actual", "Session cost (actual)"),
    StateField("hermes_daily_cost_estimated", "Started today: cost (estimated)"),
    StateField("hermes_daily_cost_actual", "Started today: cost (actual)"),
    StateField("hermes_compressions", "Compressions (session)"),
    StateField("hermes_usage_by_model", "Started today: by model"),
    StateField("hermes_usage_by_provider", "Started today: by provider"),
)
_STATE_FIELD_IDS = frozenset(field.id for field in STATE_FIELDS)
if any(not set(action.related_state_fields) <= _STATE_FIELD_IDS for action in ACTIONS):
    raise ValueError("Hermes action related_state_fields references an undeclared state field.")


def _probe_status(result):
    """Return (state, json_value) for one config-get probe result."""
    if result is None:
        return "unavailable", None
    code, stdout, stderr = result
    if code != 0:
        error_text = stderr.decode("utf-8", "replace") if isinstance(stderr, (bytes, bytearray)) else ""
        return ("not_set", None) if "Config key not set" in error_text else ("unavailable", None)
    try:
        return "ok", json.loads(stdout.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        return "unavailable", None


def _parse_model_result(result) -> tuple[str, str]:
    state, value = _probe_status(result)
    if state == "not_set":
        return "Not set", "Not set"
    if state != "ok":
        return "Unavailable", "Unavailable"
    if isinstance(value, str):
        return (_clean_text(value, MAX_MODEL_TEXT) or "Not set"), "Not set"
    if isinstance(value, dict):
        model = _clean_text(value.get("default") or value.get("model"), MAX_MODEL_TEXT)
        provider = _clean_text(value.get("provider"), 40)
        return model or "Not set", provider or "Not set"
    return "Unavailable", "Unavailable"


def _parse_reasoning_result(result) -> str:
    state, value = _probe_status(result)
    if state == "not_set":
        return "Not set"
    if state != "ok":
        return "Unavailable"
    if isinstance(value, str):
        return _clean_text(value, 40) or "Not set"
    if isinstance(value, dict):
        if value.get("enabled") is False:
            return "Disabled"
        return _clean_text(value.get("effort"), 40) or "Not set"
    return "Unavailable"


def _parse_fallback_result(result) -> tuple[list[tuple[str, str]], bool]:
    """Return (entries, failed). Only provider/model are ever kept from the payload."""
    state, value = _probe_status(result)
    if state == "not_set":
        return [], False
    if state != "ok":
        return [], True
    if isinstance(value, dict):
        candidates = [value]
    elif isinstance(value, list):
        candidates = value
    else:
        return [], True
    entries = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        provider = _clean_text(item.get("provider"), 40)
        model = _clean_text(item.get("model") or item.get("default"), MAX_MODEL_TEXT)
        if provider and model:
            entries.append((provider, model))
    return entries, False


def _format_fallbacks(entries: list[tuple[str, str]]) -> str:
    if not entries:
        return "None"
    parts = [f"{provider}:{model}" for provider, model in entries]
    text = ", ".join(parts)
    if len(text) <= MAX_FALLBACK_TEXT:
        return text
    first = parts[0]
    suffix = f" (+{len(parts) - 1} more)" if len(parts) > 1 else ""
    room = MAX_FALLBACK_TEXT - len(suffix)
    if room > 3 and len(first) > room:
        first = first[:room - 3] + "..."
    return first + suffix


def _parse_model_results(results) -> dict[str, str]:
    default_model, provider = _parse_model_result(results.get("model"))
    reasoning = _parse_reasoning_result(results.get("reasoning"))
    primary, primary_failed = _parse_fallback_result(results.get("fallbacks"))
    legacy, legacy_failed = _parse_fallback_result(results.get("legacy_fallbacks"))
    if primary_failed or legacy_failed:
        fallbacks = "Unavailable"
    else:
        seen = set()
        merged = []
        for entry in [*primary, *legacy]:
            key = (entry[0].lower(), entry[1].lower())
            if key not in seen:
                seen.add(key)
                merged.append(entry)
        fallbacks = _format_fallbacks(merged)
    return {
        "hermes_default_model": default_model,
        "hermes_provider": provider,
        "hermes_reasoning": reasoning,
        "hermes_fallbacks": fallbacks,
    }


def _unavailable_model_values() -> dict[str, str]:
    return {key: "Unavailable" for key in MODEL_STATE_IDS}


def _safe_token(value, limit: int = 160) -> str | None:
    if not isinstance(value, str) or len(value) > limit:
        return None
    text = value.strip()
    return text if _SAFE_TOKEN.fullmatch(text) else None


def _choice_id(provider: str, model: str) -> str:
    return json.dumps([provider, model], separators=(",", ":"))


def _choice_pair(choice_id) -> tuple[str, str] | None:
    if not isinstance(choice_id, str) or len(choice_id) > 400:
        return None
    try:
        value = json.loads(choice_id)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, list) or len(value) != 2:
        return None
    provider = _safe_token(value[0], 80)
    model = _safe_token(value[1], 160)
    if provider is None or model is None:
        return None
    return provider, model


def _extract_model_config(value) -> dict:
    """Read only non-secret model routing fields from a config-get payload."""
    if isinstance(value, str):
        return {"default": _clean_text(value, MAX_MODEL_TEXT), "provider": None,
                "base_url": None, "api_mode": None, "has_credentials": False}
    if not isinstance(value, dict):
        return {"default": None, "provider": None, "base_url": None, "api_mode": None,
                "has_credentials": False}
    base_url = value.get("base_url")
    api_mode = value.get("api_mode")
    return {
        "default": _clean_text(value.get("default") or value.get("model"), MAX_MODEL_TEXT),
        "provider": _clean_text(value.get("provider"), 80),
        "base_url": base_url.strip() if isinstance(base_url, str) and base_url.strip() else None,
        "api_mode": api_mode.strip() if isinstance(api_mode, str) and api_mode.strip() else None,
        "has_credentials": any(isinstance(value.get(key), str) and value.get(key).strip()
                               for key in ("api_key", "key_env", "api_key_env")),
    }


class HermesAdapter:
    """Expose read-only Hermes state, allowlisted CLI probes and model configuration."""

    def __init__(self, hermes_home: Path | None = None, binary: str | Path | None = None, *,
                 snapshot_ttl: float = SNAPSHOT_TTL, version_ttl: float = VERSION_CACHE_SECONDS,
                 socket_timeout: float = SOCKET_TIMEOUT, command_timeout: float = COMMAND_TIMEOUT,
                 output_limit: int = MAX_COMMAND_OUTPUT, model_ttl: float = MODEL_CACHE_SECONDS,
                 model_command_timeout: float = MODEL_COMMAND_TIMEOUT,
                 auto_refresh_models: bool = True,
                 auto_refresh_activity: bool = True,
                 activity_ttl: float = ACTIVITY_CACHE_SECONDS,
                 activity_timeout: float = ACTIVITY_SOCKET_TIMEOUT,
                 auto_refresh_usage: bool = True,
                 usage_ttl: float = USAGE_CACHE_SECONDS):
        self.hermes_home = Path(hermes_home) if hermes_home is not None else None
        self.binary = str(binary) if binary is not None else None
        self.snapshot_ttl = max(0.0, float(snapshot_ttl))
        self.version_ttl = max(0.0, float(version_ttl))
        self.socket_timeout = max(0.01, float(socket_timeout))
        self.command_timeout = max(0.01, float(command_timeout))
        self.output_limit = max(1, int(output_limit))
        self.model_ttl = max(0.0, float(model_ttl))
        self.model_command_timeout = max(0.01, float(model_command_timeout))
        self.auto_refresh_models = bool(auto_refresh_models)
        self.auto_refresh_activity = bool(auto_refresh_activity)
        self.activity_ttl = max(0.0, float(activity_ttl))
        self.activity_timeout = max(0.01, float(activity_timeout))
        self.auto_refresh_usage = bool(auto_refresh_usage)
        self.usage_ttl = max(0.0, float(usage_ttl))
        self._cached = Snapshot(False, frozenset(), {})
        self._checked = float("-inf")
        self._gateway_info = None
        self._gateway_endpoint = None
        self._activity_lock = threading.Lock()
        self._activity_thread = None
        self._activity_loading = False
        self._activity_loaded = False
        self._activity_checked = float("-inf")
        self._activity_endpoint = None
        self._activity_values = {}
        self._usage_lock = threading.Lock()
        self._usage_thread = None
        self._usage_loading = False
        self._usage_loaded = False
        self._usage_checked = float("-inf")
        self._usage_values = {}
        self._usage_notice_requested = False
        self._version = None
        self._version_binary = None
        self._version_checked = float("-inf")
        self._model_lock = threading.Lock()
        self._model_thread = None
        self._model_loading = False
        self._model_loaded = False
        self._model_checked = float("-inf")
        self._model_binary = None
        self._model_values = {}
        self._notice = None
        self._apply_thread = None
        self._apply_running = False
        self._model_generation = 0

    def catalog(self) -> Catalog:
        return Catalog(ADAPTER_ID, ACTIONS, STATE_FIELDS, taxonomy=HERMES_TAXONOMY)

    # ── local discovery ──────────────────────────────────────────────────

    def _home(self) -> Path:
        if self.hermes_home is not None:
            return self.hermes_home
        configured = os.environ.get("HERMES_HOME")
        return Path(configured) if configured else Path.home() / ".hermes"

    def _resolve_binary(self) -> str | None:
        if self.binary is not None:
            return self.binary if self._usable_binary(self.binary) else None
        candidate = os.environ.get("HERMES_BIN") or shutil.which("hermes")
        return candidate if candidate and self._usable_binary(candidate) else None

    @staticmethod
    def _usable_binary(candidate: str) -> bool:
        return bool(candidate) and os.path.isfile(candidate) and os.access(candidate, os.X_OK)

    def _control_socket(self) -> Path | None:
        home = self._home()
        if not private_path(home, stat.S_ISDIR):
            return None
        direct = home / "gateway.sock"
        try:
            direct.lstat()
        except OSError:
            direct_exists = False
        else:
            direct_exists = True
        if direct_exists:
            return direct if private_path(direct, stat.S_ISSOCK) else None
        pointer = home / "gateway.sock.path"
        if not private_path(pointer, stat.S_ISREG):
            return None
        try:
            with pointer.open("rb") as stream:
                raw = stream.read(MAX_POINTER_BYTES + 1)
        except OSError:
            return None
        if len(raw) > MAX_POINTER_BYTES:
            return None
        try:
            target = Path(raw.decode("utf-8").strip())
        except UnicodeError:
            return None
        if not target.is_absolute():
            return None
        if not private_path(target.parent, stat.S_ISDIR) or not private_path(target, stat.S_ISSOCK):
            return None
        return target

    # ── control socket read-only protocol ────────────────────────────────

    def _send_control(self, endpoint: Path, verb: str, *,
                      require_result_protocol: bool = True,
                      timeout: float | None = None) -> dict | None:
        payload = json.dumps({"protocol": CONTROL_PROTOCOL, "id": 1, "verb": verb},
                             separators=(",", ":")).encode("utf-8") + b"\n"
        effective = self.socket_timeout if timeout is None else max(0.01, float(timeout))
        deadline = time.monotonic() + effective
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(effective)
                client.connect(str(endpoint))
                client.sendall(payload)
                data = bytearray()
                while b"\n" not in data:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    client.settimeout(remaining)
                    chunk = client.recv(4096)
                    if not chunk:
                        return None
                    data.extend(chunk)
                    if len(data) > MAX_SOCKET_RESPONSE:
                        return None
        except OSError:
            return None
        line = bytes(data).split(b"\n", 1)[0]
        try:
            response = json.loads(line.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            return None
        return self._validated_response(response, require_result_protocol)

    @staticmethod
    def _validated_response(response, require_result_protocol: bool = True) -> dict | None:
        if not isinstance(response, dict):
            return None
        if type(response.get("protocol")) is not int or response["protocol"] != CONTROL_PROTOCOL:
            return None
        if type(response.get("id")) is not int or response["id"] != 1:
            return None
        if type(response.get("ok")) is not bool or not response["ok"]:
            return None
        result = response.get("result")
        if not isinstance(result, dict):
            return None
        if require_result_protocol:
            if type(result.get("protocol")) is not int or result["protocol"] != CONTROL_PROTOCOL:
                return None
        elif "protocol" in result and (type(result["protocol"]) is not int
                                       or result["protocol"] != CONTROL_PROTOCOL):
            return None
        return result

    @staticmethod
    def _live_session_model(result) -> str:
        """Model of active chat work only; never falls back to configured defaults."""
        if result is None:
            return "Unavailable"
        units = result.get("active_work")
        if not isinstance(units, list) or len(units) > 512:
            return "Unavailable"
        chat_units = [unit for unit in units if isinstance(unit, dict) and unit.get("kind") == "chat"]
        if not chat_units:
            return "No active turn"
        models = set()
        for unit in chat_units:
            model = _clean_text(unit.get("model"), MAX_MODEL_TEXT)
            if model:
                models.add(model)
        if not models:
            return "Unavailable"
        return next(iter(models)) if len(models) == 1 else "Multiple models"

    def _query_gateway(self) -> dict | None:
        endpoint = self._control_socket()
        if endpoint is None:
            self._gateway_endpoint = None
            return None
        self._gateway_endpoint = endpoint
        identify = self._send_control(endpoint, "identify")
        if identify is None or identify.get("kind") != "hermes-gateway":
            return None
        runtime_protocol = identify.get("runtime_protocol")
        if runtime_protocol is not None and (type(runtime_protocol) is not int
                                             or runtime_protocol != CONTROL_PROTOCOL):
            return None
        info = {
            "version": _clean_text(identify.get("code_version"), 40),
            "profile": _clean_text(identify.get("profile"), 60),
            "state": _clean_text(identify.get("state"), 24),
            "active_agents": None,
        }
        status = self._send_control(endpoint, "status")
        if status is not None:
            kind = status.get("kind")
            if kind is not None and kind != "hermes-gateway":
                status = None
            else:
                state = _clean_text(status.get("gateway_state"), 24)
                if state:
                    info["state"] = state
                version = _clean_text(status.get("code_version"), 40)
                if version and not info["version"]:
                    info["version"] = version
                agents = status.get("active_agents")
                if type(agents) is int and 0 <= agents <= 1_000_000:
                    info["active_agents"] = agents
        info["state"] = info["state"] or "running"
        label = _GATEWAY_LABELS.get(info["state"].lower())
        if label is None:
            label = info["state"][:1].upper() + info["state"][1:]
        info["label"] = label
        return info

    # ── background activity polling (read-only active-work) ─────────────

    def _activity_display_values(self, gateway_online: bool) -> dict[str, str]:
        if not gateway_online:
            return _unavailable_activity_values()
        with self._activity_lock:
            if self._activity_loaded:
                return {key: self._activity_values.get(key, "Unavailable")
                        for key in ACTIVITY_VALUES_IDS}
            if self._activity_loading:
                return {key: "Loading..." for key in ACTIVITY_VALUES_IDS}
        return {key: "Not loaded" for key in ACTIVITY_VALUES_IDS}

    def _maybe_start_activity_refresh(self, now: float, endpoint: Path) -> None:
        with self._activity_lock:
            if self._activity_loading:
                return
            if (self._activity_endpoint == endpoint and self._activity_loaded
                    and now - self._activity_checked < self.activity_ttl):
                return
            self._activity_loading = True
            self._activity_endpoint = endpoint
            thread = threading.Thread(target=self._activity_worker, args=(endpoint,),
                                      name="menumenu-hermes-activity", daemon=True)
            self._activity_thread = thread
            thread.start()

    def _activity_worker(self, endpoint: Path) -> None:
        try:
            payload = self._send_control(endpoint, "active-work",
                                         require_result_protocol=False,
                                         timeout=self.activity_timeout)
            values = _parse_activity_result(payload)
            if values is None:
                values = _unavailable_activity_values()
            with self._activity_lock:
                self._activity_values = values
                self._activity_loaded = True
                self._activity_checked = time.monotonic()
                self._activity_loading = False
                self._activity_endpoint = endpoint
        except Exception:
            with self._activity_lock:
                self._activity_values = _unavailable_activity_values()
                self._activity_loaded = True
                self._activity_checked = time.monotonic()
                self._activity_loading = False
                self._activity_endpoint = endpoint
        self._checked = float("-inf")

    # ── background usage/context polling (read-only local session store) ─

    def _state_db_path(self) -> Path | None:
        home = self._home()
        if not private_path(home, stat.S_ISDIR):
            return None
        database = home / "state.db"
        if not private_path(database, stat.S_ISREG):
            return None
        for suffix in ("-wal", "-shm"):
            sidecar = home / f"state.db{suffix}"
            if sidecar.exists() and not private_path(sidecar, stat.S_ISREG):
                return None
        return database

    def _usage_display_values(self, available: bool) -> dict[str, str]:
        if not available:
            return {key: "Unavailable" for key in USAGE_STATE_IDS}
        with self._usage_lock:
            if self._usage_loaded:
                return {key: self._usage_values.get(key, "Unavailable")
                        for key in USAGE_STATE_IDS}
            if self._usage_loading:
                return {key: "Loading..." for key in USAGE_STATE_IDS}
        return {key: "Not loaded" for key in USAGE_STATE_IDS}

    def _start_usage_refresh(self, database: Path, *, force: bool = False,
                             announce: bool = False) -> bool:
        with self._usage_lock:
            if self._usage_loading:
                return False
            now = time.monotonic()
            if not force and self._usage_loaded and now - self._usage_checked < self.usage_ttl:
                return False
            self._usage_loading = True
            if announce:
                self._usage_notice_requested = True
            thread = threading.Thread(target=self._usage_worker, args=(database,),
                                      name="menumenu-hermes-usage", daemon=True)
            self._usage_thread = thread
            thread.start()
            return True

    def _usage_worker(self, database: Path) -> None:
        try:
            values = _read_usage_database(database)
        except Exception:
            values = {key: "Unavailable" for key in USAGE_STATE_IDS}
        announce = False
        with self._usage_lock:
            self._usage_values = values
            self._usage_loaded = True
            self._usage_checked = time.monotonic()
            self._usage_loading = False
            if self._usage_notice_requested:
                self._usage_notice_requested = False
                announce = True
        if announce:
            available = any(value not in {"Unavailable", "Loading...", "Not loaded"}
                            for value in values.values())
            self._notice = ("Usage and context refreshed." if available
                            else "Usage and context unavailable.")
        self._checked = float("-inf")

    # ── allowlisted CLI probes ───────────────────────────────────────────

    def _run_version_check(self, binary: str) -> str | None:
        try:
            code, stdout, _ = self._run_bounded([binary, *ACTION_ARGV[VERSION_ACTION]],
                                                self.command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            return None
        if code != 0:
            return None
        text = _clean_text(stdout.decode("utf-8", "replace"), 512)
        if not text:
            return None
        match = _VERSION_PATTERN.search(text)
        return match.group(1) if match else None

    def _run_bounded(self, argv: list[str], timeout: float,
                     limit: int) -> tuple[int, bytes, bytes]:
        """Run a fixed argv without a shell, bounding elapsed time and captured output."""
        env = None
        if self.hermes_home is not None:
            env = os.environ.copy()
            env["HERMES_HOME"] = str(self.hermes_home)
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, shell=False, close_fds=True, env=env)
        if os.name != "posix":
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                raise TimeoutError("Hermes CLI timed out.")
            if len(stdout) + len(stderr) > limit:
                raise ValueError("Hermes CLI output exceeded the limit.")
            return process.returncode, stdout, stderr
        stdout_pipe, stderr_pipe = process.stdout, process.stderr
        if stdout_pipe is None or stderr_pipe is None:  # PIPE guarantees both; satisfies type checkers.
            process.kill()
            process.wait()
            raise OSError("Hermes CLI pipes are unavailable.")
        selector = selectors.DefaultSelector()
        output = bytearray()
        errors = bytearray()
        try:
            for stream in (stdout_pipe, stderr_pipe):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_READ, stream is stdout_pipe)
            total = 0
            deadline = time.monotonic() + timeout
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Hermes CLI timed out.")
                for key, _ in selector.select(remaining):
                    chunk = os.read(key.fd, 4096)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    total += len(chunk)
                    if total > limit:
                        raise ValueError("Hermes CLI output exceeded the limit.")
                    (output if key.data else errors).extend(chunk)
            remaining = max(0.01, deadline - time.monotonic())
            try:
                code = process.wait(timeout=remaining)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError("Hermes CLI timed out.") from exc
            return code, bytes(output), bytes(errors)
        except BaseException:
            process.kill()
            try:
                process.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                pass
            raise
        finally:
            selector.close()
            for stream in (stdout_pipe, stderr_pipe):
                try:
                    stream.close()
                except OSError:
                    pass

    def _remember_version(self, version: str | None, binary: str | None, now: float) -> None:
        self._version = version
        self._version_binary = binary
        self._version_checked = now

    def _cli_version(self, now: float, binary: str) -> str | None:
        if self._version_binary == binary and now - self._version_checked < self.version_ttl:
            return self._version
        version = self._run_version_check(binary)
        self._remember_version(version, binary, now)
        return version

    # ── model configuration (background, read-only) ─────────────────────

    def _start_model_refresh(self, binary: str, *, force: bool = False) -> bool:
        with self._model_lock:
            if binary is None:
                return False
            if self._model_thread is not None and self._model_thread.is_alive():
                return False
            if self._model_binary != binary:
                self._model_loaded = False
                self._model_values = {}
            self._model_binary = binary
            if force:
                self._model_checked = float("-inf")
            self._model_loading = True
            thread = threading.Thread(target=self._model_worker, args=(binary,),
                                      name="menumenu-hermes-models", daemon=True)
            self._model_thread = thread
            thread.start()
            return True

    def _maybe_start_model_refresh(self, now: float, binary: str) -> None:
        with self._model_lock:
            if self._model_loading or self._apply_running:
                return
            if (self._model_binary == binary and self._model_loaded
                    and now - self._model_checked < self.model_ttl):
                return
        self._start_model_refresh(binary)

    def _model_worker(self, binary: str) -> None:
        results = {}
        results_lock = threading.Lock()
        with self._model_lock:
            start_generation = self._model_generation

        def probe(key: str, argv: tuple[str, ...]) -> None:
            try:
                outcome = self._run_bounded([binary, *argv], self.model_command_timeout,
                                            self.output_limit)
            except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
                outcome = None
            with results_lock:
                results[key] = outcome

        threads = []
        values = _unavailable_model_values()
        try:
            for key, argv in MODEL_PROBES:
                thread = threading.Thread(target=probe, args=(key, argv), daemon=True,
                                          name=f"menumenu-hermes-model-{key}")
                thread.start()
                threads.append(thread)
            deadline = time.monotonic() + self.model_command_timeout + 0.5
            for thread in threads:
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    thread.join(remaining)
            with results_lock:
                collected = dict(results)
            values = _parse_model_results(collected)
        except Exception:  # Never leave the loader marked busy after an unexpected failure.
            values = _unavailable_model_values()
        with self._model_lock:
            if self._model_generation != start_generation:
                self._model_loading = False
                self._checked = float("-inf")
                return
            self._model_values = values
            self._model_binary = binary
            self._model_loaded = True
            self._model_checked = time.monotonic()
            self._model_loading = False
            if all(value != "Unavailable" for value in values.values()):
                self._notice = "Model configuration refreshed."
            else:
                self._notice = "Model configuration refresh incomplete."
        self._checked = float("-inf")

    def _model_display_values(self, binary: str | None) -> dict[str, str]:
        if binary is None:
            return _unavailable_model_values()
        with self._model_lock:
            if self._model_loaded and self._model_binary == binary:
                return {key: self._model_values.get(key, "Unavailable") for key in MODEL_STATE_IDS}
            if self._model_loading and self._model_binary == binary:
                return {key: "Loading..." for key in MODEL_STATE_IDS}
        return {key: "Not loaded" for key in MODEL_STATE_IDS}

    # ── model selection and persistent configuration changes ─────────────

    def _cached_config_pair(self) -> tuple[str | None, str | None]:
        with self._model_lock:
            values = dict(self._model_values)
            loaded = self._model_loaded
        if not loaded:
            return None, None
        default = values.get("hermes_default_model")
        provider = values.get("hermes_provider")
        if default in (None, "Loading...", "Not loaded", "Unavailable", "Not set"):
            default = None
        if provider in (None, "Loading...", "Not loaded", "Unavailable", "Not set"):
            provider = None
        return default, provider

    def _cached_live_model(self) -> str:
        with self._activity_lock:
            if self._activity_loaded:
                value = self._activity_values.get("hermes_session_model")
                if isinstance(value, str) and value not in ("Unavailable", "Loading...",
                                                            "Not loaded"):
                    return value
        return "Unavailable"

    def _read_inventory_json(self, relative: str):
        home = self._home()
        if not private_path(home, stat.S_ISDIR):
            return None
        path = home / relative
        try:
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_size > MAX_INVENTORY_FILE_BYTES):
                return None
            with path.open("rb") as stream:
                raw = stream.read(MAX_INVENTORY_FILE_BYTES + 1)
        except OSError:
            return None
        if len(raw) > MAX_INVENTORY_FILE_BYTES:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            return None

    def _inventory_choices(self) -> tuple[Choice, ...]:
        current_default, current_provider = self._cached_config_pair()
        current_text = (f"Current default: {current_default} ({current_provider or 'unknown'})"
                        if current_default else "Current default: not loaded")
        detail = (f"Scope: persistent default (new sessions only). {current_text}. "
                  f"Live session: {self._cached_live_model()}. Running sessions are not changed.")
        choices = []
        seen = set()

        def add(provider, model):
            if len(choices) >= MAX_INVENTORY_CHOICES:
                return
            prov = _safe_token(provider, 80)
            mod = _safe_token(model, 160)
            if prov is None or mod is None:
                return
            choice_id = _choice_id(prov, mod)
            if choice_id in seen:
                return
            seen.add(choice_id)
            choices.append(Choice(choice_id, mod, detail, prov))

        catalog = self._read_inventory_json("cache/model_catalog.json")
        if isinstance(catalog, dict) and isinstance(catalog.get("providers"), dict):
            for provider, block in catalog["providers"].items():
                if not isinstance(block, dict):
                    continue
                models = block.get("models")
                if not isinstance(models, list):
                    continue
                for item in models:
                    if isinstance(item, dict):
                        add(provider, item.get("id"))
                    elif isinstance(item, str):
                        add(provider, item)
        cache = self._read_inventory_json("provider_models_cache.json")
        if isinstance(cache, dict):
            for provider, block in cache.items():
                if not isinstance(block, dict):
                    continue
                models = block.get("models")
                if not isinstance(models, list):
                    continue
                for item in models:
                    if isinstance(item, dict):
                        add(provider, item.get("id"))
                    elif isinstance(item, str):
                        add(provider, item)
        add(current_provider, current_default)
        return tuple(choices)

    def choices(self, action_id: str) -> tuple[Choice, ...]:
        if action_id not in CHOICE_ACTIONS:
            return ()
        return self._inventory_choices()

    def _config_get_model(self, binary: str):
        try:
            result = self._run_bounded([binary, "config", "get", "model", "--json"],
                                       self.model_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            return "unavailable", None
        return _probe_status(result)

    def _run_config_set(self, binary: str, key: str, value: str):
        if key not in {"model.default", "model.provider", "model.base_url", "model.api_mode"}:
            raise ValueError("Unsupported configuration key.")
        if not isinstance(value, str) or not value or len(value) > 500:
            raise ValueError("Invalid configuration value.")
        if any(not ch.isprintable() or ch.isspace() for ch in value):
            raise ValueError("Invalid configuration value.")
        return self._run_bounded([binary, "config", "set", key, value],
                                 self.model_command_timeout, self.output_limit)

    def _restore_model_config(self, binary: str, old: dict, *, provider_changed: bool,
                              default_changed: bool) -> bool:
        """Best-effort restore, then verify the pre-change model block; False means uncertain."""
        try:
            if provider_changed and old.get("provider"):
                self._run_config_set(binary, "model.provider", old["provider"])
                base_url = old.get("base_url")
                if base_url and "@" not in base_url and len(base_url) <= 500:
                    self._run_config_set(binary, "model.base_url", base_url)
                if old.get("api_mode"):
                    self._run_config_set(binary, "model.api_mode", old["api_mode"])
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            pass
        try:
            if default_changed and old.get("default"):
                self._run_config_set(binary, "model.default", old["default"])
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            pass
        state, value = self._config_get_model(binary)
        if state != "ok":
            return False
        restored = _extract_model_config(value)

        def route(value):
            return (value or "").strip().rstrip("/")

        return (
            (restored["default"] or "") == (old.get("default") or "")
            and (restored["provider"] or "").lower() == (old.get("provider") or "").lower()
            and route(restored["base_url"]) == route(old.get("base_url"))
            and (restored["api_mode"] or "") == (old.get("api_mode") or "")
        )

    def _values_after_apply(self, final: dict) -> dict[str, str]:
        with self._model_lock:
            if self._model_loaded:
                values = {key: self._model_values.get(key, "Unavailable")
                          for key in MODEL_STATE_IDS}
            else:
                values = _unavailable_model_values()
        values["hermes_default_model"] = final.get("default") or "Unavailable"
        values["hermes_provider"] = final.get("provider") or "Unavailable"
        return values

    def _apply_default_model(self, binary: str, target_provider: str, target_model: str):
        state, value = self._config_get_model(binary)
        if state != "ok":
            return False, "Model change not applied: configuration could not be read.", None
        current = _extract_model_config(value)
        old_default, old_provider = current["default"], current["provider"]
        same_default = old_default == target_model
        same_provider = bool(old_provider) and old_provider.lower() == target_provider.lower()
        if same_default and same_provider:
            with self._model_lock:
                if self._model_loaded:
                    values = {key: self._model_values.get(key, "Unavailable")
                              for key in MODEL_STATE_IDS}
                else:
                    values = _unavailable_model_values()
            values["hermes_default_model"] = old_default or "Unavailable"
            values["hermes_provider"] = old_provider or "Unavailable"
            return (True, _message(
                f"Default model is already {target_model} ({target_provider})."), values)
        provider_changed = not same_provider
        default_changed = not same_default
        if provider_changed and current["has_credentials"]:
            return (False,
                    "Provider change not applied: model configuration has endpoint-bound "
                    "credentials; use the native hermes model picker.", None)
        try:
            if provider_changed:
                code, _stdout, _stderr = self._run_config_set(
                    binary, "model.provider", target_provider)
                if code != 0:
                    raise RuntimeError("provider set failed")
                state2, value2 = self._config_get_model(binary)
                if state2 != "ok":
                    raise RuntimeError("provider verification failed")
                now = _extract_model_config(value2)
                if (now["provider"] or "").lower() != target_provider.lower():
                    raise RuntimeError("provider verification failed")
                if current["base_url"] is not None and now["base_url"] == current["base_url"]:
                    raise RuntimeError("previous endpoint would remain active")
                if (current["api_mode"] is not None and current["base_url"] is None
                        and now["api_mode"] == current["api_mode"]):
                    raise RuntimeError("previous API mode would remain active")
            if default_changed:
                code, _stdout, _stderr = self._run_config_set(
                    binary, "model.default", target_model)
                if code != 0:
                    raise RuntimeError("default model set failed")
            state3, value3 = self._config_get_model(binary)
            if state3 != "ok":
                raise RuntimeError("result could not be verified")
            final = _extract_model_config(value3)
            if (final["default"] != target_model
                    or (final["provider"] or "").lower() != target_provider.lower()):
                raise RuntimeError("result did not match the selected model")
            if (provider_changed and current["base_url"] is not None
                    and final["base_url"] == current["base_url"]):
                raise RuntimeError("previous endpoint remained active")
            values = self._values_after_apply(final)
            notice = _message(f"Default model set to {target_model} ({target_provider}) and "
                              f"verified. Running sessions were not changed.")
            return True, notice, values
        except (RuntimeError, OSError, ValueError, TimeoutError,
                subprocess.SubprocessError) as exc:
            restored = self._restore_model_config(binary, current,
                                                  provider_changed=provider_changed,
                                                  default_changed=default_changed)
            reason = str(exc) if isinstance(exc, RuntimeError) else "configuration command failed"
            if restored:
                recovery = "previous configuration restored and verified."
            else:
                recovery = ("recovery could not be verified; check Hermes configuration "
                            "manually.")
            return False, _message(f"Model change failed: {reason}; {recovery}"), None

    def _apply_worker(self, binary: str, provider: str, model: str) -> None:
        try:
            ok, notice, values = self._apply_default_model(binary, provider, model)
        except Exception:
            ok, notice, values = False, "Model change failed.", None
        with self._model_lock:
            self._apply_running = False
            self._model_loading = False
            if ok and values is not None:
                self._model_generation += 1
                self._model_values = values
                self._model_binary = binary
                self._model_loaded = True
                self._model_checked = time.monotonic()
            self._notice = notice
        self._checked = float("-inf")

    def invoke_choice(self, action_id: str, choice_id: str) -> Result:
        if action_id not in CHOICE_ACTIONS:
            return Result(False, "Unknown Hermes choice action.")
        binary = self._resolve_binary()
        if binary is None:
            return Result(False, "Hermes CLI is unavailable.")
        pair = _choice_pair(choice_id)
        if pair is None:
            return Result(False, "Invalid model selection.")
        provider, model = pair
        with self._model_lock:
            if self._apply_running:
                return Result(False, "A model change is already in progress.")
            self._apply_running = True
            self._model_generation += 1
            self._notice = _message(f"Applying default model {model} ({provider}) and verifying...")
            notice = self._notice
            thread = threading.Thread(target=self._apply_worker, args=(binary, provider, model),
                                      name="menumenu-hermes-apply-model", daemon=True)
            self._apply_thread = thread
            thread.start()
        self._checked = float("-inf")
        return Result(True, notice)

    # ── adapter contract ─────────────────────────────────────────────────

    def _discover(self, now: float) -> Snapshot:
        binary = self._resolve_binary()
        gateway = self._query_gateway()
        self._gateway_info = gateway
        if self.auto_refresh_models and binary is not None:
            self._maybe_start_model_refresh(now, binary)
        database = self._state_db_path()
        if (gateway is not None or binary is not None) and self.auto_refresh_usage \
                and database is not None:
            self._start_usage_refresh(database)
        usage_values = self._usage_display_values(database is not None)
        model_values = self._model_display_values(binary)
        if gateway is not None:
            if self.auto_refresh_activity and self._gateway_endpoint is not None:
                self._maybe_start_activity_refresh(now, self._gateway_endpoint)
            activity_values = self._activity_display_values(True)
            if gateway["state"].lower() in {"degraded", "startup_failed", "failed", "error"}:
                activity_values = dict(activity_values)
                activity_values["hermes_agent_state"] = "Error"
                activity_values["hermes_completion_status"] = "Gateway error"
            version = gateway["version"]
            if version:
                self._remember_version(version, binary, now)
            elif binary:
                version = self._cli_version(now, binary)
            agents = gateway["active_agents"]
            values = {
                "hermes_version": version or "Unavailable",
                "hermes_profile": gateway["profile"] or "Unavailable",
                "hermes_gateway": gateway["label"],
                "hermes_active_agents": str(agents) if agents is not None else "Unavailable",
                **activity_values,
                **usage_values,
                **model_values,
            }
            enabled = {CONTROL_ACTION, ACTIVITY_ACTION}
            if database is not None:
                enabled.add(USAGE_ACTION)
            if binary:
                enabled.update((VERSION_ACTION, MODELS_ACTION, CHOOSE_ACTION, FAVORITE_ACTION))
            return Snapshot(True, frozenset(enabled), values,
                            f"Connected — gateway {gateway['label'].lower()}",
                            notice=self._notice)
        with self._activity_lock:
            self._activity_loaded = False
            self._activity_checked = float("-inf")
        activity_values = self._activity_display_values(False)
        if binary:
            version = self._cli_version(now, binary)
            values = {
                "hermes_version": version or "Unavailable",
                "hermes_profile": "Unavailable",
                "hermes_gateway": "Stopped",
                "hermes_active_agents": "Unavailable",
                **activity_values,
                **usage_values,
                **model_values,
            }
            enabled = {CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION,
                       CHOOSE_ACTION, FAVORITE_ACTION}
            if database is not None:
                enabled.add(USAGE_ACTION)
            return Snapshot(True, frozenset(enabled), values,
                            "Hermes CLI available — gateway offline", notice=self._notice)
        return Snapshot(False, frozenset(), {}, None, notice=self._notice)

    def snapshot(self) -> Snapshot:
        now = time.monotonic()
        if now - self._checked < self.snapshot_ttl:
            return self._cached
        self._cached = self._discover(now)
        self._checked = time.monotonic()
        return self._cached

    def invoke(self, action_id: str) -> Result:
        if action_id not in ACTION_IDS:
            return Result(False, "Unknown Hermes action.")
        if action_id in CHOICE_ACTIONS:
            return Result(False, "This action requires a selected choice.")
        if action_id == CONTROL_ACTION:
            now = time.monotonic()
            state = self._discover(now)
            self._cached = state
            self._checked = time.monotonic()
            gateway = self._gateway_info
            if gateway is None:
                if self._resolve_binary():
                    return Result(False, "Hermes gateway is not running.")
                return Result(False, "Hermes is unavailable.")
            message = f"Gateway {gateway['label'].lower()}"
            if gateway["profile"]:
                message += f" — profile {gateway['profile']}"
            return Result(True, _message(message + "."))
        if action_id == ACTIVITY_ACTION:
            endpoint = self._control_socket()
            if endpoint is None:
                message = ("Hermes gateway is not running." if self._resolve_binary()
                           else "Hermes is unavailable.")
                return Result(False, message)
            payload = self._send_control(endpoint, "active-work",
                                         require_result_protocol=False,
                                         timeout=self.activity_timeout)
            values = _parse_activity_result(payload)
            if values is None:
                values = _unavailable_activity_values()
            with self._activity_lock:
                self._activity_values = values
                self._activity_loaded = True
                self._activity_checked = time.monotonic()
                self._activity_loading = False
                self._activity_endpoint = endpoint
            self._checked = float("-inf")
            if payload is None or _parse_activity_result(payload) is None:
                return Result(False, "Agent activity is unavailable.")
            self._cached = self._discover(time.monotonic())
            self._checked = time.monotonic()
            state = self._cached.values.get("hermes_agent_state") or values["hermes_agent_state"]
            return Result(True, _message(f"Agent activity refreshed — {state}."))
        if action_id == USAGE_ACTION:
            database = self._state_db_path()
            if database is None:
                self._checked = float("-inf")
                return Result(False, "Usage data is unavailable.")
            started = self._start_usage_refresh(database, force=True, announce=True)
            self._checked = float("-inf")
            if started:
                self._notice = "Refreshing usage and context..."
                return Result(True, self._notice)
            if self._usage_loading:
                return Result(True, "Usage refresh is already running.")
            return Result(False, "Usage data is unavailable.")
        binary = self._resolve_binary()
        if binary is None:
            self._checked = float("-inf")
            return Result(False, "Hermes CLI is unavailable.")
        if action_id == MODELS_ACTION:
            started = self._start_model_refresh(binary, force=True)
            if started or self._model_loading:
                self._notice = "Refreshing model configuration..."
                message = self._notice
            else:
                message = "Model configuration refresh is already running."
            self._checked = float("-inf")
            return Result(True, message)
        version = self._run_version_check(binary)
        self._remember_version(version, binary, time.monotonic())
        self._checked = float("-inf")
        if version is None:
            return Result(False, "Hermes version check failed.")
        return Result(True, _message(f"Hermes {version}"))
