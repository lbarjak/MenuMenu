"""Hermes Agent adapter: status, activity, usage/context and scheduled jobs.

The adapter never starts the gateway and never uses WebSocket RPC. Gateway state
comes only from the read-only ``identify``, ``status`` and ``active-work``
control-socket verbs; ``active-work`` is polled in a bounded daemon worker so
snapshots stay non-blocking. Aggregate usage and context metrics come from the
local Hermes session store opened read-only with schema guards and no content or
credential reads, also in a bounded daemon worker. Scheduled job overview,
history, scheduler liveness and safe job metadata come from the local cron store
read read-only; ignored free-form prompts/scripts/credentials never enter display
values. Model configuration reads use fixed allowlisted CLI probes; confirmed
model-selection choices update only the persistent default in Hermes
configuration on a background worker and verify the result. Confirmed scheduled
job choices run only fixed ``hermes cron resume|pause|run <job_id>`` subcommands
on a bounded worker and verify the stored state. Running sessions are never
switched, approved or interrupted.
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
from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import quote
from zoneinfo import ZoneInfo

from menumenu.adapter import (Action, Catalog, Choice, ChoiceInventory, Result, Snapshot,
                              StateField)
from menumenu_hermes import resources as _res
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
JOBS_CACHE_SECONDS = 2.0
SESSIONS_CACHE_SECONDS = 2.0
PROFILES_CACHE_SECONDS = 5.0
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
JOBS_ACTION = "hermes.refreshJobs"
ENABLE_JOB_ACTION = "hermes.enableScheduledJob"
DISABLE_JOB_ACTION = "hermes.disableScheduledJob"
RUN_JOB_ACTION = "hermes.runScheduledJobNow"
SESSIONS_ACTION = "hermes.refreshSessions"
SELECT_SESSION_ACTION = "hermes.selectSession"
NEW_SESSION_ACTION = "hermes.newSession"
RESUME_SESSION_ACTION = "hermes.resumeSession"
PROFILES_ACTION = "hermes.refreshProfiles"
SELECT_PROFILE_ACTION = "hermes.selectProfile"
SKILLS_ACTION = "hermes.refreshSkills"
SELECT_SKILL_ACTION = "hermes.selectSkill"
ENABLE_SKILL_ACTION = "hermes.enableSkill"
DISABLE_SKILL_ACTION = "hermes.disableSkill"
TOOLS_ACTION = "hermes.refreshTools"
SELECT_TOOL_ACTION = "hermes.selectTool"
ENABLE_TOOL_ACTION = "hermes.enableTool"
DISABLE_TOOL_ACTION = "hermes.disableTool"
MCP_ACTION = "hermes.refreshMcpServers"
SELECT_MCP_ACTION = "hermes.selectMcpServer"
ENABLE_MCP_ACTION = "hermes.enableMcpServer"
DISABLE_MCP_ACTION = "hermes.disableMcpServer"
MODEL_CHOICE_ACTIONS = frozenset({CHOOSE_ACTION, FAVORITE_ACTION})
JOB_CHOICE_ACTIONS = frozenset({ENABLE_JOB_ACTION, DISABLE_JOB_ACTION, RUN_JOB_ACTION})
SESSIONS_CHOICE_ACTIONS = frozenset({SELECT_SESSION_ACTION, RESUME_SESSION_ACTION})
PROFILES_CHOICE_ACTIONS = frozenset({SELECT_PROFILE_ACTION})
SKILLS_CHOICE_ACTIONS = frozenset({SELECT_SKILL_ACTION, ENABLE_SKILL_ACTION,
                                   DISABLE_SKILL_ACTION})
TOOLS_CHOICE_ACTIONS = frozenset({SELECT_TOOL_ACTION, ENABLE_TOOL_ACTION,
                                  DISABLE_TOOL_ACTION})
MCP_CHOICE_ACTIONS = frozenset({SELECT_MCP_ACTION, ENABLE_MCP_ACTION,
                                DISABLE_MCP_ACTION})
RESOURCE_SELECT_ACTIONS = frozenset({SELECT_SKILL_ACTION, SELECT_TOOL_ACTION,
                                     SELECT_MCP_ACTION})
RESOURCE_TOGGLE_ACTIONS = frozenset({ENABLE_SKILL_ACTION, DISABLE_SKILL_ACTION,
                                     ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION,
                                     ENABLE_MCP_ACTION, DISABLE_MCP_ACTION})
SKILL_TOGGLE_ACTIONS = frozenset({ENABLE_SKILL_ACTION, DISABLE_SKILL_ACTION})
TOOL_TOGGLE_ACTIONS = frozenset({ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION})
MCP_TOGGLE_ACTIONS = frozenset({ENABLE_MCP_ACTION, DISABLE_MCP_ACTION})
FORM_ACTIONS = frozenset({NEW_SESSION_ACTION})
CHOICE_ACTIONS = frozenset({*MODEL_CHOICE_ACTIONS, *JOB_CHOICE_ACTIONS,
                            *SESSIONS_CHOICE_ACTIONS, *PROFILES_CHOICE_ACTIONS,
                            *SKILLS_CHOICE_ACTIONS, *TOOLS_CHOICE_ACTIONS,
                            *MCP_CHOICE_ACTIONS})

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
JOBS_ACTION_TIMEOUT = 15.0
JOBS_RUN_TIMEOUT = 120.0
MAX_JOBS_FILE_BYTES = 2 * 1024 * 1024
MAX_JOB_CHOICES = 200
MAX_JOB_RECORDS = 1000
MAX_JOB_NAME = 60
MAX_JOBS_TEXT = 120
MAX_JOBS_LIST = 3
MAX_HISTORY_ITEMS = 3
MAX_EXECUTION_ROWS = 20
MAX_JOB_ID = 64
JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
JOBS_STATE_IDS = (
    "hermes_jobs_scheduler",
    "hermes_jobs_overview",
    "hermes_jobs_list",
    "hermes_jobs_next",
    "hermes_jobs_last",
    "hermes_jobs_errors",
    "hermes_jobs_history",
)
MAX_SESSION_ROWS = 200
MAX_SESSION_CHOICES = 200
MAX_SESSION_TEXT = 120
MAX_SESSION_BRIEF = 60
MAX_SESSIONS_LIST = 2
_SESSION_TITLE_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ufffc\ufff9-\ufffb]")
_SESSION_TITLE_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SESSION_TITLE_MAX = 80

SESSION_REF_PATTERN = re.compile(r"^[0-9a-f]{12}$")
SESSIONS_STATE_IDS = (
    "hermes_sessions_overview",
    "hermes_sessions_list",
    "hermes_sessions_active",
    "hermes_sessions_selected",
    "hermes_sessions_selected_state",
    "hermes_sessions_selected_activity",
    "hermes_sessions_selected_model",
    "hermes_sessions_selected_input_tokens",
    "hermes_sessions_selected_output_tokens",
    "hermes_sessions_selected_cached_tokens",
    "hermes_sessions_selected_cost_estimated",
    "hermes_sessions_selected_cost_actual",
    "hermes_sessions_selected_context_used",
    "hermes_sessions_selected_context_limit",
    "hermes_sessions_selected_context_percent",
    "hermes_sessions_selected_compressions",
    "hermes_sessions_selected_profile",
    "hermes_sessions_selected_project",
)
MAX_PROFILES_TEXT = 120
MAX_PROFILE_CHOICES = 200
MAX_PROFILE_ROWS = 200
MAX_PROFILE_CONFIG_BYTES = 2 * 1024 * 1024
MAX_ACTIVE_REGISTRY_BYTES = 2 * 1024 * 1024
MAX_ACTIVE_ENTRIES = 200
PROFILE_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_PROFILE_IDENTITY_MARKERS = ("config.yaml", ".env", "SOUL.md", "profile.yaml",
                             "auth.json", "state.db")
PROFILES_STATE_IDS = (
    "hermes_profiles_overview",
    "hermes_profiles_current",
    "hermes_profiles_current_model",
    "hermes_profiles_list",
    "hermes_profiles_selected",
    "hermes_profiles_selected_status",
)
SKILLS_STATE_IDS = _res.SKILLS_STATE_IDS
TOOLS_STATE_IDS = _res.TOOLS_STATE_IDS
MCP_STATE_IDS = _res.MCP_STATE_IDS
MAX_RESOURCE_CHOICES = 500
RESOURCE_CACHE_SECONDS = 5.0
RESOURCE_COMMAND_TIMEOUT = 15.0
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


def _local_timezone():
    configured = os.environ.get("TZ")
    if configured:
        try:
            return ZoneInfo(configured.lstrip(":"))
        except Exception:
            pass
    try:
        target = os.path.realpath("/etc/localtime")
        marker = "/zoneinfo/"
        if marker in target:
            return ZoneInfo(target.split(marker, 1)[1])
    except Exception:
        pass
    return None


def _local_day_bounds(now_epoch: float, tz=None) -> tuple[float, float]:
    """Return [local midnight, next local midnight) epochs, correct across DST."""
    if tz is None:
        tz = _local_timezone()
    if tz is not None:
        moment = datetime.fromtimestamp(now_epoch, tz)
        start = datetime(moment.year, moment.month, moment.day, tzinfo=tz)
        next_day = start.date() + timedelta(days=1)
        end = datetime(next_day.year, next_day.month, next_day.day, tzinfo=tz)
        return start.timestamp(), end.timestamp()
    local = time.localtime(now_epoch)
    start = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, 0, 0, 0, 0, 0, -1))
    next_day = datetime(local.tm_year, local.tm_mon, local.tm_mday).date() + timedelta(days=1)
    end = time.mktime((next_day.year, next_day.month, next_day.day, 0, 0, 0, 0, 0, -1))
    return start, end


def _read_usage_database(path: Path, now_epoch: float | None = None,
                         tz=None) -> dict[str, str]:
    """Read aggregate, numeric usage metrics from Hermes' local session store read-only."""
    values = {key: "Unavailable" for key in USAGE_STATE_IDS}
    if now_epoch is None:
        now_epoch = time.time()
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

        day_start, day_end = _local_day_bounds(now_epoch, tz)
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
                "FROM sessions WHERE started_at IS NOT NULL "
                "AND started_at >= ? AND started_at < ?",
                (day_start, day_end)).fetchone()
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
                    "AND s.started_at < ? "
                    "AND u.{field} IS NOT NULL AND TRIM(u.{field}) != '' "
                    "AND u.input_tokens IS NOT NULL AND u.output_tokens IS NOT NULL "
                    "AND u.cache_read_tokens IS NOT NULL AND u.cache_write_tokens IS NOT NULL "
                    "GROUP BY u.{field} ORDER BY tokens DESC LIMIT 6")
            try:
                incomplete = connection.execute(
                    "SELECT COUNT(*) AS n FROM session_model_usage u "
                    "JOIN sessions s ON s.id = u.session_id "
                    "WHERE s.started_at IS NOT NULL AND s.started_at >= ? "
                    "AND s.started_at < ? "
                    "AND (u.input_tokens IS NULL OR u.output_tokens IS NULL "
                    "OR u.cache_read_tokens IS NULL OR u.cache_write_tokens IS NULL)",
                    (day_start, day_end)).fetchone()
                incomplete_rows = int(incomplete["n"] or 0) if incomplete is not None else 1
            except sqlite3.Error:
                incomplete_rows = 1
            if incomplete_rows == 0:
                try:
                    model_rows = [(row["name"], int(row["tokens"] or 0)) for row in
                                  connection.execute(base.format(field="model"),
                                                     (day_start, day_end))]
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
                                                        (day_start, day_end))]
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




def _validated_state_db(home: Path) -> Path | None:
    """Validated private local Hermes state.db path (read-only queries only)."""
    if not private_path(home, stat.S_ISDIR):
        return None
    database = home / "state.db"
    if not private_path(database, stat.S_ISREG):
        return None
    for suffix in ("-wal", "-shm"):
        sidecar = home / f"state.db{suffix}"
        try:
            sidecar.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return None
        if not private_path(sidecar, stat.S_ISREG):
            return None
    return database


def _session_reference(raw_id: str) -> str:
    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12]


def _owning_profile_name(home: Path) -> str:
    """Return the profile whose home contains this HERMES_HOME directory."""
    try:
        resolved = home.expanduser().resolve()
        if resolved.parent.name == "profiles" and PROFILE_NAME_PATTERN.fullmatch(resolved.name):
            return resolved.name
    except OSError:
        pass
    return "default"


def _verified_projects_db(home: Path) -> Path | None:
    if not private_path(home, stat.S_ISDIR):
        return None
    database = home / "projects.db"
    if not private_path(database, stat.S_ISREG):
        return None
    for suffix in ("-wal", "-shm"):
        sidecar = home / f"projects.db{suffix}"
        try:
            sidecar.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return None
        if not private_path(sidecar, stat.S_ISREG):
            return None
    return database


def _read_hermes_projects(home: Path) -> dict | None:
    """Read Hermes project names/folders from the guarded per-profile projects.db.

    Returns None when a present store is untrusted or unreadable; a missing file
    is a valid empty store (no projects). Only project ids, names and folder
    paths used for reliable session association are read; nothing is exposed.
    """
    database = _verified_projects_db(home)
    if database is None:
        try:
            (home / "projects.db").lstat()
        except FileNotFoundError:
            return {"projects": {}, "folders": []}
        except OSError:
            return None
        return None
    try:
        connection = sqlite3.connect(f"file:{quote(str(database))}?mode=ro", uri=True,
                                     timeout=1.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 500")
    except sqlite3.Error:
        return None
    try:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "projects" not in tables:
            return None
        columns = {row[1] for row in connection.execute("PRAGMA table_info(projects)")}
        if not {"id", "name"} <= columns:
            return None
        projects = {}
        archived_col = "archived" if "archived" in columns else "0 AS archived"
        for row in connection.execute(f"SELECT id, name, {archived_col} FROM projects"):
            project_id = row["id"]
            name = _clean_text(row["name"], 80)
            if isinstance(project_id, str) and project_id and name:
                projects[project_id] = {"name": name, "archived": bool(row["archived"])}
        folders = []
        if "project_folders" in tables:
            folder_columns = {row[1] for row in connection.execute(
                "PRAGMA table_info(project_folders)")}
            if {"project_id", "path"} <= folder_columns:
                for row in connection.execute(
                        "SELECT project_id, path FROM project_folders"):
                    project_id, path = row["project_id"], row["path"]
                    if (isinstance(project_id, str) and project_id
                            and isinstance(path, str) and path and len(path) <= 4096):
                        folders.append((project_id, path))
        return {"projects": projects, "folders": folders}
    except sqlite3.Error:
        return None
    finally:
        try:
            connection.close()
        except Exception:
            pass


def _resolve_hermes_project(store: dict | None, project_id, cwd) -> str:
    """Resolve a session's project from reliable metadata, never by guessing."""
    if store is None:
        return "Unavailable"
    projects = store.get("projects", {})
    if isinstance(project_id, str) and project_id.strip():
        record = projects.get(project_id.strip())
        if record is None or record.get("archived"):
            return "Unavailable"
        return _clean_text(record.get("name"), 80) or "Unavailable"
    if project_id == "":
        return "No project"
    if not isinstance(cwd, str) or not cwd.strip() or len(cwd) > 4096:
        return "Unavailable"
    try:
        target = os.path.abspath(os.path.expanduser(cwd.strip())).rstrip("/\\") or "/"
    except (OSError, ValueError):
        return "Unavailable"
    owners = []
    for owner_id, folder in store.get("folders", []):
        record = projects.get(owner_id)
        if record is None or record.get("archived"):
            continue
        try:
            norm = os.path.abspath(os.path.expanduser(folder)).rstrip("/\\") or "/"
        except (OSError, ValueError):
            continue
        if target == norm or target.startswith(norm + os.sep):
            owners.append((len(norm), owner_id))
    if not owners:
        return "No project"
    owner_id = max(owners)[1]
    return _clean_text(projects[owner_id]["name"], 80) or "Unavailable"


def _extract_context_from_model_config(model_config) -> tuple[int | None, int | None]:
    """Read only the numeric persisted provider anchor and context length."""
    if not isinstance(model_config, str) or not model_config:
        return None, None
    try:
        document = json.loads(model_config)
    except (ValueError, RecursionError):
        return None, None
    if not isinstance(document, dict):
        return None, None
    used = limit = None
    anchor = document.get("_usage_anchor")
    if isinstance(anchor, dict):
        prompt = _int_nonneg(anchor.get("prompt_tokens"))
        completion = _int_nonneg(anchor.get("completion_tokens"))
        if prompt is not None and prompt > 0 and completion is not None:
            used = prompt + completion
    route = document.get("_context_route")
    if isinstance(route, dict):
        value = _int_nonneg(route.get("context_length"))
        if value is not None and value > 0:
            limit = value
    return used, limit


def _process_create_time(pid: int) -> float | None:
    """Best-effort Linux process creation time for stale-PID checks."""
    if pid <= 1:
        return None
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
        close = raw.rfind(")")
        if close < 0:
            return None
        fields = raw[close + 2:].split()
        if len(fields) < 20:
            return None
        start_ticks = int(fields[19])
        stat_lines = Path("/proc/stat").read_text(encoding="utf-8", errors="replace").splitlines()
        btime = None
        for line in stat_lines:
            if line.startswith("btime "):
                btime = int(line.split()[1])
                break
        if btime is None:
            return None
        hz = float(os.sysconf("SC_CLK_TCK"))
        return btime + start_ticks / hz
    except (OSError, ValueError, IndexError):
        return None


def _pid_entry_alive(pid, process_start_time=None) -> bool:
    if type(pid) is not int or pid <= 1:
        return False
    if not _pid_alive(pid):
        return False
    if process_start_time is None:
        return True
    expected = _number_nonneg(process_start_time)
    if expected is None:
        return False
    current = _process_create_time(pid)
    if current is None:
        return True
    return abs(current - expected) <= 2.0


def _read_active_sessions(home: Path) -> tuple[str, dict[str, str]]:
    """Read the guarded active-session lease registry (read-only, liveness checked)."""
    runtime = home / "runtime"
    try:
        runtime_info = runtime.lstat()
    except FileNotFoundError:
        return "ok", {}
    except OSError:
        return "unavailable", {}
    if (not stat.S_ISDIR(runtime_info.st_mode) or runtime_info.st_uid != os.getuid()
            or runtime_info.st_mode & 0o002):
        return "unavailable", {}
    path = runtime / "active_sessions.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "ok", {}
    except OSError:
        return "unavailable", {}
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o002 or info.st_size > MAX_ACTIVE_REGISTRY_BYTES):
        return "unavailable", {}
    try:
        raw = path.read_bytes()
    except OSError:
        return "unavailable", {}
    if len(raw) > MAX_ACTIVE_REGISTRY_BYTES:
        return "unavailable", {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        return "unavailable", {}
    records = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(records, list) or len(records) > MAX_ACTIVE_ENTRIES:
        return "unavailable", {}
    active: dict[str, str] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        session_id = record.get("session_id")
        if not isinstance(session_id, str) or not session_id or len(session_id) > 256:
            continue
        if not _pid_entry_alive(record.get("pid"), record.get("process_start_time")):
            continue
        surface = _safe_cli_text(record.get("surface"), 24) or "unknown"
        active[session_id] = surface
    return "ok", active


def _session_model_text(value, limit: int) -> str:
    text = _clean_text(value, limit)
    if not text:
        return "Not set"
    token = _safe_token(text, limit)
    return token if token else "Unavailable"


def _read_sessions_store(database: Path, selected_id: str | None = None,
                         now_epoch: float | None = None) -> dict:
    """Read recent safe session metadata and selected-session metrics read-only.

    ``database`` is the validated private state.db path (a home directory is
    also accepted for convenience and resolved through the same guards).
    """
    values = {key: "Unavailable" for key in SESSIONS_STATE_IDS}
    result = {"values": values, "sessions": (), "selected": None, "available": False,
              "total": 0, "truncated": 0}
    home = database.parent if database.name == "state.db" else database
    validated = _validated_state_db(home)
    if validated is None:
        return result
    database = validated
    try:
        connection = sqlite3.connect(f"file:{quote(str(database))}?mode=ro", uri=True,
                                     timeout=1.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 500")
    except sqlite3.Error:
        return result
    try:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "sessions" not in tables:
            return result
        columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
        if not {"id", "started_at"} <= columns:
            return result
        select_columns = ["id", "started_at"]
        for optional in ("source", "last_activity_at", "ended_at", "end_reason", "model",
                         "billing_provider", "input_tokens", "output_tokens",
                         "cache_read_tokens", "cache_write_tokens", "estimated_cost_usd",
                         "actual_cost_usd", "cost_status", "model_config", "message_count",
                         "hidden", "archived", "profile_name", "project_id", "cwd"):
            if optional in columns:
                select_columns.append(optional)
        conditions = []
        if "archived" in columns:
            conditions.append("COALESCE(archived, 0) = 0")
        if "hidden" in columns:
            conditions.append("COALESCE(hidden, 0) = 0")
        where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        order = ("COALESCE(last_activity_at, started_at, 0)"
                 if "last_activity_at" in columns else "COALESCE(started_at, 0)")
        try:
            total_row = connection.execute(
                f"SELECT COUNT(*) AS n FROM sessions{where}").fetchone()
            total = int(total_row["n"] or 0) if total_row is not None else 0
        except sqlite3.Error:
            return result
        try:
            raw_rows = [dict(row) for row in connection.execute(
                f"SELECT {', '.join(select_columns)} FROM sessions{where} "
                f"ORDER BY {order} DESC, started_at DESC LIMIT ?",
                (MAX_SESSION_ROWS + 1,))]
        except sqlite3.Error:
            return result
        truncated = max(0, len(raw_rows) - MAX_SESSION_ROWS)
        raw_rows = raw_rows[:MAX_SESSION_ROWS]
        owning_profile = _owning_profile_name(home)
        project_store = _read_hermes_projects(home)

        def build_row(raw: dict) -> dict | None:
            raw_id = raw.get("id")
            if not isinstance(raw_id, str) or not raw_id or len(raw_id) > 256:
                return None
            started = _number_nonneg(raw.get("started_at"))
            last_activity = _number_nonneg(raw.get("last_activity_at"))
            ended_at = _number_nonneg(raw.get("ended_at"))
            end_reason = _safe_cli_text(raw.get("end_reason"), 32)
            completed = bool((ended_at is not None and ended_at > 0) or end_reason)
            source = _safe_cli_text(raw.get("source"), 24) or "Unknown"
            model = _session_model_text(raw.get("model"), 80)
            provider = _session_model_text(raw.get("billing_provider"), 40)
            read_cache = _int_nonneg(raw.get("cache_read_tokens"))
            write_cache = _int_nonneg(raw.get("cache_write_tokens"))
            cached = (read_cache + write_cache
                      if read_cache is not None and write_cache is not None else None)
            estimated, actual = _cost_fields(raw.get("cost_status"),
                                             raw.get("estimated_cost_usd"),
                                             raw.get("actual_cost_usd"))
            context_used, context_limit = _extract_context_from_model_config(
                raw.get("model_config"))
            percent = None
            if context_used is not None and context_limit is not None:
                percent = min(100, max(0, round(context_used / context_limit * 100)))
            profile_meta = _clean_text(raw.get("profile_name"), 64)
            if profile_meta and not PROFILE_NAME_PATTERN.fullmatch(profile_meta):
                profile_meta = None
            profile_name = profile_meta or owning_profile
            project_name = _resolve_hermes_project(
                project_store, raw.get("project_id"), raw.get("cwd"))
            raw_cwd = raw.get("cwd")
            safe_cwd = raw_cwd if (isinstance(raw_cwd, str) and raw_cwd
                                   and len(raw_cwd) <= 4096) else None
            return {
                "id": raw_id, "ref": _session_reference(raw_id), "source": source,
                "started": started, "last_activity": last_activity,
                "ended_at": ended_at, "end_reason": end_reason, "completed": completed,
                "model": model, "provider": provider,
                "profile": profile_name, "project": project_name, "cwd": safe_cwd,
                "input_tokens": _int_nonneg(raw.get("input_tokens")),
                "output_tokens": _int_nonneg(raw.get("output_tokens")),
                "cached_tokens": cached,
                "cost_estimated": estimated, "cost_actual": actual,
                "context_used": context_used, "context_limit": context_limit,
                "context_percent": percent, "compressions": None,
            }

        sessions = [row for row in (build_row(raw) for raw in raw_rows) if row is not None]
        selected_row = None
        if isinstance(selected_id, str) and selected_id:
            selected_row = next((row for row in sessions if row["id"] == selected_id), None)
            if selected_row is None:
                try:
                    raw_selected = connection.execute(
                        f"SELECT {', '.join(select_columns)} FROM sessions{where} "
                        + (" AND " if where else " WHERE ") + "id = ?",
                        (selected_id,)).fetchone()
                except sqlite3.Error:
                    raw_selected = None
                if raw_selected is not None:
                    selected_row = build_row(dict(raw_selected))

        usage_columns = set()
        if "session_model_usage" in tables:
            usage_columns = {row[1] for row in connection.execute(
                "PRAGMA table_info(session_model_usage)")}
        compression_map: dict[str, str | None] = {}
        all_ids = [row["id"] for row in sessions]
        if selected_row is not None and selected_row["id"] not in all_ids:
            all_ids.append(selected_row["id"])
        if (all_ids and {"session_id", "task", "api_call_count"} <= usage_columns):
            placeholders = ",".join("?" for _ in all_ids)
            try:
                for row in connection.execute(
                        "SELECT session_id, COUNT(*) AS n, COUNT(CASE WHEN task = "
                        "'compression' AND api_call_count IS NULL THEN 1 END) AS null_c, "
                        "COALESCE(SUM(CASE WHEN task = 'compression' THEN "
                        "COALESCE(api_call_count, 0) ELSE 0 END), 0) AS c "
                        f"FROM session_model_usage WHERE session_id IN ({placeholders}) "
                        "GROUP BY session_id", all_ids):
                    sid = row["session_id"]
                    if (isinstance(sid, str) and int(row["n"] or 0) > 0
                            and int(row["null_c"] or 0) == 0):
                        compression_map[sid] = str(int(row["c"] or 0))
            except sqlite3.Error:
                compression_map = {}
        for row in sessions:
            row["compressions"] = compression_map.get(row["id"])
        if selected_row is not None:
            selected_row["compressions"] = compression_map.get(selected_row["id"])

        active_state, active_map = _read_active_sessions(home)
        active_ids = set(active_map)

        def state_of(row: dict) -> tuple[str, bool | None]:
            if row["completed"]:
                return "Completed", False
            if active_state != "ok":
                return "Unknown", None
            if row["id"] in active_ids:
                return "Active", True
            return "Inactive", False

        display = dict(values)
        display["hermes_sessions_overview"] = "No sessions recorded"
        display["hermes_sessions_list"] = "No sessions recorded"
        display["hermes_sessions_active"] = (
            "Unavailable" if active_state != "ok" else "No active sessions")
        if total > 0:
            states = [state_of(row)[0] for row in sessions]
            base = f"{total} session" + ("" if total == 1 else "s")
            if truncated:
                base += f" ({len(sessions)} newest inspected)"
            if active_state == "ok":
                counts = {name: states.count(name) for name in ("Active", "Inactive", "Completed")}
                # Active leases are authoritative even when the live session is not
                # among the inspected recent rows; keep that count consistent with
                # the currently-active-session field.
                base += (f" · {len(active_ids)} active · {counts['Inactive']} inactive"
                         f" · {counts['Completed']} completed")
            else:
                base += (f" · {states.count('Completed')} completed"
                         " · active status Unavailable")
            display["hermes_sessions_overview"] = _clean_text(base, MAX_SESSION_TEXT) or "Unavailable"
            briefs = []
            for row in sessions[:MAX_SESSIONS_LIST]:
                state, _is_active = state_of(row)
                model_part = "" if row["model"] in {"Not set", "Unavailable"} \
                    else f" · {_clean_text(row['model'], 24)}"
                briefs.append(_clean_text(
                    f"ref {row['ref']} · {row['source']} · {state}{model_part}",
                    MAX_SESSION_BRIEF) or f"ref {row['ref']}")
            shown = len(briefs)
            hidden = max(0, total - shown)
            if hidden:
                briefs.append(f"+{hidden} more older")
            display["hermes_sessions_list"] = (_limited_join(briefs, MAX_SESSION_TEXT)
                                               or "No sessions recorded")
            if active_state == "ok":
                if active_ids:
                    active_briefs = []
                    seen = set()
                    for row in sessions:
                        if row["id"] in active_ids:
                            active_briefs.append(f"ref {row['ref']} ({row['source']})")
                            seen.add(row["id"])
                    for sid in sorted(active_ids - seen):
                        active_briefs.append(f"ref {_session_reference(sid)} (active)")
                    shown_active = active_briefs[:MAX_SESSIONS_LIST]
                    if len(active_briefs) > len(shown_active):
                        shown_active.append(f"+{len(active_briefs) - len(shown_active)} more")
                    display["hermes_sessions_active"] = (
                        _clean_text(" · ".join(shown_active), MAX_SESSION_TEXT)
                        or "No active sessions")
        if selected_row is not None:
            state, _is_active = state_of(selected_row)
            state_text = {
                "Active": "Active — currently active",
                "Inactive": "Inactive — not currently active",
                "Completed": "Completed — ended",
                "Unknown": "Unknown — active status unavailable",
            }[state]
            started_text = _format_epoch_local(selected_row["started"]) or "Unavailable"
            activity_text = (_format_epoch_local(selected_row["last_activity"])
                             if selected_row["last_activity"] is not None else None)
            display["hermes_sessions_selected"] = _clean_text(
                f"ref {selected_row['ref']} · {selected_row['source']} · started {started_text}",
                MAX_SESSION_TEXT) or f"ref {selected_row['ref']}"
            display["hermes_sessions_selected_state"] = state_text
            display["hermes_sessions_selected_activity"] = (
                f"Last activity {activity_text}" if activity_text else "Unavailable")
            model = selected_row["model"]
            provider = selected_row["provider"]
            display["hermes_sessions_selected_model"] = _clean_text(
                f"{model} · {provider}", 100) or "Unavailable"
            if selected_row["input_tokens"] is not None:
                display["hermes_sessions_selected_input_tokens"] = f"{selected_row['input_tokens']:,}"
            if selected_row["output_tokens"] is not None:
                display["hermes_sessions_selected_output_tokens"] = f"{selected_row['output_tokens']:,}"
            if selected_row["cached_tokens"] is not None:
                display["hermes_sessions_selected_cached_tokens"] = f"{selected_row['cached_tokens']:,}"
            display["hermes_sessions_selected_cost_estimated"] = selected_row["cost_estimated"]
            display["hermes_sessions_selected_cost_actual"] = selected_row["cost_actual"]
            if selected_row["context_used"] is not None:
                display["hermes_sessions_selected_context_used"] = (
                    f"{selected_row['context_used']:,} tokens")
            if selected_row["context_limit"] is not None:
                display["hermes_sessions_selected_context_limit"] = (
                    f"{selected_row['context_limit']:,} tokens")
            if selected_row["context_percent"] is not None:
                display["hermes_sessions_selected_context_percent"] = (
                    f"{selected_row['context_percent']}%")
            if selected_row["compressions"] is not None:
                display["hermes_sessions_selected_compressions"] = selected_row["compressions"]
        else:
            display.update({key: "None selected" for key in SESSIONS_STATE_IDS
                            if key.startswith("hermes_sessions_selected")})
        result.update({
            "values": display, "sessions": tuple(sessions), "selected": selected_row,
            "available": True, "total": total, "truncated": truncated,
            "active_state": active_state, "active_ids": active_ids,
        })
        return result
    except sqlite3.Error:
        return result
    finally:
        try:
            connection.close()
        except sqlite3.Error:
            pass


# ── Hermes profiles (guarded local profile directories / config model fields) ──

_UNSUPPORTED_VALUE = object()


def _profile_yaml_scalar(raw: str):
    text = raw.strip()
    if not text:
        return None
    # Strip an unquoted trailing comment.
    quote = None
    cut = len(text)
    for index, char in enumerate(text):
        if quote:
            if char == quote:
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
        inner = text[1:-1]
        if text[0] == "'":
            inner = inner.replace("''", "'")
        return inner
    if text[0] in "{[]|>&*!":
        return _UNSUPPORTED_VALUE
    if text.lower() in {"null", "~"}:
        return None
    return text


def _read_profile_model(profile_dir: Path) -> tuple[str, str]:
    path = profile_dir / "config.yaml"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "Not set", "Not set"
    except OSError:
        return "Unavailable", "Unavailable"
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
            or info.st_size > MAX_PROFILE_CONFIG_BYTES):
        return "Unavailable", "Unavailable"
    try:
        raw = path.read_bytes()
    except OSError:
        return "Unavailable", "Unavailable"
    if len(raw) > MAX_PROFILE_CONFIG_BYTES:
        return "Unavailable", "Unavailable"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return "Unavailable", "Unavailable"
    model_present = provider_present = False
    model_raw = provider_raw = None
    model_unsupported = provider_unsupported = False
    in_model = False
    found_model = False
    child_indent = None
    irregular_indent = False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" \t"))
        if not in_model:
            if indent == 0 and re.match(r"^model\s*:", line):
                found_model = True
                rest = line.split(":", 1)[1].strip()
                if rest and not rest.startswith("#"):
                    value = _profile_yaml_scalar(rest)
                    if value is _UNSUPPORTED_VALUE:
                        model_unsupported = True
                    elif value is not None:
                        model_present = True
                        model_raw = value
                else:
                    in_model = True
            continue
        if indent == 0:
            break
        if child_indent is None:
            child_indent = indent
        elif indent < child_indent:
            irregular_indent = True
            continue
        # Only direct children of the top-level model mapping are authoritative;
        # nested mappings (for example routing.default) must never overwrite the
        # configured model/provider values.
        if indent != child_indent:
            continue
        match = re.match(r"^\s+(default|model|provider)\s*:\s*(.*)$", line)
        if not match:
            continue
        key, value = match.group(1), _profile_yaml_scalar(match.group(2))
        if key in ("default", "model"):
            if value is _UNSUPPORTED_VALUE:
                model_unsupported = True
            else:
                model_present = True
                model_raw = value
        else:
            if value is _UNSUPPORTED_VALUE:
                provider_unsupported = True
            else:
                provider_present = True
                provider_raw = value
    if irregular_indent:
        model_unsupported = provider_unsupported = True

    def finalize(present: bool, value, unsupported: bool, limit: int) -> str:
        if unsupported:
            return "Unavailable"
        if not present:
            return "Not set"
        if value is None:
            return "Not set"
        token = _safe_token(value, limit)
        return token if token else "Unavailable"

    if not found_model:
        return "Not set", "Not set"
    return (finalize(model_present, model_raw, model_unsupported, 80),
            finalize(provider_present, provider_raw, provider_unsupported, 40))


def _profiles_root_and_current(home: Path) -> tuple[Path, str]:
    if home.parent.name == "profiles" and PROFILE_NAME_PATTERN.fullmatch(home.name):
        root = home.parent.parent
        if home.is_dir():
            return root, home.name
    else:
        root = home
    active = "default"
    active_file = root / "active_profile"
    try:
        info = active_file.lstat()
        if (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_size <= 128):
            raw = active_file.read_bytes().decode("utf-8-sig", "strict").strip()
            if PROFILE_NAME_PATTERN.fullmatch(raw):
                profile_dir = root / "profiles" / raw
                try:
                    profile_info = profile_dir.lstat()
                    if (stat.S_ISDIR(profile_info.st_mode)
                            and not stat.S_ISLNK(profile_info.st_mode)
                            and not (root / "profiles" / ".deleted" / raw).exists()):
                        active = raw
                except OSError:
                    pass
    except (OSError, UnicodeError, ValueError):
        pass
    return root, active


def _profile_dir_live(profiles_dir: Path, name: str) -> Path | None:
    if not PROFILE_NAME_PATTERN.fullmatch(name):
        return None
    profile_dir = profiles_dir / name
    try:
        info = profile_dir.lstat()
    except OSError:
        return None
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        return None
    if (profiles_dir / ".deleted" / name).exists():
        return None
    for marker in _PROFILE_IDENTITY_MARKERS:
        try:
            marker_info = (profile_dir / marker).lstat()
            if stat.S_ISREG(marker_info.st_mode) or stat.S_ISLNK(marker_info.st_mode):
                return profile_dir
        except OSError:
            continue
    return None


def _read_profiles_store(home: Path, now: float | None = None) -> dict:
    values = {key: "Unavailable" for key in PROFILES_STATE_IDS}
    result = {"values": values, "profiles": (), "current": None, "available": False,
              "total": 0, "truncated": 0}
    root, current = _profiles_root_and_current(home)
    try:
        root_info = root.lstat()
    except OSError:
        return result
    if (not stat.S_ISDIR(root_info.st_mode) or root_info.st_uid != os.getuid()
            or root_info.st_mode & 0o002):
        return result
    records = []
    default_model, default_provider = _read_profile_model(root)
    records.append({"name": "default", "model": default_model,
                    "provider": default_provider})
    profiles_dir = root / "profiles"
    try:
        profiles_info = profiles_dir.lstat()
        profiles_live = (stat.S_ISDIR(profiles_info.st_mode)
                         and not stat.S_ISLNK(profiles_info.st_mode)
                         and profiles_info.st_uid == os.getuid()
                         and not (profiles_info.st_mode & 0o002))
    except OSError:
        profiles_live = False
    total_named = 0
    if profiles_live:
        try:
            entries = sorted(profiles_dir.iterdir(), key=lambda item: item.name)
        except OSError:
            entries = []
        for entry in entries:
            if not PROFILE_NAME_PATTERN.fullmatch(entry.name):
                continue
            profile_dir = _profile_dir_live(profiles_dir, entry.name)
            if profile_dir is None:
                continue
            total_named += 1
            if len(records) >= MAX_PROFILE_ROWS:
                continue
            model, provider = _read_profile_model(profile_dir)
            records.append({"name": entry.name, "model": model, "provider": provider})
    total = len(records)
    # Profiles beyond the row cap are counted explicitly; default is always first.
    hidden_extra = max(0, total_named - max(0, MAX_PROFILE_ROWS - 1))
    truncated = hidden_extra
    if current not in {record["name"] for record in records}:
        current_dir = root / "profiles" / current if current != "default" else root
        model, provider = _read_profile_model(current_dir)
        records.insert(0, {"name": current, "model": model, "provider": provider})
    display = {key: "Unavailable" for key in PROFILES_STATE_IDS}
    display["hermes_profiles_overview"] = (
        f"{len(records)} profile" + ("" if len(records) == 1 else "s")
        + (f" ({truncated} more not inspected)" if truncated else "")
        + f" · current: {current}")
    display["hermes_profiles_current"] = current
    current_record = next((record for record in records if record["name"] == current), None)
    if current_record is not None:
        display["hermes_profiles_current_model"] = _clean_text(
            f"{current_record['model']} · {current_record['provider']}", 100) or "Unavailable"
    briefs = []
    for record in records[:3]:
        marker = " (current)" if record["name"] == current else ""
        briefs.append(_clean_text(
            f"{record['name']}{marker} · {record['model']} · {record['provider']}",
            80) or record["name"])
    hidden = max(0, len(records) - len(briefs)) + truncated
    if hidden:
        briefs.append(f"+{hidden} more")
    display["hermes_profiles_list"] = (_limited_join(briefs, MAX_PROFILES_TEXT)
                                       or "No profiles found")
    result.update({"values": display, "profiles": tuple(records), "current": current,
                   "available": True, "total": len(records), "truncated": truncated})
    return result


_JOB_SECRET_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=:-]{8,}"),
    re.compile(r"(?i)(authorization\s*[:=]\s*(?:basic|bearer|token)\s+)\S+"),
    re.compile(r"(?i)(https?://api\.telegram\.org/bot\d+:)[A-Za-z0-9_-]+"),
    re.compile(r"(?i)(https?://(?:discord|discordapp)\.com/api/webhooks/\d+/)[A-Za-z0-9_-]+"),
    re.compile(r"(?i)(https?://hooks\.slack\.com/services/)[A-Za-z0-9/_-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_[A-Za-z0-9_]{16,})\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    re.compile(r"(?i)\b((?:[a-z0-9]+[_-])*(?:api[_-]?key|token|secret|password|passwd|"
               r"credential|authorization|auth))\s*[=:]\s*\S+"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://)[^\s/@]+@"),
    re.compile(r"\blocal-[0-9a-fA-F]{8,}\b"),
    re.compile(r"\b[0-9a-fA-F]{24,}\b"),
    re.compile(r"(?i)\b(chat(?:[ _-]?id)?|session(?:[ _-]?key)?|user[_-]?id)"
               r"\s*[:=#]?\s*[A-Za-z0-9:_.\-/]{4,}"),
)


def _safe_cli_text(value, limit: int = 80) -> str | None:
    text = _clean_text(value, 500)
    if not text:
        return None
    for pattern in _JOB_SECRET_PATTERNS:
        text = pattern.sub(lambda match: (match.group(1) + "[redacted]")
                           if match.lastindex else "[redacted]", text)
    return _clean_text(text, limit)


def _parse_iso_epoch(value) -> float | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.timestamp()
    except (OverflowError, OSError, ValueError):
        return None


def _format_epoch_local(epoch: float | None) -> str | None:
    if epoch is None or not math.isfinite(epoch):
        return None
    try:
        return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return None


def _format_epoch_short(epoch: float | None) -> str:
    if epoch is None or not math.isfinite(epoch):
        return "?"
    try:
        moment = datetime.fromtimestamp(epoch)
        now = datetime.now()
        if moment.date() == now.date():
            return moment.strftime("%H:%M")
        return moment.strftime("%m-%d %H:%M")
    except (OverflowError, OSError, ValueError):
        return "?"


def _cron_file_ok(path: Path) -> bool:
    """Regular file owned by this user, not group/world-writable, in a private dir."""
    try:
        parent = path.parent.lstat()
        info = path.lstat()
    except OSError:
        return False
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.getuid() or parent.st_mode & 0o077:
        return False
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        return False
    return not info.st_mode & 0o022


def _pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _read_scheduler_status(cron_dir: Path, now: float) -> str:
    heartbeat = cron_dir / "ticker_heartbeat"
    if not _cron_file_ok(heartbeat):
        return "Unavailable"
    try:
        raw = heartbeat.read_bytes()
    except OSError:
        return "Unavailable"
    if len(raw) > 128:
        return "Unavailable"
    fields = raw.decode("utf-8", "replace").split()
    try:
        stamp = float(fields[0])
        pid = int(fields[1]) if len(fields) >= 2 else 0
    except (IndexError, ValueError):
        return "Unavailable"
    if not math.isfinite(stamp) or stamp <= 0:
        return "Unavailable"
    age = max(0.0, now - stamp)
    if age > 200.0 or not _pid_alive(pid):
        return "Stopped"
    success = cron_dir / "ticker_last_success"
    if not _cron_file_ok(success):
        return "Stale"
    try:
        success_raw = success.read_bytes()
        if len(success_raw) > 64:
            return "Stale"
        success_stamp = float(success_raw.decode("utf-8", "replace").split()[0])
    except (IndexError, OSError, UnicodeError, ValueError):
        return "Stale"
    if not math.isfinite(success_stamp) or max(0.0, now - success_stamp) > 200.0:
        return "Stale"
    return "Running"


def _job_status(job: dict) -> tuple[str, bool]:
    stored = _clean_text(job.get("state"), 20) or ""
    if stored == "completed":
        return "Completed", True
    if stored == "error":
        return "Error", True
    if job.get("enabled", True) is not True:
        return "Disabled", False
    return "Enabled", False


def _format_job_schedule(job: dict) -> str:
    schedule = job.get("schedule")
    display = _safe_cli_text(job.get("schedule_display"), 60)
    if display:
        return display
    if isinstance(schedule, dict):
        kind = _clean_text(schedule.get("kind"), 16)
        if kind == "interval":
            minutes = _int_nonneg(schedule.get("minutes"))
            if minutes is not None:
                return f"every {minutes}m"
        if kind == "cron":
            expr = _safe_cli_text(schedule.get("expr"), 60)
            return f"cron {expr}" if expr else "cron"
        if kind == "once":
            run_at = schedule.get("run_at")
            epoch = _parse_iso_epoch(run_at)
            when = _format_epoch_local(epoch) or _safe_cli_text(run_at, 40)
            return f"once {when}" if when else "once"
        for key in ("display", "value", "expr", "run_at"):
            text = _safe_cli_text(schedule.get(key), 60)
            if text:
                return text
    return "Unavailable"


def _format_job_result(job: dict) -> str:
    status = _safe_cli_text(job.get("last_status"), 32)
    if status is None:
        return "No runs recorded"
    if status == "ok":
        return "ok"
    if status == "delivery_queued":
        return "finished; delivery pending"
    if status == "delivery_failed":
        detail = _safe_cli_text(job.get("last_delivery_error"), 60)
        return "delivery failed" + (f": {detail}" if detail else "")
    if status == "cancelled":
        return "cancelled"
    detail = _safe_cli_text(job.get("last_error") or job.get("last_delivery_error"), 60)
    if detail and detail.lower() in status.lower():
        return status
    return status + (f": {detail}" if detail else "")


def _job_display_name(job: dict) -> str:
    """Sanitize a job name and hide names auto-derived from prompt text."""
    raw_name = job.get("name")
    if isinstance(raw_name, str):
        prompt = job.get("prompt")
        if isinstance(prompt, str):
            stripped = prompt.strip()
            if stripped:
                auto_name = stripped[:50].strip()
                if _clean_text(raw_name, 200) == _clean_text(auto_name, 200):
                    return "(prompt-derived name hidden)"
    return _safe_cli_text(raw_name, MAX_JOB_NAME) or "(unnamed job)"


def _safe_job_record(job: dict) -> dict | None:
    if not isinstance(job, dict):
        return None
    job_id = job.get("id")
    if not isinstance(job_id, str) or len(job_id) > MAX_JOB_ID \
            or not JOB_ID_PATTERN.fullmatch(job_id):
        return None
    name = _job_display_name(job)
    status, terminal = _job_status(job)
    schedule = _format_job_schedule(job)
    next_epoch = _parse_iso_epoch(job.get("next_run_at"))
    last_epoch = _parse_iso_epoch(job.get("last_run_at"))
    if status == "Disabled":
        next_text = "Not scheduled"
    elif status == "Completed":
        next_text = "None"
    else:
        next_text = _format_epoch_local(next_epoch) or "Unavailable"
    last_time = _format_epoch_local(last_epoch)
    last_result = _format_job_result(job)
    error_text = None
    raw_status = _safe_cli_text(job.get("last_status"), 24)
    if raw_status in {"error", "failed", "delivery_failed"} or status == "Error":
        if raw_status == "delivery_failed":
            error_text = _safe_cli_text(job.get("last_delivery_error"), 70) or "delivery failed"
        else:
            error_text = _safe_cli_text(job.get("last_error")
                                        or job.get("last_delivery_error"), 70) or "last run failed"
    last_part = ("last none" if last_result == "No runs recorded"
                 else f"last {last_time or 'unknown'} · {last_result}")
    detail = _safe_cli_text(
        f"ID: {job_id} · {status} · {schedule} · next {next_text} · {last_part}", 195) or ""
    return {
        "id": job_id, "name": name, "status": status, "terminal": terminal,
        "schedule": schedule, "next_epoch": next_epoch, "next_text": next_text,
        "last_epoch": last_epoch, "last_time": last_time or "No runs recorded",
        "last_result": last_result, "error": error_text, "detail": detail,
    }


def _read_jobs_raw(home: Path) -> tuple[bool, list[dict], int]:
    """Return (ok, first MAX_JOB_RECORDS dict records, total raw record count)."""
    cron_dir = home / "cron"
    try:
        cron_dir.lstat()
    except FileNotFoundError:
        return True, [], 0
    except OSError:
        return False, [], 0
    if not private_path(cron_dir, stat.S_ISDIR):
        return False, [], 0
    jobs_path = cron_dir / "jobs.json"
    try:
        jobs_path.lstat()
    except FileNotFoundError:
        return True, [], 0
    except OSError:
        return False, [], 0
    if not _cron_file_ok(jobs_path):
        return False, [], 0
    try:
        if jobs_path.lstat().st_size > MAX_JOBS_FILE_BYTES:
            return False, [], 0
        raw = jobs_path.read_bytes()
    except OSError:
        return False, [], 0
    if len(raw) > MAX_JOBS_FILE_BYTES:
        return False, [], 0
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError, RecursionError):
        return False, [], 0
    if isinstance(data, dict):
        records = data.get("jobs")
    else:
        records = data
    if not isinstance(records, list):
        return False, [], 0
    total = len(records)
    processed = [item for item in records[:MAX_JOB_RECORDS] if isinstance(item, dict)]
    return True, processed, total


def _read_execution_ledger(home: Path, now: float) -> dict:
    cron_dir = home / "cron"
    try:
        cron_dir.lstat()
    except FileNotFoundError:
        return {"state": "empty", "rows": [], "incidents": [], "total": 0}
    except OSError:
        return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
    if not private_path(cron_dir, stat.S_ISDIR):
        return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
    database = cron_dir / "executions.db"
    try:
        database.lstat()
    except FileNotFoundError:
        return {"state": "empty", "rows": [], "incidents": [], "total": 0}
    except OSError:
        return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
    if not _cron_file_ok(database):
        return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
    for suffix in ("-wal", "-shm"):
        sidecar = cron_dir / f"executions.db{suffix}"
        try:
            sidecar.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
        if not _cron_file_ok(sidecar):
            return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
    connection = None
    try:
        connection = sqlite3.connect(f"file:{quote(str(database))}?mode=ro",
                                     uri=True, timeout=1.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 500")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if "executions" not in tables:
            return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
        columns = {row[1] for row in connection.execute("PRAGMA table_info(executions)")}
        required = {"id", "job_id", "status", "claimed_at", "started_at",
                    "finished_at", "error", "delivery_outcome"}
        if not required <= columns:
            return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
        total_row = connection.execute(
            "SELECT COUNT(*) AS n FROM executions").fetchone()
        total_rows = int(total_row["n"] or 0) if total_row is not None else 0
        scheduled_col = "scheduled_instant" if "scheduled_instant" in columns else "NULL"
        raw_rows = connection.execute(
            "SELECT id, job_id, status, claimed_at, started_at, finished_at, error, "
            f"delivery_outcome, {scheduled_col} AS scheduled_instant FROM executions "
            "ORDER BY julianday(claimed_at) DESC, claimed_at DESC, id DESC LIMIT ?",
            (MAX_EXECUTION_ROWS,)).fetchall()
        rows = []
        for row in raw_rows:
            claim_epoch = _parse_iso_epoch(row["claimed_at"])
            started_epoch = _parse_iso_epoch(row["started_at"])
            finished_epoch = _parse_iso_epoch(row["finished_at"])
            rows.append({
                "id": _clean_text(row["id"], 64) or "",
                "job_id": _clean_text(row["job_id"], MAX_JOB_ID) or "",
                "status": _safe_cli_text(row["status"], 24) or "unknown",
                "scheduled_instant": _clean_text(row["scheduled_instant"], 64),
                "claim_epoch": claim_epoch, "started_epoch": started_epoch,
                "finished_epoch": finished_epoch,
                "time": _format_epoch_local(finished_epoch or started_epoch or claim_epoch),
                "short_time": _format_epoch_short(finished_epoch or started_epoch
                                                    or claim_epoch),
                "error": _safe_cli_text(row["error"], 90),
                "delivery": _safe_cli_text(row["delivery_outcome"], 30),
            })
        incidents = []
        if "cron_incidents" in tables:
            incident_columns = {row[1] for row in connection.execute(
                "PRAGMA table_info(cron_incidents)")}
            if {"id", "job_id", "state", "error", "failure_type"} <= incident_columns:
                for row in connection.execute(
                        "SELECT job_id, state, error, failure_type FROM cron_incidents "
                        "WHERE state IN ('detected', 'alerted') ORDER BY id"):
                    incidents.append({
                        "job_id": _clean_text(row["job_id"], MAX_JOB_ID) or "",
                        "state": _safe_cli_text(row["state"], 16) or "detected",
                        "error": _safe_cli_text(row["error"], 80) or "failure recorded",
                        "failure_type": _safe_cli_text(row["failure_type"], 24) or "unknown",
                    })
        return {"state": "ok", "rows": rows, "incidents": incidents, "total": total_rows}
    except sqlite3.Error:
        return {"state": "unavailable", "rows": [], "incidents": [], "total": 0}
    finally:
        if connection is not None:
            try:
                connection.close()
            except sqlite3.Error:
                pass


def _limited_join(entries: list[str], limit: int) -> str:
    for keep in range(len(entries), 0, -1):
        extra = len(entries) - keep
        text = "; ".join(entries[:keep])
        if extra:
            text += f"; +{extra} more"
        if len(text) <= limit:
            return _clean_text(text, limit) or ""
    return _clean_text(entries[0], limit) or "" if entries else ""


def _delivery_label(value: str | None) -> str:
    return {
        "delivered": "delivered",
        "failed": "not delivered",
        "queued": "delivery pending",
        "not_configured": "no target",
        "suppressed": "nothing sent",
        "suppressed_acked": "notice withheld",
    }.get(value or "", value or "unknown")


def _empty_jobs_values() -> dict[str, str]:
    return {
        "hermes_jobs_scheduler": "Unavailable",
        "hermes_jobs_overview": "No scheduled jobs",
        "hermes_jobs_list": "No scheduled jobs",
        "hermes_jobs_next": "None scheduled",
        "hermes_jobs_last": "No executions recorded",
        "hermes_jobs_errors": "No errors",
        "hermes_jobs_history": "No executions recorded",
    }


def _read_jobs_store(home: Path, now: float) -> dict:
    values = {key: "Unavailable" for key in JOBS_STATE_IDS}
    result = {"values": values, "jobs": (), "available": False}
    try:
        home.lstat()
    except OSError:
        return result
    if not private_path(home, stat.S_ISDIR):
        return result
    cron_dir = home / "cron"
    try:
        cron_dir.lstat()
        cron_exists = True
    except FileNotFoundError:
        cron_exists = False
    except OSError:
        return result
    if cron_exists and not private_path(cron_dir, stat.S_ISDIR):
        return result
    if cron_exists:
        values["hermes_jobs_scheduler"] = _read_scheduler_status(cron_dir, now)
    jobs_ok, raw_jobs, total_raw = _read_jobs_raw(home)
    if not jobs_ok:
        return result
    safe_jobs = []
    for raw_job in raw_jobs:
        safe = _safe_job_record(raw_job)
        if safe is not None:
            safe_jobs.append(safe)
    processed_raw = min(total_raw, MAX_JOB_RECORDS)
    truncated_jobs = max(0, total_raw - MAX_JOB_RECORDS)
    invalid_jobs = max(0, processed_raw - len(safe_jobs))
    ledger = _read_execution_ledger(home, now)
    result["jobs"] = tuple(safe_jobs)
    result["available"] = True
    result["total_jobs"] = total_raw
    result["truncated_jobs"] = truncated_jobs
    result["invalid_jobs"] = invalid_jobs
    total = len(safe_jobs)
    if total_raw == 0:
        values["hermes_jobs_overview"] = "No scheduled jobs"
        values["hermes_jobs_list"] = "No scheduled jobs"
        values["hermes_jobs_next"] = "None scheduled"
        values["hermes_jobs_last"] = "No executions recorded"
    elif total == 0:
        values["hermes_jobs_overview"] = _clean_text(
            f"0 valid jobs · {invalid_jobs} invalid record"
            + ("" if invalid_jobs == 1 else "s") + " skipped"
            + (f" · {truncated_jobs} beyond limit {MAX_JOB_RECORDS}"
               if truncated_jobs else ""), MAX_JOBS_TEXT) or "Unavailable"
        values["hermes_jobs_list"] = "No valid scheduled jobs"
        values["hermes_jobs_next"] = "None scheduled"
        values["hermes_jobs_last"] = "No executions recorded"
    else:
        counts = {"Enabled": 0, "Disabled": 0, "Completed": 0, "Error": 0}
        for job in safe_jobs:
            counts[job["status"]] = counts.get(job["status"], 0) + 1
        if truncated_jobs or invalid_jobs:
            parts = [f"{total_raw} jobs ({processed_raw} inspected"
                     + (f", {truncated_jobs} beyond limit {MAX_JOB_RECORDS}"
                        if truncated_jobs else "")
                     + (f", {invalid_jobs} invalid skipped" if invalid_jobs else "")
                     + ")"]
        else:
            parts = [f"{total} job" + ("" if total == 1 else "s")]
        parts.extend([f"{counts['Enabled']} enabled", f"{counts['Disabled']} disabled"])
        if counts["Completed"]:
            parts.append(f"{counts['Completed']} completed")
        if counts["Error"]:
            parts.append(f"{counts['Error']} error")
        values["hermes_jobs_overview"] = _clean_text(" · ".join(parts), MAX_JOBS_TEXT) or "Unavailable"
        briefs = [
            _clean_text(f"{job['name']} [{job['status']}] · {job['schedule']} · "
                        f"next {job['next_text']}", 120) or job["name"]
            for job in safe_jobs
        ]
        shown = briefs[:MAX_JOBS_LIST]
        hidden = max(0, total_raw - len(shown))
        values["hermes_jobs_list"] = _limited_join(
            shown + ([f"+{hidden} more"] if hidden else []),
            MAX_JOBS_TEXT) or "Unavailable"
        next_jobs = [job for job in safe_jobs
                     if job["status"] == "Enabled" and job["next_epoch"] is not None]
        if next_jobs:
            earliest = min(next_jobs, key=lambda job: job["next_epoch"])
            values["hermes_jobs_next"] = _clean_text(
                f"{earliest['name']} · {earliest['next_text']}", MAX_JOBS_TEXT) or "Unavailable"
        elif any(job["status"] == "Enabled" for job in safe_jobs):
            values["hermes_jobs_next"] = "Unavailable"
        else:
            values["hermes_jobs_next"] = "None scheduled"
        last_jobs = [job for job in safe_jobs if job["last_epoch"] is not None]
        if last_jobs:
            latest = max(last_jobs, key=lambda job: job["last_epoch"])
            values["hermes_jobs_last"] = _clean_text(
                f"{latest['name']} · {latest['last_time']} · {latest['last_result']}",
                MAX_JOBS_TEXT) or "Unavailable"
        else:
            values["hermes_jobs_last"] = "No executions recorded"
    names = {job["id"]: job["name"] for job in safe_jobs}
    if ledger["state"] == "unavailable":
        values["hermes_jobs_history"] = "Unavailable"
        values["hermes_jobs_errors"] = "Unavailable"
    else:
        rows = ledger["rows"]
        if not rows:
            values["hermes_jobs_history"] = "No executions recorded"
        else:
            delivery_short = {
                "delivered": "delivered", "failed": "undelivered", "queued": "pending",
                "not_configured": "no target", "suppressed": "silent",
                "suppressed_acked": "silent",
            }
            entries = []
            for row in rows[:MAX_HISTORY_ITEMS + 2]:
                name = _clean_text(names.get(row["job_id"]) or (
                    f"job {row['job_id'][:6]}" if row["job_id"] else "unknown job"), 28) \
                    or "unknown job"
                status_text = row["status"]
                if status_text == "completed" and row["delivery"]:
                    status_text += "/" + delivery_short.get(row["delivery"], row["delivery"])
                elif row["error"] and status_text in {"failed", "unknown"}:
                    status_text += f": {_clean_text(row['error'], 30) or ''}"
                    status_text = status_text.rstrip(": ")
                entries.append(_clean_text(
                    f"{name} {status_text} @{row['short_time']}", 70) or name)
            total_rows = int(ledger.get("total", len(rows)) or 0)
            more = max(0, total_rows - len(entries))
            if more:
                entries.append(f"+{more} more")
            values["hermes_jobs_history"] = _limited_join(entries, MAX_JOBS_TEXT) or "Unavailable"
        job_errors = []
        for job in safe_jobs:
            if job["error"]:
                job_errors.append(_clean_text(f"{job['name']}: {job['error']}", 90)
                                  or job["name"])
        incident_entries = []
        incidents = ledger["incidents"]
        for incident in incidents:
            name = names.get(incident["job_id"]) or "unknown job"
            detail = _clean_text(f"{name}: {incident['error']}", 90) or name
            if detail not in job_errors and detail not in incident_entries:
                incident_entries.append(detail)
        recent_errors = []
        for row in ledger["rows"]:
            if row["status"] in {"failed", "unknown"}:
                name = names.get(row["job_id"]) or (
                    f"job {row['job_id'][:6]}" if row["job_id"] else "unknown job")
                detail = _clean_text(
                    f"{name}: {row['error'] or row['status']}", 90) or name
                if detail not in job_errors and detail not in incident_entries \
                        and detail not in recent_errors:
                    recent_errors.append(detail)
        prefix_parts = []
        entries = []
        if job_errors:
            prefix_parts.append(f"{len(job_errors)} job error"
                                + ("" if len(job_errors) == 1 else "s"))
            entries.extend(job_errors)
        if incidents:
            prefix_parts.append(f"{len(incidents)} open incident"
                                + ("" if len(incidents) == 1 else "s"))
            entries.extend(incident_entries)
        if not entries and recent_errors:
            prefix_parts.append(f"{len(recent_errors)} recent failure"
                                + ("" if len(recent_errors) == 1 else "s"))
            entries.extend(recent_errors)
        if not entries:
            values["hermes_jobs_errors"] = "No errors"
        else:
            prefix = " · ".join(prefix_parts)
            room = MAX_JOBS_TEXT - len(prefix) - 3
            body = _limited_join(entries, max(20, room))
            values["hermes_jobs_errors"] = _clean_text(
                f"{prefix}: {body}" if body else prefix, MAX_JOBS_TEXT) or "Unavailable"
    return result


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
        favorite_domain = item.get("favorite_domain", "")
        if kind not in {"action", "choice", "form"} or not isinstance(favorites_only, bool):
            raise ValueError(f"Invalid action kind metadata for Hermes action {action_id}.")
        if favorites_only and kind != "choice":
            raise ValueError(f"Only choice actions may be favorites_only: {action_id}.")
        if (not isinstance(favorite_domain, str) or len(favorite_domain) > 120
                or (favorite_domain and not all(
                    ch.isascii() and (ch.isalnum() or ch in "_.:/-") for ch in favorite_domain))
                or (favorite_domain and not favorite_domain[0].isalnum())):
            raise ValueError(f"Invalid favorite_domain for Hermes action {action_id}.")
        if favorite_domain and kind != "choice":
            raise ValueError(f"Only choice actions may declare favorite_domain: {action_id}.")
        if transport == "cli":
            if kind != "action" or not argv:
                raise ValueError(f"CLI action {action_id} needs a fixed argv.")
            argv_by_id[action_id] = tuple(argv)
        elif transport in {"control", "model_config", "activity", "usage", "jobs",
                           "sessions", "profiles", "skills", "tools", "mcp"}:
            if kind != "action" or argv:
                raise ValueError(f"{transport} action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        elif transport in {"choice", "job_action"}:
            if kind != "choice" or argv:
                raise ValueError(f"{transport} action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        elif transport == "form":
            if kind != "form" or argv:
                raise ValueError(f"form action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        else:
            raise ValueError(f"Unknown transport for Hermes action {action_id}.")
        transport_by_id[action_id] = transport
        actions.append(Action(action_id, item["label"], category=tuple(item["category"]),
                              note=item.get("note", ""),
                              related_actions=tuple(item.get("related_actions", ())),
                              related_state_fields=tuple(related_state),
                              kind=kind, favorites_only=favorites_only,
                              favorite_domain=favorite_domain,
                              confirm_text=item.get("confirm_text", "")))
    if (argv_by_id.get(VERSION_ACTION) != ("--version",)
            or argv_by_id.get(CONTROL_ACTION) is not None
            or argv_by_id.get(MODELS_ACTION) is not None
            or argv_by_id.get(CHOOSE_ACTION) is not None
            or argv_by_id.get(FAVORITE_ACTION) is not None
            or argv_by_id.get(ACTIVITY_ACTION) is not None
            or argv_by_id.get(USAGE_ACTION) is not None
            or argv_by_id.get(JOBS_ACTION) is not None
            or argv_by_id.get(ENABLE_JOB_ACTION) is not None
            or argv_by_id.get(DISABLE_JOB_ACTION) is not None
            or argv_by_id.get(RUN_JOB_ACTION) is not None
            or argv_by_id.get(SESSIONS_ACTION) is not None
            or argv_by_id.get(SELECT_SESSION_ACTION) is not None
            or argv_by_id.get(NEW_SESSION_ACTION) is not None
            or argv_by_id.get(RESUME_SESSION_ACTION) is not None
            or argv_by_id.get(PROFILES_ACTION) is not None
            or argv_by_id.get(SELECT_PROFILE_ACTION) is not None
            or argv_by_id.get(SKILLS_ACTION) is not None
            or argv_by_id.get(SELECT_SKILL_ACTION) is not None
            or argv_by_id.get(ENABLE_SKILL_ACTION) is not None
            or argv_by_id.get(DISABLE_SKILL_ACTION) is not None
            or argv_by_id.get(TOOLS_ACTION) is not None
            or argv_by_id.get(SELECT_TOOL_ACTION) is not None
            or argv_by_id.get(ENABLE_TOOL_ACTION) is not None
            or argv_by_id.get(DISABLE_TOOL_ACTION) is not None
            or argv_by_id.get(MCP_ACTION) is not None
            or argv_by_id.get(SELECT_MCP_ACTION) is not None
            or argv_by_id.get(ENABLE_MCP_ACTION) is not None
            or argv_by_id.get(DISABLE_MCP_ACTION) is not None
            or transport_by_id.get(CONTROL_ACTION) != "control"
            or transport_by_id.get(MODELS_ACTION) != "model_config"
            or transport_by_id.get(CHOOSE_ACTION) != "choice"
            or transport_by_id.get(FAVORITE_ACTION) != "choice"
            or transport_by_id.get(ACTIVITY_ACTION) != "activity"
            or transport_by_id.get(USAGE_ACTION) != "usage"
            or transport_by_id.get(JOBS_ACTION) != "jobs"
            or transport_by_id.get(ENABLE_JOB_ACTION) != "job_action"
            or transport_by_id.get(DISABLE_JOB_ACTION) != "job_action"
            or transport_by_id.get(RUN_JOB_ACTION) != "job_action"
            or transport_by_id.get(SESSIONS_ACTION) != "sessions"
            or transport_by_id.get(SELECT_SESSION_ACTION) != "choice"
            or transport_by_id.get(NEW_SESSION_ACTION) != "form"
            or transport_by_id.get(RESUME_SESSION_ACTION) != "choice"
            or transport_by_id.get(PROFILES_ACTION) != "profiles"
            or transport_by_id.get(SELECT_PROFILE_ACTION) != "choice"
            or transport_by_id.get(SKILLS_ACTION) != "skills"
            or transport_by_id.get(SELECT_SKILL_ACTION) != "choice"
            or transport_by_id.get(ENABLE_SKILL_ACTION) != "choice"
            or transport_by_id.get(DISABLE_SKILL_ACTION) != "choice"
            or transport_by_id.get(TOOLS_ACTION) != "tools"
            or transport_by_id.get(SELECT_TOOL_ACTION) != "choice"
            or transport_by_id.get(ENABLE_TOOL_ACTION) != "choice"
            or transport_by_id.get(DISABLE_TOOL_ACTION) != "choice"
            or transport_by_id.get(MCP_ACTION) != "mcp"
            or transport_by_id.get(SELECT_MCP_ACTION) != "choice"
            or transport_by_id.get(ENABLE_MCP_ACTION) != "choice"
            or transport_by_id.get(DISABLE_MCP_ACTION) != "choice"
            or set(argv_by_id) != {CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION,
                                   CHOOSE_ACTION, FAVORITE_ACTION, ACTIVITY_ACTION,
                                   USAGE_ACTION, JOBS_ACTION, ENABLE_JOB_ACTION,
                                   DISABLE_JOB_ACTION, RUN_JOB_ACTION,
                                   SESSIONS_ACTION, SELECT_SESSION_ACTION,
                                   NEW_SESSION_ACTION, RESUME_SESSION_ACTION,
                                   PROFILES_ACTION, SELECT_PROFILE_ACTION,
                                   SKILLS_ACTION, SELECT_SKILL_ACTION,
                                   ENABLE_SKILL_ACTION, DISABLE_SKILL_ACTION,
                                   TOOLS_ACTION, SELECT_TOOL_ACTION,
                                   ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION,
                                   MCP_ACTION, SELECT_MCP_ACTION,
                                   ENABLE_MCP_ACTION, DISABLE_MCP_ACTION}):
        raise ValueError("Hermes command manifest does not match the allowlisted adapter actions.")
    return tuple(actions), argv_by_id, transport_by_id


ACTIONS, ACTION_ARGV, ACTION_TRANSPORT = _load_manifest()
ACTION_IDS = frozenset(ACTION_ARGV)
STATE_FIELDS = (
    StateField("hermes_version", "Hermes version"),
    StateField("hermes_terminal_status", "Terminal integration", (
        ("*ready", "success"), ("No supported terminal*", "warning"),
        ("Unavailable", "muted"),
    )),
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
    StateField("hermes_jobs_scheduler", "Scheduler status", (
        ("Running", "success"), ("Stale", "warning"), ("Stopped", "muted"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_jobs_overview", "Scheduled jobs overview", (
        ("No scheduled jobs", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_jobs_list", "Scheduled jobs", (
        ("No scheduled jobs", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_jobs_next", "Next execution", (
        ("None scheduled", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_jobs_last", "Last execution", (
        ("No executions recorded", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_jobs_errors", "Errors", (
        ("No errors", "success"), ("Unavailable", "muted"),
    )),
    StateField("hermes_jobs_history", "Execution history", (
        ("No executions recorded", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_sessions_overview", "Sessions overview", (
        ("No sessions recorded", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_sessions_list", "Recent sessions (newest first)", (
        ("No sessions recorded", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_sessions_active", "Currently active session(s)", (
        ("No active sessions", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_sessions_selected", "Selected session (inspection only)", (
        ("None selected", "muted"), ("Selected session unavailable", "warning"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_sessions_selected_state", "Selected session state", (
        ("Active —*", "info"), ("Inactive —*", "muted"), ("Completed —*", "muted"),
        ("Unknown —*", "warning"), ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_sessions_selected_activity", "Selected last activity", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_model", "Selected model / provider", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_input_tokens", "Selected: input tokens", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_output_tokens", "Selected: output tokens", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_cached_tokens", "Selected: cached tokens", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_cost_estimated", "Selected: cost (estimated)", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_cost_actual", "Selected: cost (actual)", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_context_used", "Selected: context used", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_context_limit", "Selected: context limit", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_context_percent", "Selected: context utilization", (
        ("[0-7]*%", "info"), ("[89]*%", "warning"), ("100%", "danger"),
        ("Unavailable", "muted"), ("None selected", "muted"),
    ), progress=True),
    StateField("hermes_sessions_selected_compressions", "Selected: compressions", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_profile", "Selected session profile", (
        ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_sessions_selected_project", "Selected session project", (
        ("No project", "muted"), ("Unavailable", "muted"), ("None selected", "muted"),
    )),
    StateField("hermes_profiles_overview", "Profiles overview", (
        ("No profiles found", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_profiles_current", "Current profile", (
        ("Unavailable", "muted"),
    )),
    StateField("hermes_profiles_current_model", "Current profile model / provider", (
        ("Unavailable", "muted"), ("Not set · Not set", "muted"),
    )),
    StateField("hermes_profiles_list", "Available profiles", (
        ("No profiles found", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_profiles_selected", "Selected profile (inspection only)", (
        ("None selected", "muted"), ("Selected profile is no longer available", "warning"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_profiles_selected_status", "Selected profile status", (
        ("Same as current profile", "info"),
        ("Different from current profile*", "warning"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_skills_overview", "Skills overview", (
        ("No installed skills*", "muted"), ("*Unknown*", "warning"),
        ("Unavailable", "muted"), ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_skills_list", "Installed skills", (
        ("No installed skills", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_skills_scope", "Skills target and scope", (
        ("Unavailable", "muted"), ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_skills_selected", "Selected skill (inspection only)", (
        ("None selected", "muted"), ("Selected skill is no longer available", "warning"),
        ("Unavailable", "muted"), ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_skills_selected_status", "Selected skill status", (
        ("Enabled", "success"), ("Disabled", "muted"), ("Unknown", "warning"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_skills_selected_category", "Selected skill category", (
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_skills_selected_source", "Selected skill source", (
        ("local", "muted"), ("builtin", "muted"), ("hub:*", "info"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_skills_selected_description", "Selected skill description", (
        ("No description", "muted"), ("None selected", "muted"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_tools_overview", "Tools overview", (
        ("No toolsets reported*", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_tools_list", "Available toolsets", (
        ("No toolsets reported", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_tools_scope", "Tools target and scope", (
        ("Unavailable", "muted"), ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_tools_selected", "Selected toolset (inspection only)", (
        ("None selected", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_tools_selected_status", "Selected toolset status", (
        ("Enabled", "success"), ("Disabled", "muted"), ("None selected", "muted"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_tools_selected_kind", "Selected toolset kind", (
        ("Built-in", "info"), ("Plugin", "info"), ("None selected", "muted"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_tools_selected_description", "Selected toolset description", (
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_tools_selected_dependencies", "Selected toolset dependencies", (
        ("Not evaluated*", "warning"), ("None selected", "muted"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_mcp_overview", "MCP servers overview", (
        ("No MCP servers configured*", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_mcp_list", "Configured MCP servers", (
        ("No MCP servers configured", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_mcp_scope", "MCP target and scope", (
        ("Unavailable", "muted"), ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_mcp_selected", "Selected MCP server (inspection only)", (
        ("None selected", "muted"), ("Unavailable", "muted"),
        ("Loading...", "muted"), ("Not loaded", "muted"),
    )),
    StateField("hermes_mcp_selected_transport", "Selected MCP transport", (
        ("HTTP", "info"), ("stdio", "info"), ("Unknown", "warning"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_mcp_selected_status", "Selected MCP configured state", (
        ("Enabled", "success"), ("Disabled", "muted"), ("None selected", "muted"),
        ("Unavailable", "muted"),
    )),
    StateField("hermes_mcp_selected_connection", "Selected MCP connection", (
        ("Not probed", "muted"), ("Not running (disabled)", "muted"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_mcp_selected_runtime", "Selected MCP runtime status", (
        ("Unknown (not probed)", "warning"), ("Not running (disabled)", "muted"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
    StateField("hermes_mcp_selected_tools", "Selected MCP tools filter", (
        ("All tools*", "muted"), ("Included:*", "info"), ("Excluded:*", "info"),
        ("None selected", "muted"), ("Unavailable", "muted"),
    )),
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


_MODEL_CONFIG_KEYS = ("default", "provider", "base_url", "api_mode")


def _model_field_state(mapping: dict, names: tuple[str, ...]) -> dict:
    for name in names:
        if name in mapping:
            raw = mapping[name]
            if raw is None:
                return {"present": True, "kind": "null", "value": None}
            if isinstance(raw, str):
                if raw == "":
                    return {"present": True, "kind": "empty", "value": ""}
                return {"present": True, "kind": "set", "value": raw}
            return {"present": True, "kind": "unsupported", "value": None}
    return {"present": False, "kind": "missing", "value": None}


def _extract_model_config(value) -> dict:
    """Read only whitelisted model routing fields plus exact presence/kind."""
    if isinstance(value, str):
        fields = {key: {"present": False, "kind": "missing", "value": None}
                  for key in _MODEL_CONFIG_KEYS}
        if value:
            fields["default"] = {"present": True, "kind": "set", "value": value}
        return {
            "default": _clean_text(value, MAX_MODEL_TEXT) if value else None,
            "provider": None, "base_url": None, "api_mode": None,
            "has_credentials": False, "has_url_credentials": False,
            "shape": "scalar", "legacy_default": False, "fields": fields,
        }
    if not isinstance(value, dict):
        fields = {key: {"present": False, "kind": "missing", "value": None}
                  for key in _MODEL_CONFIG_KEYS}
        return {
            "default": None, "provider": None, "base_url": None, "api_mode": None,
            "has_credentials": False, "has_url_credentials": False,
            "shape": "invalid", "legacy_default": False, "fields": fields,
        }
    fields = {
        "default": _model_field_state(value, ("default", "model")),
        "provider": _model_field_state(value, ("provider",)),
        "base_url": _model_field_state(value, ("base_url",)),
        "api_mode": _model_field_state(value, ("api_mode",)),
    }
    legacy_default = "model" in value and "default" not in value

    def text_of(key: str, limit: int):
        state = fields[key]
        if state["kind"] == "set":
            return _clean_text(state["value"], limit)
        return None

    base_state = fields["base_url"]
    base_url = None
    if base_state["kind"] == "set":
        base_url = base_state["value"].strip() or None
    api_mode = None
    if fields["api_mode"]["kind"] == "set":
        api_mode = fields["api_mode"]["value"].strip() or None
    has_credentials = any(isinstance(value.get(key), str) and value.get(key).strip()
                          for key in ("api_key", "key_env", "api_key_env"))
    has_url_credentials = bool(base_url and "@" in base_url)
    return {
        "default": text_of("default", MAX_MODEL_TEXT),
        "provider": text_of("provider", 80),
        "base_url": base_url,
        "api_mode": api_mode,
        "has_credentials": has_credentials,
        "has_url_credentials": has_url_credentials,
        "shape": "dict", "legacy_default": legacy_default, "fields": fields,
    }


def _model_fields_signature(fields: dict) -> tuple:
    return tuple((key, fields[key]["kind"], fields[key]["value"])
                 for key in _MODEL_CONFIG_KEYS)


def _model_config_signature(config: dict) -> tuple:
    return _model_fields_signature(config["fields"])


def _model_field_equal(left: dict, right: dict) -> bool:
    return left["kind"] == right["kind"] and left["value"] == right["value"]


def _field_restorable(field: dict) -> bool:
    kind = field["kind"]
    if kind in {"missing", "null", "empty"}:
        return True
    if kind != "set" or not isinstance(field["value"], str):
        return False
    value = field["value"]
    if len(value) > 500:
        return False
    return all(ch.isprintable() and not ch.isspace() for ch in value)


def _model_change_restorable(config: dict, provider_changed: bool,
                             default_changed: bool) -> tuple[bool, str]:
    if config["shape"] != "dict":
        return False, "model configuration is not a supported object and cannot be restored safely"
    if config["legacy_default"]:
        return False, "legacy model configuration cannot be restored safely"
    fields = config["fields"]
    required = []
    if provider_changed:
        required.extend(("provider", "base_url", "api_mode"))
    if default_changed:
        required.append("default")
    for key in required:
        field = fields[key]
        if not _field_restorable(field):
            return False, f"model.{key} cannot be restored safely"
        if key == "base_url" and field["kind"] == "set" and "@" in field["value"]:
            return False, "model.base_url contains credentials and cannot be restored safely"
    return True, ""

def _synchronized_adapter_call(method):
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._state_lock:
            return method(self, *args, **kwargs)
    return wrapper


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
                 usage_ttl: float = USAGE_CACHE_SECONDS,
                 auto_refresh_jobs: bool = True,
                 jobs_ttl: float = JOBS_CACHE_SECONDS,
                 job_command_timeout: float = JOBS_ACTION_TIMEOUT,
                 job_run_timeout: float = JOBS_RUN_TIMEOUT,
                 auto_refresh_sessions: bool = True,
                 sessions_ttl: float = SESSIONS_CACHE_SECONDS,
                 auto_refresh_profiles: bool = True,
                 profiles_ttl: float = PROFILES_CACHE_SECONDS,
                 auto_refresh_skills: bool = True,
                 skills_ttl: float = RESOURCE_CACHE_SECONDS,
                 auto_refresh_tools: bool = True,
                 tools_ttl: float = RESOURCE_CACHE_SECONDS,
                 auto_refresh_mcp: bool = True,
                 mcp_ttl: float = RESOURCE_CACHE_SECONDS,
                 resource_command_timeout: float = RESOURCE_COMMAND_TIMEOUT,
                 terminal: str | Path | None = None,
                 terminal_kind: str | None = None):
        self.hermes_home = Path(hermes_home) if hermes_home is not None else None
        self._state_lock = threading.RLock()
        self.binary = str(binary) if binary is not None else None
        self.terminal = str(terminal) if terminal is not None else None
        self.terminal_kind = terminal_kind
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
        self.auto_refresh_jobs = bool(auto_refresh_jobs)
        self.jobs_ttl = max(0.0, float(jobs_ttl))
        self.job_command_timeout = max(0.01, float(job_command_timeout))
        self.job_run_timeout = max(0.01, float(job_run_timeout))
        self.auto_refresh_sessions = bool(auto_refresh_sessions)
        self.sessions_ttl = max(0.0, float(sessions_ttl))
        self.auto_refresh_profiles = bool(auto_refresh_profiles)
        self.profiles_ttl = max(0.0, float(profiles_ttl))
        self.auto_refresh_skills = bool(auto_refresh_skills)
        self.skills_ttl = max(0.0, float(skills_ttl))
        self.auto_refresh_tools = bool(auto_refresh_tools)
        self.tools_ttl = max(0.0, float(tools_ttl))
        self.auto_refresh_mcp = bool(auto_refresh_mcp)
        self.mcp_ttl = max(0.0, float(mcp_ttl))
        self.resource_command_timeout = max(0.01, float(resource_command_timeout))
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
        self._sessions_lock = threading.Lock()
        self._sessions_thread = None
        self._sessions_loading = False
        self._sessions_loaded = False
        self._sessions_checked = float("-inf")
        self._sessions_values = {}
        self._sessions_catalog = ()
        self._sessions_available = False
        self._sessions_total = 0
        self._sessions_truncated = 0
        self._sessions_active_state = "unavailable"
        self._sessions_active_ids = set()
        self._selected_session_id = None
        self._sessions_selected_row = None
        self._profiles_lock = threading.Lock()
        self._profiles_thread = None
        self._profiles_loading = False
        self._profiles_loaded = False
        self._profiles_checked = float("-inf")
        self._profiles_values = {}
        self._profiles_catalog = ()
        self._profiles_available = False
        self._profiles_current = None
        self._profiles_total = 0
        self._profiles_truncated = 0
        self._selected_profile_name = None
        self._skills_lock = threading.Lock()
        self._skills_thread = None
        self._skills_loading = False
        self._skills_loaded = False
        self._skills_checked = float("-inf")
        self._skills_values = {}
        self._skills_catalog = ()
        self._skills_available = False
        self._skills_truncated = False
        self._skills_disabled_state = "unavailable"
        self._selected_skill_name = None
        self._tools_lock = threading.Lock()
        self._tools_thread = None
        self._tools_loading = False
        self._tools_loaded = False
        self._tools_checked = float("-inf")
        self._tools_values = {}
        self._tools_catalog = ()
        self._tools_available = False
        self._tools_truncated = False
        self._selected_tool_name = None
        self._mcp_lock = threading.Lock()
        self._mcp_thread = None
        self._mcp_loading = False
        self._mcp_loaded = False
        self._mcp_checked = float("-inf")
        self._mcp_values = {}
        self._mcp_catalog = ()
        self._mcp_available = False
        self._mcp_truncated = False
        self._selected_mcp_name = None
        self._resource_action_lock = threading.Lock()
        self._resource_action_thread = None
        self._resource_action_running = False
        self._jobs_lock = threading.Lock()
        self._jobs_thread = None
        self._jobs_loading = False
        self._jobs_loaded = False
        self._jobs_checked = float("-inf")
        self._jobs_values = {}
        self._jobs_catalog = ()
        self._jobs_available = False
        self._jobs_total = 0
        self._jobs_truncated = 0
        self._jobs_invalid = 0
        self._job_action_lock = threading.Lock()
        self._job_action_thread = None
        self._job_action_running = False
        self._version = None
        self._version_binary = None
        self._version_checked = float("-inf")
        self._version_lock = threading.Lock()
        self._version_loading = False
        self._version_thread = None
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
        self._model_probe_threads = ()
        self._notice_lock = threading.Lock()
        self._notice_revision = 0
        self._notice_token = 0
        self._launch_lock = threading.Lock()
        self._launch_threads = []
        self._terminal_processes = []
        self._resumed_processes = {}
        self._pending_resumes = set()
        self._pending_title_launches = set()
        self._named_processes = {}

    def wait_for_background_workers(self, timeout: float = 10.0) -> bool:
        """Join every background worker and launch thread before shutdown/tests.

        No sleeps are used: joins run with the remaining deadline and new
        threads spawned by workers are collected until none remain alive.
        Returns False if a worker is still alive at the deadline.
        """
        deadline = time.monotonic() + max(0.0, float(timeout))
        current = threading.current_thread()
        while True:
            alive: dict[int, threading.Thread] = {}
            for value in list(self.__dict__.values()):
                candidates = value if isinstance(value, (list, tuple, set)) else (value,)
                for item in candidates:
                    if isinstance(item, threading.Thread) and item is not current \
                            and item.is_alive():
                        alive[id(item)] = item
            if not alive:
                return True
            now = time.monotonic()
            if now >= deadline:
                return False
            remaining = deadline - now
            for thread in list(alive.values()):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                thread.join(remaining)
                if not thread.is_alive():
                    continue

    def catalog(self) -> Catalog:
        return Catalog(ADAPTER_ID, ACTIONS, STATE_FIELDS, taxonomy=HERMES_TAXONOMY)

    # ── transient notice sequencing (race-free background completion) ────

    def _begin_notice(self, pending: str | None = None) -> int:
        """Start a new notice sequence; optionally publish its pending text first."""
        with self._notice_lock:
            self._notice_token += 1
            token = self._notice_token
            if pending is not None:
                self._notice = pending
                self._notice_revision += 1
            return token

    def _publish_notice(self, notice: str, token: int | None = None) -> bool:
        """Publish a completion only if no newer notice sequence superseded it."""
        with self._notice_lock:
            if token is not None and token != self._notice_token:
                return False
            self._notice = notice
            self._notice_revision += 1
            return True

    def _notice_snapshot(self) -> tuple[str | None, int]:
        with self._notice_lock:
            return self._notice, self._notice_revision

    # ── local discovery ──────────────────────────────────────────────────

    def _home(self) -> Path:
        if self.hermes_home is not None:
            return self.hermes_home
        configured = os.environ.get("HERMES_HOME")
        return Path(configured) if configured else Path.home() / ".hermes"

    def _resolve_binary(self) -> str | None:
        if self.binary is not None:
            candidate = os.path.abspath(os.path.expanduser(self.binary))
            return candidate if self._usable_binary(candidate) else None
        candidate = os.environ.get("HERMES_BIN") or shutil.which("hermes")
        if not candidate:
            return None
        resolved = os.path.abspath(os.path.expanduser(candidate))
        return resolved if self._usable_binary(resolved) else None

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
        return _validated_state_db(self._home())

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
                             announce: bool = False, pending_message: str | None = None) -> bool:
        with self._usage_lock:
            if self._usage_loading:
                return False
            now = time.monotonic()
            if not force and self._usage_loaded and now - self._usage_checked < self.usage_ttl:
                return False
            self._usage_loading = True
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(target=self._usage_worker, args=(database, token),
                                      name="menumenu-hermes-usage", daemon=True)
            self._usage_thread = thread
        thread.start()
        return True

    def _usage_worker(self, database: Path, notice_token: int | None = None) -> None:
        try:
            values = _read_usage_database(database)
        except Exception:
            values = {key: "Unavailable" for key in USAGE_STATE_IDS}
        with self._usage_lock:
            self._usage_values = values
            self._usage_loaded = True
            self._usage_checked = time.monotonic()
            self._usage_loading = False
        if notice_token is not None:
            available = any(value not in {"Unavailable", "Loading...", "Not loaded"}
                            for value in values.values())
            self._publish_notice("Usage and context refreshed." if available
                                 else "Usage and context unavailable.", notice_token)
        self._checked = float("-inf")

    # ── background sessions/profile inspection (read-only, off Tk thread) ──

    @staticmethod
    def _selected_session_display(row: dict | None, active_state: str,
                                  active_ids: set[str]) -> dict[str, str]:
        selected_ids = [key for key in SESSIONS_STATE_IDS
                        if key.startswith("hermes_sessions_selected")]
        if row is None:
            return {key: "None selected" for key in selected_ids}
        display = {key: "Unavailable" for key in selected_ids}
        if row["completed"]:
            state, state_text = "Completed", "Completed — ended"
        elif active_state != "ok":
            state, state_text = "Unknown", "Unknown — active status unavailable"
        elif row["id"] in active_ids:
            state, state_text = "Active", "Active — currently active"
        else:
            state, state_text = "Inactive", "Inactive — not currently active"
        started_text = _format_epoch_local(row["started"]) or "Unavailable"
        activity = (_format_epoch_local(row["last_activity"])
                    if row["last_activity"] is not None else None)
        display["hermes_sessions_selected"] = _clean_text(
            f"ref {row['ref']} · {row['source']} · started {started_text}",
            MAX_SESSION_TEXT) or f"ref {row['ref']}"
        display["hermes_sessions_selected_state"] = state_text
        display["hermes_sessions_selected_activity"] = (
            f"Last activity {activity}" if activity else "Unavailable")
        display["hermes_sessions_selected_model"] = _clean_text(
            f"{row['model']} · {row['provider']}", 100) or "Unavailable"
        if row["input_tokens"] is not None:
            display["hermes_sessions_selected_input_tokens"] = f"{row['input_tokens']:,}"
        if row["output_tokens"] is not None:
            display["hermes_sessions_selected_output_tokens"] = f"{row['output_tokens']:,}"
        if row["cached_tokens"] is not None:
            display["hermes_sessions_selected_cached_tokens"] = f"{row['cached_tokens']:,}"
        display["hermes_sessions_selected_cost_estimated"] = row["cost_estimated"]
        display["hermes_sessions_selected_cost_actual"] = row["cost_actual"]
        if row["context_used"] is not None:
            display["hermes_sessions_selected_context_used"] = f"{row['context_used']:,} tokens"
        if row["context_limit"] is not None:
            display["hermes_sessions_selected_context_limit"] = f"{row['context_limit']:,} tokens"
        if row["context_percent"] is not None:
            display["hermes_sessions_selected_context_percent"] = f"{row['context_percent']}%"
        if row["compressions"] is not None:
            display["hermes_sessions_selected_compressions"] = row["compressions"]
        display["hermes_sessions_selected_profile"] = _clean_text(
            row.get("profile"), 64) or "Unavailable"
        display["hermes_sessions_selected_project"] = _clean_text(
            row.get("project"), 80) or "Unavailable"
        return display

    def _sessions_display_values(self, available: bool) -> dict[str, str]:
        if not available:
            return {key: "Unavailable" for key in SESSIONS_STATE_IDS}
        with self._sessions_lock:
            loaded, loading = self._sessions_loaded, self._sessions_loading
            if not loaded:
                state = "Loading..." if loading else "Not loaded"
                return {key: state for key in SESSIONS_STATE_IDS}
            values = {key: self._sessions_values.get(key, "Unavailable")
                      for key in SESSIONS_STATE_IDS}
            selected_id = self._selected_session_id
            selected_row = self._sessions_selected_row
            active_state = self._sessions_active_state
            active_ids = set(self._sessions_active_ids)
            catalog = self._sessions_catalog
        if selected_id and (selected_row is None or selected_row.get("id") != selected_id):
            selected_row = next((row for row in catalog if row.get("id") == selected_id), None)
        if selected_id and selected_row is None:
            values["hermes_sessions_selected"] = "Selected session unavailable"
            values["hermes_sessions_selected_state"] = "Unavailable"
            values["hermes_sessions_selected_activity"] = "Unavailable"
            values["hermes_sessions_selected_model"] = "Unavailable"
            for key in SESSIONS_STATE_IDS:
                if key.startswith("hermes_sessions_selected") and key not in {
                        "hermes_sessions_selected", "hermes_sessions_selected_state",
                        "hermes_sessions_selected_activity", "hermes_sessions_selected_model"}:
                    values[key] = "Unavailable"
        else:
            values.update(self._selected_session_display(selected_row, active_state, active_ids))
        return values

    def _start_sessions_refresh(self, database: Path, *, force: bool = False,
                                announce: bool = False,
                                pending_message: str | None = None) -> bool:
        with self._sessions_lock:
            if self._sessions_loading:
                return False
            now = time.monotonic()
            if not force and self._sessions_loaded and now - self._sessions_checked < self.sessions_ttl:
                return False
            self._sessions_loading = True
            selected_id = self._selected_session_id
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(
                target=self._sessions_worker, args=(database, selected_id, token),
                name="menumenu-hermes-sessions", daemon=True)
            self._sessions_thread = thread
        thread.start()
        return True

    def _sessions_worker(self, database: Path, selected_id: str | None,
                         notice_token: int | None = None) -> None:
        try:
            state = _read_sessions_store(database, selected_id)
        except Exception:
            state = {"values": {key: "Unavailable" for key in SESSIONS_STATE_IDS},
                     "sessions": (), "selected": None, "available": False,
                     "total": 0, "truncated": 0}
        with self._sessions_lock:
            self._sessions_values = {key: state["values"].get(key, "Unavailable")
                                     for key in SESSIONS_STATE_IDS}
            self._sessions_catalog = state.get("sessions", ())
            self._sessions_available = bool(state.get("available"))
            self._sessions_total = int(state.get("total", 0) or 0)
            self._sessions_truncated = int(state.get("truncated", 0) or 0)
            self._sessions_active_state = state.get("active_state", "unavailable")
            self._sessions_active_ids = set(state.get("active_ids", ()))
            self._sessions_loaded = True
            self._sessions_loading = False
            self._sessions_checked = time.monotonic()
            current_selected = self._selected_session_id
            if current_selected == selected_id:
                self._sessions_selected_row = state.get("selected")
            elif current_selected:
                self._sessions_selected_row = next(
                    (row for row in self._sessions_catalog if row.get("id") == current_selected),
                    None)
            else:
                self._sessions_selected_row = None
            available = self._sessions_available
        if notice_token is not None:
            self._publish_notice("Sessions refreshed." if available
                                 else "Session data unavailable.", notice_token)
        self._checked = float("-inf")

    def _profiles_display_values(self, available: bool) -> dict[str, str]:
        if not available:
            return {key: "Unavailable" for key in PROFILES_STATE_IDS}
        with self._profiles_lock:
            loaded, loading = self._profiles_loaded, self._profiles_loading
            if not loaded:
                state = "Loading..." if loading else "Not loaded"
                return {key: state for key in PROFILES_STATE_IDS}
            values = {key: self._profiles_values.get(key, "Unavailable")
                      for key in PROFILES_STATE_IDS}
            profiles = self._profiles_catalog
            current = self._profiles_current
            selected = self._selected_profile_name
        if not selected:
            values["hermes_profiles_selected"] = "None selected"
            values["hermes_profiles_selected_status"] = "None selected"
        else:
            record = next((item for item in profiles if item["name"] == selected), None)
            if record is None:
                values["hermes_profiles_selected"] = "Selected profile is no longer available"
                values["hermes_profiles_selected_status"] = "Unavailable"
            else:
                values["hermes_profiles_selected"] = _clean_text(
                    f"{record['name']} · model {record['model']} · provider {record['provider']}",
                    MAX_PROFILES_TEXT) or record["name"]
                values["hermes_profiles_selected_status"] = (
                    "Same as current profile" if record["name"] == current
                    else "Different from current profile — environment unchanged")
        return values

    def _start_profiles_refresh(self, *, force: bool = False, announce: bool = False,
                                pending_message: str | None = None) -> bool:
        with self._profiles_lock:
            if self._profiles_loading:
                return False
            now = time.monotonic()
            if not force and self._profiles_loaded and now - self._profiles_checked < self.profiles_ttl:
                return False
            self._profiles_loading = True
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(target=self._profiles_worker, args=(token,),
                                      name="menumenu-hermes-profiles", daemon=True)
            self._profiles_thread = thread
        thread.start()
        return True

    def _profiles_worker(self, notice_token: int | None = None) -> None:
        try:
            state = _read_profiles_store(self._home())
        except Exception:
            state = {"values": {key: "Unavailable" for key in PROFILES_STATE_IDS},
                     "profiles": (), "current": None, "available": False,
                     "total": 0, "truncated": 0}
        with self._profiles_lock:
            self._profiles_values = {key: state["values"].get(key, "Unavailable")
                                     for key in PROFILES_STATE_IDS}
            self._profiles_catalog = state.get("profiles", ())
            self._profiles_current = state.get("current")
            self._profiles_available = bool(state.get("available"))
            self._profiles_total = int(state.get("total", 0) or 0)
            self._profiles_truncated = int(state.get("truncated", 0) or 0)
            self._profiles_loaded = True
            self._profiles_loading = False
            self._profiles_checked = time.monotonic()
            available = self._profiles_available
        if notice_token is not None:
            self._publish_notice("Profiles refreshed." if available
                                 else "Profile data unavailable.", notice_token)
        self._checked = float("-inf")

    def _session_inventory(self) -> ChoiceInventory:
        with self._sessions_lock:
            if not self._sessions_loaded or not self._sessions_available:
                return ChoiceInventory((), False, False)
            loading = self._sessions_loading
            catalog = tuple(self._sessions_catalog)
            total = self._sessions_total
            truncated_rows = self._sessions_truncated
            active_state = self._sessions_active_state
            active_ids = set(self._sessions_active_ids)
        choices = []
        for row in catalog[:MAX_SESSION_CHOICES]:
            state = self._session_row_state(row, active_state, active_ids)
            profile = row.get("profile") or "Unavailable"
            label = _clean_text(
                f"ref {row['ref']} · {row['model']} · {profile} · {state}", 80) \
                or f"ref {row['ref']}"
            group = _clean_text(f"{profile} · {state}", 40) or "Session"
            started = _format_epoch_local(row["started"]) or "Unavailable"
            last = (_format_epoch_local(row["last_activity"])
                    if row["last_activity"] is not None else "Unavailable")
            detail = _clean_text(
                f"Profile {profile} · project {row.get('project', 'Unavailable')} · "
                f"source {row['source']} · provider {row['provider']} · started {started} "
                f"· last activity {last}. Selecting only inspects this session; it is not "
                "resumed and the active session is unchanged.", 200) or ""
            choices.append(Choice(row["ref"], label, detail, group))
        hidden = max(0, total - len(choices))
        truncated_choices = bool(hidden or len(catalog) > MAX_SESSION_CHOICES)
        if truncated_choices:
            label = _clean_text(
                f"{hidden} older sessions not listed (limit {MAX_SESSION_ROWS})"
                if hidden else "More sessions exist beyond the limit", 80) or "More sessions"
            detail = _clean_text(
                f"{hidden} older sessions were not inspected; use Hermes CLI for older "
                f"history. Total stored sessions: {total}.", 200) or ""
            choices.append(Choice("__truncated__", label, detail, ""))
        complete = not (loading or truncated_choices or truncated_rows
                        or total > len(catalog))
        return ChoiceInventory(tuple(choices), not loading, complete)

    def _session_choices(self) -> tuple[Choice, ...]:
        return self._session_inventory().choices

    def _profile_inventory(self) -> ChoiceInventory:
        with self._profiles_lock:
            if not self._profiles_loaded or not self._profiles_available:
                return ChoiceInventory((), False, False)
            loading = self._profiles_loading
            profiles = tuple(self._profiles_catalog)
            current = self._profiles_current
            total = self._profiles_total
            truncated = self._profiles_truncated
        choices = []
        for record in profiles[:MAX_PROFILE_CHOICES]:
            is_current = record["name"] == current
            label = _clean_text(
                f"{record['name']}{' (current)' if is_current else ''} · "
                f"{record['model']} · {record['provider']}", 80) or record["name"]
            group = "Current" if is_current else "Available"
            detail = ("Current Hermes profile. Selecting only inspects it; nothing is "
                      "changed." if is_current else
                      "Other Hermes profile. Selecting only inspects it; the running "
                      "environment and active_profile are not changed.")
            choices.append(Choice(record["name"], label, detail, group))
        hidden = max(0, total - len(choices))
        truncated_choices = bool(hidden or truncated or len(profiles) > MAX_PROFILE_CHOICES)
        if truncated_choices:
            label = _clean_text(
                f"{hidden + truncated} profiles not listed (limit {MAX_PROFILE_ROWS})"
                if hidden + truncated else "More profiles exist beyond the limit", 80) \
                or "More profiles"
            detail = _clean_text(
                "Additional profiles were not inspected; use Hermes CLI for the full list. "
                f"Total discovered profiles: {total + truncated}.", 200) or ""
            choices.append(Choice("__truncated__", label, detail, ""))
        complete = not (loading or truncated_choices or hidden or truncated
                        or len(profiles) > MAX_PROFILE_CHOICES)
        return ChoiceInventory(tuple(choices), not loading, complete)

    def _profile_choices(self) -> tuple[Choice, ...]:
        return self._profile_inventory().choices

    def _invoke_session_selection(self, choice_id: str) -> Result:
        if not isinstance(choice_id, str) or not SESSION_REF_PATTERN.fullmatch(choice_id):
            return Result(False, "Invalid session selection.")
        with self._sessions_lock:
            if not self._sessions_loaded:
                return Result(False, "Sessions are still loading; try again.")
            if not self._sessions_available:
                return Result(False, "Session data is unavailable.")
            row = next((item for item in self._sessions_catalog
                        if item["ref"] == choice_id), None)
            if row is None:
                return Result(False, "Session is no longer in the recent list.")
            self._selected_session_id = row["id"]
            self._sessions_selected_row = row
        self._checked = float("-inf")
        return Result(True, _message(
            f"Inspecting session ref {choice_id}; it was not resumed and the active session "
            "was not changed."))

    def _invoke_profile_selection(self, choice_id: str) -> Result:
        if not isinstance(choice_id, str) or not PROFILE_NAME_PATTERN.fullmatch(choice_id):
            return Result(False, "Invalid profile selection.")
        with self._profiles_lock:
            if not self._profiles_loaded:
                return Result(False, "Profiles are still loading; try again.")
            if not self._profiles_available:
                return Result(False, "Profile data is unavailable.")
            record = next((item for item in self._profiles_catalog
                           if item["name"] == choice_id), None)
            if record is None:
                return Result(False, "Profile is no longer available.")
            self._selected_profile_name = record["name"]
        self._checked = float("-inf")
        return Result(True, _message(
            f"Inspecting profile {choice_id}; the running Hermes environment was not changed."))

    @staticmethod
    def _session_row_state(row: dict, active_state: str, active_ids: set[str]) -> str:
        if row.get("completed"):
            return "Completed"
        if active_state != "ok":
            return "Unknown"
        if row.get("id") in active_ids:
            return "Active"
        return "Inactive"

    def _resumable_session_count(self) -> int:
        with self._sessions_lock:
            if not self._sessions_loaded or not self._sessions_available:
                return 0
            catalog = self._sessions_catalog
            active_state = self._sessions_active_state
            active_ids = set(self._sessions_active_ids)
        if active_state != "ok":
            return 0
        count = 0
        for row in catalog:
            state = self._session_row_state(row, active_state, active_ids)
            if state in {"Inactive", "Completed"} and row.get("id") not in active_ids:
                count += 1
        return count

    # ── guarded terminal launch / project form (HERMES-008A) ──────────────

    _TERMINAL_LABELS = {
        "xfce4-terminal": "XFCE Terminal ready",
        "gnome-terminal": "GNOME Terminal ready",
        "konsole": "Konsole ready",
        "xterm": "XTerm ready",
    }

    @staticmethod
    def _terminal_kind_for(path: str) -> str | None:
        name = Path(path).name.lower()
        if "xfce4-terminal" in name or "xfce-terminal" in name:
            return "xfce4-terminal"
        if "gnome-terminal" in name:
            return "gnome-terminal"
        if "konsole" in name:
            return "konsole"
        if name == "xterm" or name.startswith("xterm"):
            return "xterm"
        return None

    def _resolve_terminal_info(self) -> tuple[str, str] | None:
        if self.terminal is not None:
            candidate = os.path.abspath(os.path.expanduser(self.terminal))
            if not self._usable_binary(candidate):
                return None
            kind = self.terminal_kind or self._terminal_kind_for(candidate) or "xfce4-terminal"
            if kind not in self._TERMINAL_LABELS:
                return None
            return candidate, kind
        for name in ("xfce4-terminal", "gnome-terminal", "konsole", "xterm"):
            candidate = shutil.which(name)
            if not candidate:
                continue
            path = os.path.abspath(candidate)
            if not self._usable_binary(path):
                continue
            kind = self._terminal_kind_for(path)
            if kind in self._TERMINAL_LABELS:
                return path, kind
        return None

    def _terminal_status_value(self) -> str:
        info = self._resolve_terminal_info()
        if info is None:
            return "No supported terminal found"
        return self._TERMINAL_LABELS[info[1]]

    @staticmethod
    def _terminal_argv(terminal: str, kind: str, workdir: str, title: str,
                       command: list[str]) -> list[str]:
        if kind == "xfce4-terminal":
            return [terminal, "--disable-server", f"--working-directory={workdir}",
                    f"--title={title}", "--execute", *command]
        if kind == "gnome-terminal":
            return [terminal, f"--working-directory={workdir}", f"--title={title}",
                    "--", *command]
        if kind == "konsole":
            return [terminal, "--workdir", workdir, "--new-tab", "--", *command]
        if kind == "xterm":
            return [terminal, "-T", title, "-e", *command]
        raise ValueError("Unsupported terminal.")

    def _profile_home_for(self, profile: str) -> Path | None:
        state = _read_profiles_store(self._home())
        if not state.get("available"):
            return None
        record = next((item for item in state.get("profiles", ())
                       if item["name"] == profile), None)
        if record is None:
            return None
        root, _current = _profiles_root_and_current(self._home())
        if profile == "default":
            return root
        return root / "profiles" / profile

    def _session_title_status(self, profile: str, title: str) -> str:
        """Return found / absent / unknown for the title (and CLI -c matching).

        Hermes v1.0.4 resolves ``--resume``/``-c`` by exact session id, exact
        title, or a ``<title> #N`` continuation (escaped LIKE). Any store that
        exists but cannot be verified conservatively reports unknown; only a
        missing store in an existing private profile establishes absence.
        """
        if not title:
            return "absent"
        profile_home = self._profile_home_for(profile)
        if profile_home is None or not private_path(profile_home, stat.S_ISDIR):
            return "unknown"
        database_path = profile_home / "state.db"
        try:
            database_path.lstat()
        except FileNotFoundError:
            for suffix in ("-wal", "-shm"):
                try:
                    (profile_home / f"state.db{suffix}").lstat()
                except FileNotFoundError:
                    continue
                except OSError:
                    return "unknown"
                return "unknown"
            return "absent"
        except OSError:
            return "unknown"
        database = _validated_state_db(profile_home)
        if database is None:
            return "unknown"
        try:
            connection = sqlite3.connect(f"file:{quote(str(database))}?mode=ro", uri=True,
                                         timeout=1.0)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout = 500")
        except sqlite3.Error:
            return "unknown"
        try:
            tables = {row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")}
            if "sessions" not in tables:
                return "unknown"
            columns = {row[1] for row in connection.execute("PRAGMA table_info(sessions)")}
            if not {"id", "title"} <= columns:
                return "unknown"
            escaped = title.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            row = connection.execute(
                "SELECT 1 FROM sessions WHERE id = ? OR title = ? "
                "OR title LIKE ? ESCAPE '\\' LIMIT 1",
                (title, title, f"{escaped} #%")).fetchone()
            return "found" if row is not None else "absent"
        except sqlite3.Error:
            return "unknown"
        finally:
            try:
                connection.close()
            except Exception:
                pass

    @staticmethod
    def _sanitize_session_title(raw) -> str | None:
        """Mirror Hermes stored-title cleanup; empty input is not a name."""
        if not isinstance(raw, str):
            return None
        if not raw:
            return ""
        text = _SESSION_TITLE_INVISIBLE_RE.sub(
            "", _SESSION_TITLE_CONTROL_RE.sub("", raw))
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return None
        if len(text) > _SESSION_TITLE_MAX:
            return None
        return text

    @staticmethod
    def _clean_form_text(value, limit: int) -> str | None:
        if not isinstance(value, str):
            return None
        text = "".join(ch if ch.isprintable() else " " for ch in value).strip()
        if len(text) > limit:
            return None
        return text

    def form_spec(self, action_id: str):
        if action_id != NEW_SESSION_ACTION:
            return None
        from menumenu.adapter import FormField, FormSpec
        profiles = _read_profiles_store(self._home())
        profile_options = []
        current_profile = profiles.get("current") if profiles.get("available") else None
        if profiles.get("available"):
            for record in profiles.get("profiles", ()):
                is_current = record["name"] == current_profile
                label = (f"{record['name']} (current profile)" if is_current
                         else f"{record['name']} (different profile)")
                profile_options.append(Choice(
                    record["name"], label,
                    "Existing profile; persistent default profile is not changed.", ""))
        model_options = []
        seen = set()
        current_default, current_provider = self._cached_config_pair()
        candidates = []
        if current_default and current_provider:
            candidates.append(Choice(_choice_id(current_provider, current_default),
                                     f"{current_default} · {current_provider}", "", current_provider))
        candidates.extend(self._inventory_choices())
        for choice in candidates:
            if choice.id in seen:
                continue
            seen.add(choice.id)
            label = (f"{choice.label} · {choice.group}" if choice.group else choice.label)
            model_options.append(Choice(choice.id, _clean_text(label, 100) or choice.label,
                                        choice.detail, choice.group))
            if len(model_options) >= 150:
                break
        fields = (
            FormField("project_name", "Project name", "text", required=True,
                      max_length=80, help="A local project label; saved only in MenuMenu preferences."),
            FormField("working_directory", "Working directory", "directory", required=True,
                      max_length=1024, help="Hermes starts in this existing directory."),
            FormField("profile", "Profile", "select", required=True,
                      default=current_profile or "",
                      options=tuple(profile_options), max_length=64,
                      help="The session uses explicit -p <profile>; the persistent default profile and running sessions are not changed."),
            FormField("model", "Model override", "select", required=False, default="",
                      options=tuple(model_options), max_length=400,
                      empty_label="Use profile default",
                      help="Optional per-session Hermes -m/--provider override; no persistent model configuration is changed."),
            FormField("session_name", "Session name", "text", required=False,
                      max_length=80,
                      help="Optional Hermes title via -c <name> --create-if-missing; an existing title is refused to avoid accidental attachment."),
        )
        return FormSpec(
            title="New Hermes session",
            fields=fields,
            description=("Start Hermes in a new terminal window. Projects are stored only in "
                         "MenuMenu preferences (never credentials or conversations); deleting a "
                         "saved project never deletes files or directories. Terminal launch is "
                         "not verified session startup."),
            submit_label="Start", saved_label="project")

    def _validate_new_session_values(self, values) -> tuple[dict | None, str]:
        if not isinstance(values, dict):
            return None, "Invalid session form data."
        project_name = self._clean_form_text(values.get("project_name", ""), 80)
        if not project_name:
            return None, "Project name is required."
        directory_raw = self._clean_form_text(values.get("working_directory", ""), 1024)
        if not directory_raw:
            return None, "Working directory is required."
        try:
            workdir_path = Path(directory_raw).expanduser()
            if not workdir_path.is_dir() or not os.access(workdir_path, os.R_OK | os.X_OK):
                return None, "Working directory does not exist or is not accessible."
            workdir = str(workdir_path.resolve())
        except (OSError, ValueError):
            return None, "Working directory does not exist or is not accessible."
        profile = values.get("profile", "")
        profiles = _read_profiles_store(self._home())
        if not profiles.get("available"):
            return None, "Profile data is unavailable; session was not launched."
        if (not isinstance(profile, str)
                or profile not in {item["name"] for item in profiles.get("profiles", ())}):
            return None, "Selected profile is unavailable; session was not launched."
        model_value = values.get("model", "")
        model_pair = None
        if model_value:
            model_pair = _choice_pair(model_value)
            if model_pair is None:
                return None, "Selected model override is invalid; session was not launched."
        raw_session_name = values.get("session_name", "")
        if not isinstance(raw_session_name, str):
            return None, "Session name is invalid or too long."
        if len(raw_session_name) > 160:
            return None, "Session name is invalid or too long."
        session_name = self._sanitize_session_title(raw_session_name)
        if session_name is None:
            return None, "Session name contains no usable characters or is too long."
        if session_name.startswith("-"):
            return None, "Session name cannot start with '-'."
        return {"project_name": project_name, "workdir": workdir, "profile": profile,
                "model_pair": model_pair, "session_name": session_name,
                "profile_is_current": profile == profiles.get("current"),
                "current_profile": profiles.get("current")}, ""

    def _resume_launch_busy(self, session_id: str) -> bool:
        with self._launch_lock:
            if session_id in self._pending_resumes:
                return True
            process = self._resumed_processes.get(session_id)
            if process is not None:
                if process.poll() is None:
                    return True
                self._resumed_processes.pop(session_id, None)
            return False

    def _start_terminal_launch(self, key: str | None, argv: list[str], workdir: str,
                               pending: str, success: str,
                               title_check: tuple[str, str] | None = None,
                               title_key: tuple[str, str] | None = None) -> bool:
        if not all(isinstance(arg, str) and "\x00" not in arg for arg in argv):
            return False
        if not all(part for part in argv) or not os.path.isdir(workdir):
            return False
        token = self._begin_notice(pending)
        thread = threading.Thread(
            target=self._terminal_worker,
            args=(key, argv, workdir, success, token, title_check, title_key),
            name="menumenu-hermes-terminal", daemon=True)
        with self._launch_lock:
            self._launch_threads = [item for item in self._launch_threads if item.is_alive()]
            self._launch_threads.append(thread)
        try:
            thread.start()
        except Exception:
            with self._launch_lock:
                if key is not None:
                    self._pending_resumes.discard(key)
                if title_key is not None:
                    self._pending_title_launches.discard(title_key)
            self._publish_notice("Terminal launch could not be started; nothing was verified.",
                                 token)
            self._checked = float("-inf")
            return False
        self._checked = float("-inf")
        return True

    def _terminal_worker(self, key: str | None, argv: list[str], workdir: str,
                         success: str, notice_token: int,
                         title_check: tuple[str, str] | None = None,
                         title_key: tuple[str, str] | None = None) -> None:
        process = None
        notice = success
        if title_check is not None:
            status = self._session_title_status(*title_check)
            if status == "found":
                notice = ("A Hermes session with this name already exists (or resolves to this "
                          "name) in this profile; nothing was launched.")
            elif status == "unknown":
                notice = ("Could not verify whether this session name already exists in this "
                          "profile (store unreadable, locked or incompatible); named launch was "
                          "refused. Leave Session name empty to launch without a name.")
        if notice is success:
            try:
                process = subprocess.Popen(
                    argv, cwd=workdir, shell=False, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    close_fds=True, start_new_session=True)
                if process.poll() is not None and process.returncode not in (0, None):
                    notice = ("Terminal launcher exited with an error; no Hermes session "
                              "startup was verified.")
            except Exception:
                process = None
                notice = "Terminal could not be launched; no Hermes session startup was verified."
        with self._launch_lock:
            if key is not None:
                self._pending_resumes.discard(key)
                if process is not None:
                    self._resumed_processes[key] = process
            if title_key is not None:
                self._pending_title_launches.discard(title_key)
                if process is not None:
                    self._named_processes[title_key] = process
            if process is not None:
                self._terminal_processes.append(process)
                self._terminal_processes = [item for item in self._terminal_processes
                                            if item.poll() is None or item is process][-32:]
        self._publish_notice(notice, notice_token)
        self._checked = float("-inf")

    @_synchronized_adapter_call
    def invoke_form(self, action_id: str, values) -> Result:
        if action_id != NEW_SESSION_ACTION:
            return Result(False, "Unknown Hermes form action.")
        parsed, error = self._validate_new_session_values(values)
        if parsed is None:
            return Result(False, _message(error))
        binary = self._resolve_binary()
        if binary is None:
            return Result(False, "Hermes CLI is unavailable; session was not launched.")
        terminal_info = self._resolve_terminal_info()
        if terminal_info is None:
            return Result(False, "No supported terminal is available; session was not launched.")
        terminal, kind = terminal_info
        profile = parsed["profile"]
        command = [binary, "-p", profile, "chat"]
        if parsed["model_pair"] is not None:
            provider, model = parsed["model_pair"]
            command.extend(["-m", model, "--provider", provider])
        if parsed["session_name"]:
            command.extend(["-c", parsed["session_name"], "--create-if-missing"])
        title = _clean_text(f"Hermes — {parsed['project_name']}", 80) or "Hermes"
        try:
            argv = self._terminal_argv(terminal, kind, parsed["workdir"], title, command)
        except ValueError:
            return Result(False, "Terminal launch is unavailable.")
        pending = "Opening Hermes in a new terminal..."
        if parsed["profile_is_current"]:
            success = (f"Terminal launched using existing profile {profile}. "
                       "Session startup is not verified.")
        else:
            success = (f"Terminal launched using different profile {profile}; persistent "
                       "default profile unchanged. Session startup is not verified.")
        title_check = ((profile, parsed["session_name"])
                       if parsed["session_name"] else None)
        title_key = title_check
        if title_key is not None:
            with self._launch_lock:
                if title_key in self._pending_title_launches:
                    return Result(False, "A launch with this session name is already in progress.")
                process = self._named_processes.get(title_key)
                if process is not None:
                    if process.poll() is None:
                        return Result(False, "A terminal launch with this session name is already "
                                             "running or open.")
                    self._named_processes.pop(title_key, None)
                self._pending_title_launches.add(title_key)
        if not self._start_terminal_launch(None, argv, parsed["workdir"], pending,
                                           _message(success), title_check=title_check,
                                           title_key=title_key):
            with self._launch_lock:
                if title_key is not None:
                    self._pending_title_launches.discard(title_key)
            return Result(False, "Terminal launch could not be started.")
        return Result(True, pending)

    def _resume_session_inventory(self) -> ChoiceInventory:
        if self._resolve_terminal_info() is None:
            return ChoiceInventory((), False, False)
        with self._sessions_lock:
            if not self._sessions_loaded or not self._sessions_available:
                return ChoiceInventory((), False, False)
            loading = self._sessions_loading
            catalog = tuple(self._sessions_catalog)
            total = self._sessions_total
            truncated_rows = self._sessions_truncated
            cached_state = self._sessions_active_state
            cached_active_ids = set(self._sessions_active_ids)
        if cached_state != "ok":
            return ChoiceInventory((), False, False)
        active_state, active_map = _read_active_sessions(self._home())
        if active_state != "ok":
            return ChoiceInventory((), False, False)
        active_ids = cached_active_ids | set(active_map)
        choices = []
        for row in catalog[:MAX_SESSION_CHOICES]:
            state = self._session_row_state(row, active_state, active_ids)
            if state not in {"Inactive", "Completed"} or row.get("id") in active_ids:
                continue
            profile = row.get("profile") or "Unavailable"
            model = row.get("model") or "Unavailable"
            label = _clean_text(
                f"ref {row['ref']} · {profile} · {model} · {state}", 80) or f"ref {row['ref']}"
            group = _clean_text(f"{profile} · {state}", 40) or state
            started = _format_epoch_local(row["started"]) or "Unavailable"
            last = (_format_epoch_local(row["last_activity"])
                    if row["last_activity"] is not None else "Unavailable")
            detail = _clean_text(
                f"Profile {profile} · project {row.get('project', 'Unavailable')} · "
                f"started {started} · last activity {last}. Resumes via hermes chat "
                "--resume in a new terminal; startup is not verified.", 200) or ""
            choices.append(Choice(row["ref"], label, detail, group))
        complete = not (loading or truncated_rows or len(catalog) > MAX_SESSION_CHOICES
                        or total > len(catalog))
        return ChoiceInventory(tuple(choices), not loading, complete)

    def _resume_session_choices(self) -> tuple[Choice, ...]:
        return self._resume_session_inventory().choices

    def _invoke_resume_session(self, choice_id: str) -> Result:
        if not isinstance(choice_id, str) or not SESSION_REF_PATTERN.fullmatch(choice_id):
            return Result(False, "Invalid session selection.")
        with self._sessions_lock:
            if not self._sessions_loaded:
                return Result(False, "Sessions are still loading; try again.")
            if not self._sessions_available:
                return Result(False, "Session data is unavailable.")
            if self._sessions_active_state != "ok":
                return Result(False, "Active session status is unavailable; refusing to risk "
                                     "duplicate attachment.")
            row = next((item for item in self._sessions_catalog
                        if item["ref"] == choice_id), None)
            active_ids = set(self._sessions_active_ids)
        if row is None:
            return Result(False, "Session is no longer in the recent list.")
        if row.get("id") in active_ids:
            return Result(False, "Session is currently active; duplicate attachment was refused.")
        state = self._session_row_state(row, "ok", active_ids)
        if state not in {"Inactive", "Completed"}:
            return Result(False, "Only historical inactive or completed sessions can be resumed.")
        fresh_state, fresh_active = _read_active_sessions(self._home())
        if fresh_state != "ok":
            return Result(False, "Active session status is unavailable; refusing to risk "
                                 "duplicate attachment.")
        if row.get("id") in fresh_active:
            return Result(False, "Session became active; duplicate attachment was refused.")
        if self._resume_launch_busy(row.get("id", "")):
            return Result(False, "A terminal launch for this session is already running or open.")
        profile = row.get("profile")
        profiles = _read_profiles_store(self._home())
        if (not isinstance(profile, str) or not profiles.get("available")
                or profile not in {item["name"] for item in profiles.get("profiles", ())}):
            return Result(False, "Session profile is unavailable; nothing was launched.")
        binary = self._resolve_binary()
        if binary is None:
            return Result(False, "Hermes CLI is unavailable; nothing was launched.")
        terminal_info = self._resolve_terminal_info()
        if terminal_info is None:
            return Result(False, "No supported terminal is available; nothing was launched.")
        terminal, kind = terminal_info
        command = [binary, "-p", profile, "chat", "--resume", row["id"]]
        title = _clean_text(f"Hermes — resume {choice_id}", 80) or "Hermes"
        recorded_cwd = row.get("cwd")
        workdir_path = None
        recorded_usable = False
        if isinstance(recorded_cwd, str) and recorded_cwd.startswith("/"):
            try:
                candidate = Path(recorded_cwd)
                if candidate.is_dir() and os.access(candidate, os.R_OK | os.X_OK):
                    workdir_path = candidate
                    recorded_usable = True
            except (OSError, ValueError):
                workdir_path = None
        if workdir_path is None:
            workdir_path = Path.home()
            if not workdir_path.is_dir():
                workdir_path = self._home().parent
        try:
            workdir = str(workdir_path.resolve())
            argv = self._terminal_argv(terminal, kind, workdir, title, command)
        except (OSError, ValueError):
            return Result(False, "Terminal launch is unavailable.")
        with self._launch_lock:
            if (row["id"] in self._pending_resumes
                    or (row["id"] in self._resumed_processes
                        and self._resumed_processes[row["id"]].poll() is None)):
                return Result(False, "A terminal launch for this session is already running or open.")
            self._pending_resumes.add(row["id"])
        pending = "Opening session in a new terminal..."
        if recorded_usable:
            cwd_note = "Recorded working directory used."
        elif recorded_cwd:
            cwd_note = "Recorded directory unavailable; opened home directory."
        else:
            cwd_note = "No recorded directory; opened home directory."
        success = _message(
            f"Terminal launched to resume ref {choice_id} in profile {profile}; "
            f"session startup is not verified. {cwd_note}")
        if not self._start_terminal_launch(row["id"], argv, workdir, pending, success):
            with self._launch_lock:
                self._pending_resumes.discard(row["id"])
            return Result(False, "Terminal launch could not be started.")
        with self._sessions_lock:
            self._selected_session_id = row["id"]
            self._sessions_selected_row = row
        self._checked = float("-inf")
        return Result(True, pending)

    # ── background scheduled-jobs polling (read-only local cron store) ──

    def _jobs_display_values(self, home_private: bool) -> dict[str, str]:
        if not home_private:
            return {key: "Unavailable" for key in JOBS_STATE_IDS}
        with self._jobs_lock:
            if self._jobs_loaded:
                return {key: self._jobs_values.get(key, "Unavailable")
                        for key in JOBS_STATE_IDS}
            if self._jobs_loading:
                return {key: "Loading..." for key in JOBS_STATE_IDS}
        return {key: "Not loaded" for key in JOBS_STATE_IDS}

    def _start_jobs_refresh(self, *, force: bool = False, announce: bool = False,
                            pending_message: str | None = None) -> bool:
        with self._jobs_lock:
            if self._jobs_loading:
                return False
            now = time.monotonic()
            if not force and self._jobs_loaded and now - self._jobs_checked < self.jobs_ttl:
                return False
            self._jobs_loading = True
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(target=self._jobs_worker, args=(token,),
                                      name="menumenu-hermes-jobs", daemon=True)
            self._jobs_thread = thread
        thread.start()
        return True

    def _jobs_worker(self, notice_token: int | None = None) -> None:
        try:
            state = _read_jobs_store(self._home(), time.time())
        except Exception:
            state = {"values": {key: "Unavailable" for key in JOBS_STATE_IDS},
                     "jobs": (), "available": False}
        with self._jobs_lock:
            self._jobs_values = {key: state["values"].get(key, "Unavailable")
                                 for key in JOBS_STATE_IDS}
            self._jobs_catalog = state["jobs"]
            self._jobs_available = bool(state["available"])
            self._jobs_total = int(state.get("total_jobs", len(state["jobs"])) or 0)
            self._jobs_truncated = int(state.get("truncated_jobs", 0) or 0)
            self._jobs_invalid = int(state.get("invalid_jobs", 0) or 0)
            self._jobs_loaded = True
            self._jobs_loading = False
            self._jobs_checked = time.monotonic()
            available = self._jobs_available
        if notice_token is not None:
            self._publish_notice("Scheduled jobs refreshed." if available
                                 else "Scheduled jobs unavailable.", notice_token)
        self._checked = float("-inf")

    def _available_job_actions(self) -> set[str]:
        with self._jobs_lock:
            if self._job_action_running or not self._jobs_loaded or not self._jobs_available:
                return set()
            jobs = self._jobs_catalog
        available = set()
        if any(job["status"] == "Disabled" for job in jobs):
            available.add(ENABLE_JOB_ACTION)
        if any(job["status"] == "Enabled" for job in jobs):
            available.add(DISABLE_JOB_ACTION)
        if any(job["status"] == "Enabled" for job in jobs):
            available.add(RUN_JOB_ACTION)
        return available

    # ── skills, tools and MCP resource caches (background workers) ───────

    def _resource_profile(self) -> str:
        return _owning_profile_name(self._home())

    def _current_hermes_profile(self) -> str | None:
        try:
            _root, current = _profiles_root_and_current(self._home())
            return current if isinstance(current, str) and current else None
        except Exception:
            return None

    def _resource_profile_context(self) -> tuple[str, str | None]:
        """Return (target profile for this HERMES_HOME, Hermes sticky current profile)."""
        return self._resource_profile(), self._current_hermes_profile()

    def _resource_notice_profile(self, profile: str, current: str | None = None) -> str:
        label = f"profile {profile}"
        if isinstance(current, str) and current and current != profile:
            label += f" (Hermes current profile {current})"
        return label

    def _resource_target_note(self, profile: str, current: str | None) -> str:
        return f" · target {_res.profile_scope_text(profile, current)}"

    @staticmethod
    def _unavailable_resource_values(state_ids) -> dict[str, str]:
        return {key: "Unavailable" for key in state_ids}

    def _apply_skills_state(self, state: dict) -> None:
        with self._skills_lock:
            self._skills_values = {key: state.get("values", {}).get(key, "Unavailable")
                                   for key in SKILLS_STATE_IDS}
            self._skills_catalog = tuple(state.get("rows", ()))
            self._skills_available = bool(state.get("available"))
            self._skills_truncated = bool(state.get("truncated"))
            self._skills_disabled_state = str(state.get("disabled_state", "unavailable"))
            self._skills_loaded = True
            self._skills_loading = False
            self._skills_checked = time.monotonic()

    def _apply_tools_state(self, state: dict) -> None:
        with self._tools_lock:
            self._tools_values = {key: state.get("values", {}).get(key, "Unavailable")
                                  for key in TOOLS_STATE_IDS}
            self._tools_catalog = tuple(state.get("rows", ()))
            self._tools_available = bool(state.get("available"))
            self._tools_truncated = bool(state.get("truncated"))
            self._tools_loaded = True
            self._tools_loading = False
            self._tools_checked = time.monotonic()

    def _apply_mcp_state(self, state: dict) -> None:
        with self._mcp_lock:
            self._mcp_values = {key: state.get("values", {}).get(key, "Unavailable")
                                for key in MCP_STATE_IDS}
            self._mcp_catalog = tuple(state.get("rows", ()))
            self._mcp_available = bool(state.get("available"))
            self._mcp_truncated = bool(state.get("truncated"))
            self._mcp_loaded = True
            self._mcp_loading = False
            self._mcp_checked = time.monotonic()

    def _skills_display_values(self, home_private: bool) -> dict[str, str]:
        if not home_private:
            return self._unavailable_resource_values(SKILLS_STATE_IDS)
        with self._skills_lock:
            if not self._skills_loaded:
                state = "Loading..." if self._skills_loading else "Not loaded"
                return {key: state for key in SKILLS_STATE_IDS}
            values = {key: self._skills_values.get(key, "Unavailable")
                      for key in SKILLS_STATE_IDS}
            catalog = self._skills_catalog
            selected = self._selected_skill_name
        values.update(_res.skill_selection_values(catalog, selected))
        return values

    def _tools_display_values(self, home_private: bool) -> dict[str, str]:
        if not home_private:
            return self._unavailable_resource_values(TOOLS_STATE_IDS)
        with self._tools_lock:
            if not self._tools_loaded:
                state = "Loading..." if self._tools_loading else "Not loaded"
                return {key: state for key in TOOLS_STATE_IDS}
            values = {key: self._tools_values.get(key, "Unavailable")
                      for key in TOOLS_STATE_IDS}
            catalog = self._tools_catalog
            selected = self._selected_tool_name
        values.update(_res.tool_selection_values(catalog, selected,
                                                 values.get("hermes_tools_scope", "Unavailable")))
        return values

    def _mcp_display_values(self, home_private: bool) -> dict[str, str]:
        if not home_private:
            return self._unavailable_resource_values(MCP_STATE_IDS)
        with self._mcp_lock:
            if not self._mcp_loaded:
                state = "Loading..." if self._mcp_loading else "Not loaded"
                return {key: state for key in MCP_STATE_IDS}
            values = {key: self._mcp_values.get(key, "Unavailable")
                      for key in MCP_STATE_IDS}
            catalog = self._mcp_catalog
            selected = self._selected_mcp_name
        values.update(_res.mcp_selection_values(catalog, selected,
                                                values.get("hermes_mcp_scope", "Unavailable")))
        return values

    def _start_skills_refresh(self, *, force: bool = False, announce: bool = False,
                              pending_message: str | None = None) -> bool:
        with self._skills_lock:
            if self._skills_loading:
                return False
            now = time.monotonic()
            if not force and self._skills_loaded and now - self._skills_checked < self.skills_ttl:
                return False
            self._skills_loading = True
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(target=self._skills_worker, args=(token,),
                                      name="menumenu-hermes-skills", daemon=True)
            self._skills_thread = thread
        thread.start()
        return True

    def _skills_worker(self, notice_token: int | None = None) -> None:
        try:
            state = _res.scan_skills(self._home(), self._resource_profile(), self._current_hermes_profile())
        except Exception:
            state = {"available": False, "rows": (),
                     "values": self._unavailable_resource_values(SKILLS_STATE_IDS)}
        self._apply_skills_state(state)
        if notice_token is not None:
            self._publish_notice("Skills refreshed." if state.get("available")
                                 else "Skills unavailable.", notice_token)
        self._checked = float("-inf")

    def _load_tools_state(self, binary: str, profile: str | None = None) -> dict:
        profile = profile or self._resource_profile()
        current_profile = self._current_hermes_profile()
        try:
            code, stdout, _stderr = self._run_bounded(
                [binary, "-p", profile, "tools", "list", "--platform", "cli"],
                self.resource_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            return {"available": False, "rows": (),
                    "values": self._unavailable_resource_values(TOOLS_STATE_IDS)}
        if code != 0:
            return {"available": False, "rows": (),
                    "values": self._unavailable_resource_values(TOOLS_STATE_IDS)}
        text = stdout.decode("utf-8", "replace")
        return _res.parse_tools_output(text, profile, current_profile)

    def _start_tools_refresh(self, now: float, binary: str, *, force: bool = False,
                             announce: bool = False, pending_message: str | None = None) -> bool:
        with self._tools_lock:
            if self._tools_loading:
                return False
            if not force and self._tools_loaded and now - self._tools_checked < self.tools_ttl:
                return False
            self._tools_loading = True
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(target=self._tools_worker, args=(binary, token),
                                      name="menumenu-hermes-tools", daemon=True)
            self._tools_thread = thread
        thread.start()
        return True

    def _tools_worker(self, binary: str, notice_token: int | None = None) -> None:
        try:
            state = self._load_tools_state(binary)
        except Exception:
            state = {"available": False, "rows": (),
                     "values": self._unavailable_resource_values(TOOLS_STATE_IDS)}
        self._apply_tools_state(state)
        if notice_token is not None:
            self._publish_notice("Tools refreshed." if state.get("available")
                                 else "Tools unavailable.", notice_token)
        self._checked = float("-inf")

    def _load_mcp_state(self, binary: str, profile: str | None = None) -> dict:
        profile = profile or self._resource_profile()
        current_profile = self._current_hermes_profile()
        try:
            code, stdout, _stderr = self._run_bounded(
                [binary, "-p", profile, "mcp", "list", "--json"],
                self.resource_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            return {"available": False, "rows": (),
                    "values": self._unavailable_resource_values(MCP_STATE_IDS)}
        if code != 0:
            return {"available": False, "rows": (),
                    "values": self._unavailable_resource_values(MCP_STATE_IDS)}
        state = _res.parse_mcp_list(stdout.decode("utf-8", "replace"), profile, current_profile)
        if not state.get("available") or not state.get("rows"):
            return state
        rows = []
        for item in state["rows"]:
            row = dict(item)
            try:
                code2, stdout2, _stderr2 = self._run_bounded(
                    [binary, "-p", profile, "mcp", "get", row["name"], "--json"],
                    self.resource_command_timeout, self.output_limit)
                row["tools"] = (_res.parse_mcp_tools(stdout2.decode("utf-8", "replace"))
                                if code2 == 0 else "Unavailable")
            except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
                row["tools"] = "Unavailable"
            rows.append(row)
        state = dict(state)
        state["rows"] = tuple(rows)
        return state

    def _start_mcp_refresh(self, now: float, binary: str, *, force: bool = False,
                           announce: bool = False, pending_message: str | None = None) -> bool:
        with self._mcp_lock:
            if self._mcp_loading:
                return False
            if not force and self._mcp_loaded and now - self._mcp_checked < self.mcp_ttl:
                return False
            self._mcp_loading = True
            token = self._begin_notice(pending_message) if announce else None
            thread = threading.Thread(target=self._mcp_worker, args=(binary, token),
                                      name="menumenu-hermes-mcp", daemon=True)
            self._mcp_thread = thread
        thread.start()
        return True

    def _mcp_worker(self, binary: str, notice_token: int | None = None) -> None:
        try:
            state = self._load_mcp_state(binary)
        except Exception:
            state = {"available": False, "rows": (),
                     "values": self._unavailable_resource_values(MCP_STATE_IDS)}
        self._apply_mcp_state(state)
        if notice_token is not None:
            self._publish_notice("MCP servers refreshed." if state.get("available")
                                 else "MCP servers unavailable.", notice_token)
        self._checked = float("-inf")

    def _available_skill_actions(self) -> set[str]:
        with self._skills_lock:
            if self._resource_action_running or not self._skills_loaded \
                    or not self._skills_available:
                return set()
            rows = self._skills_catalog
        available = set()
        if any(row["status"] == "Disabled" and not row["essential"] for row in rows):
            available.add(ENABLE_SKILL_ACTION)
        if any(row["status"] == "Enabled" and not row["essential"] for row in rows):
            available.add(DISABLE_SKILL_ACTION)
        return available

    def _available_tool_actions(self) -> set[str]:
        with self._tools_lock:
            if self._resource_action_running or not self._tools_loaded \
                    or not self._tools_available:
                return set()
            rows = self._tools_catalog
        available = set()
        if any(row["status"] == "Disabled" for row in rows):
            available.add(ENABLE_TOOL_ACTION)
        if any(row["status"] == "Enabled" for row in rows):
            available.add(DISABLE_TOOL_ACTION)
        return available

    def _available_mcp_actions(self) -> set[str]:
        with self._mcp_lock:
            if self._resource_action_running or not self._mcp_loaded \
                    or not self._mcp_available:
                return set()
            rows = self._mcp_catalog
        available = set()
        if any(not row["enabled"] for row in rows):
            available.add(ENABLE_MCP_ACTION)
        if any(row["enabled"] for row in rows):
            available.add(DISABLE_MCP_ACTION)
        return available

    def _resource_actions_enabled(self, binary: str | None, home_private: bool) -> set[str]:
        enabled: set[str] = set()
        if not home_private:
            return enabled
        enabled.update((SKILLS_ACTION, SELECT_SKILL_ACTION))
        if binary is not None:
            enabled.update((TOOLS_ACTION, SELECT_TOOL_ACTION, MCP_ACTION, SELECT_MCP_ACTION))
            enabled.update(self._available_skill_actions())
            enabled.update(self._available_tool_actions())
            enabled.update(self._available_mcp_actions())
        return enabled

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
        with self._version_lock:
            self._version = version
            self._version_binary = binary
            self._version_checked = now

    def _start_version_refresh(self, binary: str) -> bool:
        with self._version_lock:
            if binary is None or self._version_loading:
                return False
            self._version_loading = True
            thread = threading.Thread(target=self._version_worker, args=(binary,),
                                      name="menumenu-hermes-version", daemon=True)
            self._version_thread = thread
        thread.start()
        return True

    def _version_worker(self, binary: str) -> None:
        version = None
        try:
            version = self._run_version_check(binary)
        except Exception:
            version = None
        with self._version_lock:
            self._version = version
            self._version_binary = binary
            self._version_checked = time.monotonic()
            self._version_loading = False
        self._checked = float("-inf")

    def _cli_version(self, now: float, binary: str) -> str | None:
        """Never run the CLI probe on the caller (Tk) thread; return cached or Loading."""
        with self._version_lock:
            same = self._version_binary == binary
            if same and now - self._version_checked < self.version_ttl:
                return self._version
            cached = self._version if same else None
            loading = self._version_loading
        if not loading:
            self._start_version_refresh(binary)
        if cached is not None:
            return cached
        return "Loading..."

    # ── model configuration (background, read-only) ─────────────────────

    def _start_model_refresh(self, binary: str, *, force: bool = False,
                             pending_message: str | None = None) -> bool:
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
            token = self._begin_notice(pending_message) if pending_message is not None else None
            thread = threading.Thread(target=self._model_worker, args=(binary, token),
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

    def _model_worker(self, binary: str, notice_token: int | None = None) -> None:
        results = {}
        results_lock = threading.Lock()
        profile = self._resource_profile()
        with self._model_lock:
            start_generation = self._model_generation

        def probe(key: str, argv: tuple[str, ...]) -> None:
            try:
                outcome = self._run_bounded([binary, "-p", profile, *argv],
                                            self.model_command_timeout, self.output_limit)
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
                threads.append(thread)
            self._model_probe_threads = tuple(threads)
            for thread in threads:
                thread.start()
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
            complete = all(value != "Unavailable" for value in values.values())
        if notice_token is not None:
            self._publish_notice("Model configuration refreshed." if complete
                                 else "Model configuration refresh incomplete.",
                                 notice_token)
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

    def _inventory_json_state(self, relative: str):
        home = self._home()
        if not private_path(home, stat.S_ISDIR):
            return False, None
        path = home / relative
        try:
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_size > MAX_INVENTORY_FILE_BYTES):
                return False, None
            with path.open("rb") as stream:
                raw = stream.read(MAX_INVENTORY_FILE_BYTES + 1)
        except OSError:
            return False, None
        if len(raw) > MAX_INVENTORY_FILE_BYTES:
            return False, None
        try:
            return True, json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            return False, None

    def _read_inventory_json(self, relative: str):
        return self._inventory_json_state(relative)[1]

    def _inventory_inventory(self) -> ChoiceInventory:
        with self._model_lock:
            model_loading = self._model_loading
            model_loaded = self._model_loaded
            model_values = dict(self._model_values)
        current_default, current_provider = self._cached_config_pair()
        current_text = (f"Current default: {current_default} ({current_provider or 'unknown'})"
                        if current_default else "Current default: not loaded")
        detail = (f"Scope: persistent default (new sessions only). {current_text}. "
                  f"Live session: {self._cached_live_model()}. Running sessions are not changed.")
        choices = []
        seen = set()
        truncated = False
        malformed = False

        def add(provider, model):
            nonlocal truncated
            prov = _safe_token(provider, 80)
            mod = _safe_token(model, 160)
            if prov is None or mod is None:
                return
            choice_id = _choice_id(prov, mod)
            if choice_id in seen:
                return
            if len(choices) >= MAX_INVENTORY_CHOICES:
                truncated = True
                return
            seen.add(choice_id)
            choices.append(Choice(choice_id, mod, detail, prov))

        catalog_ok, catalog = self._inventory_json_state("cache/model_catalog.json")
        if catalog_ok and isinstance(catalog, dict):
            providers = catalog.get("providers", {})
            if isinstance(providers, dict):
                for provider, block in providers.items():
                    if not isinstance(block, dict):
                        malformed = True
                        continue
                    models = block.get("models")
                    if models is not None and not isinstance(models, list):
                        malformed = True
                        continue
                    for item in models or ():
                        if isinstance(item, dict):
                            if not isinstance(item.get("id"), str):
                                malformed = True
                            add(provider, item.get("id"))
                        elif isinstance(item, str):
                            add(provider, item)
                        else:
                            malformed = True
            elif "providers" in catalog:
                malformed = True
        cache_ok, cache = self._inventory_json_state("provider_models_cache.json")
        if cache_ok and isinstance(cache, dict):
            for provider, block in cache.items():
                if not isinstance(block, dict):
                    malformed = True
                    continue
                models = block.get("models")
                if models is not None and not isinstance(models, list):
                    malformed = True
                    continue
                for item in models or ():
                    if isinstance(item, dict):
                        if not isinstance(item.get("id"), str):
                            malformed = True
                        add(provider, item.get("id"))
                    elif isinstance(item, str):
                        add(provider, item)
                    else:
                        malformed = True
        add(current_provider, current_default)
        default_value = model_values.get("hermes_default_model")
        provider_value = model_values.get("hermes_provider")
        config_ready = (model_loaded and not model_loading
                        and default_value not in (None, "Unavailable", "Loading...", "Not loaded")
                        and provider_value not in (None, "Unavailable", "Loading...", "Not loaded"))
        files_ready = (catalog_ok and isinstance(catalog, dict)
                       and cache_ok and isinstance(cache, dict))
        available = bool(config_ready and files_ready and not malformed)
        return ChoiceInventory(tuple(choices), available, available and not truncated)

    def _inventory_choices(self) -> tuple[Choice, ...]:
        return self._inventory_inventory().choices

    def _job_inventory(self, action_id: str) -> ChoiceInventory:
        with self._jobs_lock:
            if self._job_action_running or not self._jobs_loaded or not self._jobs_available:
                return ChoiceInventory((), False, False)
            loading = self._jobs_loading
            jobs = self._jobs_catalog
            total_jobs = self._jobs_total
            truncated_jobs = self._jobs_truncated
            invalid_jobs = self._jobs_invalid
        eligible = [job for job in jobs
                    if self._job_action_eligible(action_id, job["status"])]
        choices = []
        for job in eligible[:MAX_JOB_CHOICES]:
            detail = job["detail"]
            if action_id == RUN_JOB_ACTION:
                detail = _clean_text("Run now may start immediately (scripts or inference). "
                                     + detail, 200) or detail
            label = _clean_text(f"{job['name']} [{job['status']}]", 80) or job["id"]
            choices.append(Choice(job["id"], label, detail, ""))
        remaining = len(eligible) - len(choices)
        if remaining > 0 or truncated_jobs > 0:
            label = _clean_text(
                f"{remaining} more eligible jobs not shown (limit {MAX_JOB_CHOICES})"
                if remaining > 0
                else "More jobs exist beyond the inspection limit", 80) or "More jobs"
            detail = _clean_text(
                f"{remaining} more eligible jobs were not listed; {truncated_jobs} stored "
                f"records beyond limit {MAX_JOB_RECORDS} were not inspected; use Hermes CLI "
                f"or reduce the inventory. Total stored jobs: {total_jobs}.", 200) or ""
            choices.append(Choice("__truncated__", label, detail, ""))
        complete = not (loading or remaining > 0 or truncated_jobs > 0 or invalid_jobs > 0)
        return ChoiceInventory(tuple(choices), not loading, complete)

    def _job_choices(self, action_id: str) -> tuple[Choice, ...]:
        return self._job_inventory(action_id).choices

    def _apply_skill_toggle(self, binary: str, action_id: str, choice_id: str) -> str:
        profile, current_profile = self._resource_profile_context()
        profile_note = self._resource_notice_profile(profile, current_profile)
        verb = "enable" if action_id == ENABLE_SKILL_ACTION else "disable"
        state = _res.scan_skills(self._home(), profile, current_profile)
        if not state.get("available") or state.get("disabled_state") != "ok":
            return _message("Skill change failed: skills or current disabled list could not be "
                            "revalidated; no action was taken.")
        row = next((item for item in state["rows"] if item["id"] == choice_id), None)
        if row is None:
            return _message("Skill change failed: selected skill is no longer installed; no "
                            "action was taken.")
        if action_id == DISABLE_SKILL_ACTION and row["essential"]:
            return _message("Skill change refused: essential skills cannot be disabled.")
        if action_id == ENABLE_SKILL_ACTION and row["status"] == "Enabled":
            self._apply_skills_state(state)
            return _message(f"Skill {row['name']} is already enabled for {profile_note}.")
        if action_id == DISABLE_SKILL_ACTION and row["status"] == "Disabled":
            self._apply_skills_state(state)
            return _message(f"Skill {row['name']} is already disabled for {profile_note}.")
        if action_id == ENABLE_SKILL_ACTION and row["status"] != "Disabled":
            return _message("Skill change failed: current skill state could not be verified; no "
                            "action was taken.")
        if action_id == DISABLE_SKILL_ACTION and row["status"] != "Enabled":
            return _message("Skill change failed: current skill state could not be verified; no "
                            "action was taken.")
        current = set(state["disabled_names"])
        # Re-read the authoritative disabled list immediately before writing so a
        # concurrent edit is refused instead of being overwritten.
        pre_state, pre_names = _res.read_disabled_skills(self._home())
        if pre_state != "ok":
            return _message(f"Skill {verb} failed: the disabled list could not be revalidated "
                            "immediately before writing; no action was taken.")
        if pre_names != current:
            return _message(f"Skill {verb} conflict: skills.disabled changed while preparing "
                            "the change; no action was taken. Refresh Skills and retry.")
        if action_id == DISABLE_SKILL_ACTION:
            updated = current | {row["id"]}
        else:
            if row["id"] != row["name"] and row["name"] in current:
                return _message("Skill change refused: this skill shares its declared name with "
                                "another installed skill; enable it in the native Hermes skill "
                                "configuration to avoid changing both.")
            updated = current - {row["id"], row["name"]}
        expected = sorted(updated)
        value = json.dumps(expected, separators=(",", ":"))
        try:
            code, _stdout, _stderr = self._run_bounded(
                [binary, "-p", profile, "config", "set", "skills.disabled", value],
                self.resource_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            code = None
        read_state, read_names = _res.read_disabled_skills(self._home())
        if read_state == "ok" and read_names == updated:
            try:
                self._apply_skills_state(
                    _res.scan_skills(self._home(), profile, current_profile))
            except Exception:
                pass
            verb_past = "enabled" if action_id == ENABLE_SKILL_ACTION else "disabled"
            extra = " Hermes CLI reported an error." if code not in (0, None) else ""
            return _message(f"Skill {row['name']} {verb_past} for {profile_note} and verified "
                            f"(global skills.disabled scope; all unrelated entries preserved). "
                            f"Running sessions were not changed.{extra}")
        if read_state == "ok" and read_names == current:
            return _message(f"Skill {verb} failed: the change could not be verified; Hermes CLI "
                            "returned without changing the saved disabled list; check Hermes "
                            "config.yaml skills.disabled manually.")
        if read_state == "ok":
            return _message(f"Skill {verb} conflict: the change could not be verified because the "
                            "saved disabled list does not match the expected resulting set "
                            "(concurrent edit or incomplete write); no retry was attempted. "
                            "Refresh Skills and check Hermes config.yaml skills.disabled manually.")
        return _message(f"Skill {verb} failed: the change could not be verified; the saved disabled "
                        "list could not be read back; check Hermes config.yaml skills.disabled "
                        "manually.")

    def _apply_tool_toggle(self, binary: str, action_id: str, choice_id: str) -> str:
        profile, current_profile = self._resource_profile_context()
        profile_note = self._resource_notice_profile(profile, current_profile)
        verb = "enable" if action_id == ENABLE_TOOL_ACTION else "disable"
        wanted = "Enabled" if action_id == ENABLE_TOOL_ACTION else "Disabled"
        fresh = self._load_tools_state(binary, profile)
        if not fresh.get("available"):
            return _message("Toolset change failed: tools could not be revalidated; no action "
                            "was taken.")
        row = next((item for item in fresh["rows"] if item["name"] == choice_id), None)
        if row is None:
            return _message("Toolset change failed: selected toolset is no longer listed; no "
                            "action was taken.")
        if row["status"] == wanted:
            self._apply_tools_state(fresh)
            return _message(f"Toolset {row['name']} is already {wanted.lower()} for "
                            f"{profile_note} (CLI platform).")
        if row["status"] != ("Enabled" if action_id == DISABLE_TOOL_ACTION else "Disabled"):
            return _message("Toolset change failed: current toolset state is not eligible; no "
                            "action was taken.")
        try:
            code, _stdout, _stderr = self._run_bounded(
                [binary, "-p", profile, "tools", verb, row["name"], "--platform", "cli"],
                self.resource_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            code = None
        post = self._load_tools_state(binary, profile)
        post_row = next((item for item in post.get("rows", ())
                         if item["name"] == row["name"]), None) if post.get("available") else None
        if post_row is None or post_row["status"] != wanted:
            return _message(f"Toolset {verb} failed: the change could not be verified; check "
                            "Hermes tools configuration manually.")
        self._apply_tools_state(post)
        extra = " Hermes CLI reported an error." if code not in (0, None) else ""
        return _message(f"Toolset {row['name']} {wanted.lower()} for {profile_note} (CLI "
                        f"platform) and verified. Running sessions were not changed.{extra}")

    def _apply_mcp_toggle(self, binary: str, action_id: str, choice_id: str) -> str:
        profile, current_profile = self._resource_profile_context()
        profile_note = self._resource_notice_profile(profile, current_profile)
        verb = "enable" if action_id == ENABLE_MCP_ACTION else "disable"
        wanted = True if action_id == ENABLE_MCP_ACTION else False
        fresh = self._load_mcp_state(binary, profile)
        if not fresh.get("available"):
            return _message("MCP server change failed: server list could not be revalidated; "
                            "no action was taken.")
        row = next((item for item in fresh["rows"] if item["name"] == choice_id), None)
        if row is None:
            return _message("MCP server change failed: selected server is no longer configured; "
                            "no action was taken.")
        if row["enabled"] == wanted:
            self._apply_mcp_state(fresh)
            return _message(f"MCP server {row['name']} is already {verb}d for {profile_note}.")
        if row["enabled"] != (not wanted):
            return _message("MCP server change failed: current configured state is not eligible; "
                            "no action was taken.")
        try:
            code, _stdout, _stderr = self._run_bounded(
                [binary, "-p", profile, "mcp", verb, row["name"]],
                self.resource_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            code = None
        post = self._load_mcp_state(binary, profile)
        post_row = next((item for item in post.get("rows", ())
                         if item["name"] == row["name"]), None) if post.get("available") else None
        if post_row is None or post_row["enabled"] != wanted:
            return _message(f"MCP server {verb} failed: the change could not be verified; check "
                            "Hermes mcp_servers configuration manually.")
        with self._mcp_lock:
            previous = {item["name"]: item.get("tools", "Unavailable")
                        for item in self._mcp_catalog}
        rows = []
        for item in post["rows"]:
            row_copy = dict(item)
            if previous.get(row_copy["name"]) not in (None, "Unavailable"):
                row_copy["tools"] = previous[row_copy["name"]]
            rows.append(row_copy)
        post = dict(post)
        post["rows"] = tuple(rows)
        self._apply_mcp_state(post)
        extra = " Hermes CLI reported an error." if code not in (0, None) else ""
        return _message(f"MCP server {row['name']} {verb}d for {profile_note} and verified. "
                        "Configuration only: no server was started or stopped and running "
                        f"sessions were not changed.{extra}")

    def _resource_action_worker(self, binary: str, action_id: str, choice_id: str,
                                notice_token: int | None = None) -> None:
        notice = None
        try:
            if action_id in SKILL_TOGGLE_ACTIONS:
                notice = self._apply_skill_toggle(binary, action_id, choice_id)
            elif action_id in TOOL_TOGGLE_ACTIONS:
                notice = self._apply_tool_toggle(binary, action_id, choice_id)
            elif action_id in MCP_TOGGLE_ACTIONS:
                notice = self._apply_mcp_toggle(binary, action_id, choice_id)
        except Exception:
            notice = _message("Resource change failed unexpectedly; state could not be verified.")
        finally:
            with self._resource_action_lock:
                self._resource_action_running = False
            if notice is None:
                notice = _message("Resource change failed unexpectedly; state could not be verified.")
            self._publish_notice(notice, notice_token)
            self._checked = float("-inf")

    def _skill_inventory(self, action_id: str, *, resource_busy: bool | None = None) -> ChoiceInventory:
        with self._skills_lock:
            if not self._skills_loaded or not self._skills_available:
                return ChoiceInventory((), False, False)
            loading = self._skills_loading
            rows = list(self._skills_catalog)
            truncated = self._skills_truncated
            disabled_state = self._skills_disabled_state
        if action_id == ENABLE_SKILL_ACTION:
            rows = [row for row in rows if row["status"] == "Disabled" and not row["essential"]]
        elif action_id == DISABLE_SKILL_ACTION:
            rows = [row for row in rows if row["status"] == "Enabled" and not row["essential"]]
        target = self._resource_target_note(*self._resource_profile_context())
        choices = []
        for row in rows[:MAX_RESOURCE_CHOICES]:
            identifier, detail, group = _res.skill_choice(row)
            label = row["name"]
            if identifier != row["name"]:
                label = f"{row['name']} ({identifier})"
            choices.append(Choice(identifier, _clean_text(label, 80) or row["name"],
                                  _clean_text(detail + target, 240) or "", group))
        truncated_choices = len(rows) > MAX_RESOURCE_CHOICES
        if truncated_choices:
            remaining = len(rows) - MAX_RESOURCE_CHOICES
            choices.append(Choice("__truncated__",
                                  f"{remaining} more not shown (limit {MAX_RESOURCE_CHOICES})",
                                  "Narrow the search or refresh the list.", ""))
        if resource_busy is None:
            with self._resource_action_lock:
                resource_busy = self._resource_action_running
        available = not resource_busy and not loading
        complete = (available and not truncated and not truncated_choices
                    and disabled_state == "ok")
        return ChoiceInventory(tuple(choices), available, complete)

    def _skill_choices(self, action_id: str) -> tuple[Choice, ...]:
        return self._skill_inventory(action_id).choices

    def _tool_inventory(self, action_id: str, *, resource_busy: bool | None = None) -> ChoiceInventory:
        with self._tools_lock:
            if not self._tools_loaded or not self._tools_available:
                return ChoiceInventory((), False, False)
            loading = self._tools_loading
            rows = list(self._tools_catalog)
            truncated = self._tools_truncated
        if action_id == ENABLE_TOOL_ACTION:
            rows = [row for row in rows if row["status"] == "Disabled"]
        elif action_id == DISABLE_TOOL_ACTION:
            rows = [row for row in rows if row["status"] == "Enabled"]
        target = self._resource_target_note(*self._resource_profile_context())
        choices = []
        for row in rows[:MAX_RESOURCE_CHOICES]:
            identifier, detail, group = _res.tool_choice(row)
            choices.append(Choice(identifier, _clean_text(identifier, 80) or identifier,
                                  _clean_text(detail + target, 240) or "", group))
        truncated_choices = len(rows) > MAX_RESOURCE_CHOICES
        if truncated_choices:
            remaining = len(rows) - MAX_RESOURCE_CHOICES
            choices.append(Choice("__truncated__",
                                  f"{remaining} more not shown (limit {MAX_RESOURCE_CHOICES})",
                                  "Narrow the search or refresh the list.", ""))
        if resource_busy is None:
            with self._resource_action_lock:
                resource_busy = self._resource_action_running
        available = not resource_busy and not loading
        complete = available and not truncated and not truncated_choices
        return ChoiceInventory(tuple(choices), available, complete)

    def _tool_choices(self, action_id: str) -> tuple[Choice, ...]:
        return self._tool_inventory(action_id).choices

    def _mcp_inventory(self, action_id: str, *, resource_busy: bool | None = None) -> ChoiceInventory:
        with self._mcp_lock:
            if not self._mcp_loaded or not self._mcp_available:
                return ChoiceInventory((), False, False)
            loading = self._mcp_loading
            rows = list(self._mcp_catalog)
            truncated = self._mcp_truncated
        if action_id == ENABLE_MCP_ACTION:
            rows = [row for row in rows if not row["enabled"]]
        elif action_id == DISABLE_MCP_ACTION:
            rows = [row for row in rows if row["enabled"]]
        target = self._resource_target_note(*self._resource_profile_context())
        choices = []
        for row in rows[:MAX_RESOURCE_CHOICES]:
            identifier, detail, group = _res.mcp_choice(row)
            choices.append(Choice(identifier, _clean_text(identifier, 80) or identifier,
                                  _clean_text(detail + target, 240) or "", group))
        truncated_choices = len(rows) > MAX_RESOURCE_CHOICES
        if truncated_choices:
            remaining = len(rows) - MAX_RESOURCE_CHOICES
            choices.append(Choice("__truncated__",
                                  f"{remaining} more not shown (limit {MAX_RESOURCE_CHOICES})",
                                  "Narrow the search or refresh the list.", ""))
        if resource_busy is None:
            with self._resource_action_lock:
                resource_busy = self._resource_action_running
        available = not resource_busy and not loading
        complete = available and not truncated and not truncated_choices
        return ChoiceInventory(tuple(choices), available, complete)

    def _mcp_choices(self, action_id: str) -> tuple[Choice, ...]:
        return self._mcp_inventory(action_id).choices

    @staticmethod
    def _valid_resource_choice_id(action_id: str, choice_id: str) -> bool:
        if not isinstance(choice_id, str) or not choice_id or len(choice_id) > 160:
            return False
        if any(not ch.isprintable() or ch.isspace() for ch in choice_id):
            return False
        if choice_id.startswith("-"):
            return False
        if action_id in SKILLS_CHOICE_ACTIONS:
            return bool(_res._SKILL_NAME.fullmatch(choice_id))
        if action_id in TOOLS_CHOICE_ACTIONS:
            return bool(_res._TOOL_NAME.fullmatch(choice_id))
        if action_id in MCP_CHOICE_ACTIONS:
            return bool(_res._MCP_NAME.fullmatch(choice_id))
        return False

    def _invoke_resource_selection(self, action_id: str, choice_id: str) -> Result:
        if not self._valid_resource_choice_id(action_id, choice_id):
            return Result(False, "Invalid resource selection.")
        if action_id == SELECT_SKILL_ACTION:
            with self._skills_lock:
                loaded, available = self._skills_loaded, self._skills_available
                rows = self._skills_catalog
            if not loaded:
                return Result(False, "Skills are still loading; try again.")
            if not available:
                return Result(False, "Skills are unavailable.")
            row = next((item for item in rows if item["id"] == choice_id), None)
            if row is None:
                return Result(False, "Skill was not found.")
            with self._skills_lock:
                self._selected_skill_name = choice_id
            self._checked = float("-inf")
            return Result(True, _message(f"Skill inspected: {row['name']}."))
        if action_id == SELECT_TOOL_ACTION:
            with self._tools_lock:
                loaded, available = self._tools_loaded, self._tools_available
                rows = self._tools_catalog
            if not loaded:
                return Result(False, "Tools are still loading; try again.")
            if not available:
                return Result(False, "Tools are unavailable.")
            row = next((item for item in rows if item["name"] == choice_id), None)
            if row is None:
                return Result(False, "Toolset was not found.")
            with self._tools_lock:
                self._selected_tool_name = choice_id
            self._checked = float("-inf")
            return Result(True, _message(f"Toolset inspected: {row['name']}."))
        with self._mcp_lock:
            loaded, available = self._mcp_loaded, self._mcp_available
            rows = self._mcp_catalog
        if not loaded:
            return Result(False, "MCP servers are still loading; try again.")
        if not available:
            return Result(False, "MCP servers are unavailable.")
        row = next((item for item in rows if item["name"] == choice_id), None)
        if row is None:
            return Result(False, "MCP server was not found.")
        with self._mcp_lock:
            self._selected_mcp_name = choice_id
        self._checked = float("-inf")
        return Result(True, _message(f"MCP server inspected: {row['name']}."))

    def _invoke_resource_toggle(self, action_id: str, choice_id: str) -> Result:
        if not self._valid_resource_choice_id(action_id, choice_id):
            return Result(False, "Invalid resource selection.")
        binary = self._resolve_binary()
        if binary is None:
            return Result(False, "Hermes CLI is unavailable.")
        if not private_path(self._home(), stat.S_ISDIR):
            return Result(False, "Hermes profile data is unavailable.")
        if action_id in SKILL_TOGGLE_ACTIONS:
            with self._skills_lock:
                loaded, available = self._skills_loaded, self._skills_available
                rows = self._skills_catalog
            if not loaded:
                return Result(False, "Skills are still loading; try again.")
            if not available:
                return Result(False, "Skills are unavailable.")
            row = next((item for item in rows if item["id"] == choice_id), None)
            if row is None:
                return Result(False, "Skill was not found.")
            if action_id == ENABLE_SKILL_ACTION:
                if row["status"] != "Disabled":
                    return Result(False, "Only disabled skills can be enabled.")
            else:
                if row["essential"]:
                    return Result(False, "Essential skills cannot be disabled.")
                if row["status"] != "Enabled":
                    return Result(False, "Only enabled skills can be disabled.")
            target = row["name"]
            verb_text = "Enabling" if action_id == ENABLE_SKILL_ACTION else "Disabling"
        elif action_id in TOOL_TOGGLE_ACTIONS:
            with self._tools_lock:
                loaded, available = self._tools_loaded, self._tools_available
                rows = self._tools_catalog
            if not loaded:
                return Result(False, "Tools are still loading; try again.")
            if not available:
                return Result(False, "Tools are unavailable.")
            row = next((item for item in rows if item["name"] == choice_id), None)
            if row is None:
                return Result(False, "Toolset was not found.")
            if action_id == ENABLE_TOOL_ACTION and row["status"] != "Disabled":
                return Result(False, "Only disabled toolsets can be enabled.")
            if action_id == DISABLE_TOOL_ACTION and row["status"] != "Enabled":
                return Result(False, "Only enabled toolsets can be disabled.")
            target = row["name"]
            verb_text = "Enabling" if action_id == ENABLE_TOOL_ACTION else "Disabling"
        else:
            with self._mcp_lock:
                loaded, available = self._mcp_loaded, self._mcp_available
                rows = self._mcp_catalog
            if not loaded:
                return Result(False, "MCP servers are still loading; try again.")
            if not available:
                return Result(False, "MCP servers are unavailable.")
            row = next((item for item in rows if item["name"] == choice_id), None)
            if row is None:
                return Result(False, "MCP server was not found.")
            if action_id == ENABLE_MCP_ACTION and row["enabled"]:
                return Result(False, "Only disabled MCP servers can be enabled.")
            if action_id == DISABLE_MCP_ACTION and not row["enabled"]:
                return Result(False, "Only enabled MCP servers can be disabled.")
            target = row["name"]
            verb_text = "Enabling" if action_id == ENABLE_MCP_ACTION else "Disabling"
        with self._resource_action_lock:
            if self._resource_action_running:
                return Result(False, "A skill, tool or MCP change is already in progress.")
            self._resource_action_running = True
            pending = _message(f"{verb_text} {target} and verifying...")
            token = self._begin_notice(pending)
            thread = threading.Thread(
                target=self._resource_action_worker,
                args=(binary, action_id, choice_id, token),
                name="menumenu-hermes-resource-action", daemon=True)
            self._resource_action_thread = thread
        try:
            thread.start()
        except Exception:
            with self._resource_action_lock:
                self._resource_action_running = False
            self._publish_notice("Resource change failed to start; no action was taken.", token)
            self._checked = float("-inf")
            return Result(False, "Resource change could not be started.")
        self._checked = float("-inf")
        return Result(True, pending)

    def choice_inventory(self, action_id: str) -> ChoiceInventory:
        if action_id in JOB_CHOICE_ACTIONS:
            return self._job_inventory(action_id)
        if action_id in SKILLS_CHOICE_ACTIONS:
            return self._skill_inventory(action_id)
        if action_id in TOOLS_CHOICE_ACTIONS:
            return self._tool_inventory(action_id)
        if action_id in MCP_CHOICE_ACTIONS:
            return self._mcp_inventory(action_id)
        if action_id == RESUME_SESSION_ACTION:
            return self._resume_session_inventory()
        if action_id == SELECT_SESSION_ACTION:
            return self._session_inventory()
        if action_id in PROFILES_CHOICE_ACTIONS:
            return self._profile_inventory()
        if action_id not in MODEL_CHOICE_ACTIONS:
            return ChoiceInventory((), False, False)
        return self._inventory_inventory()

    def choices(self, action_id: str) -> tuple[Choice, ...]:
        if action_id in JOB_CHOICE_ACTIONS:
            return self._job_choices(action_id)
        if action_id in SKILLS_CHOICE_ACTIONS:
            return self._skill_choices(action_id)
        if action_id in TOOLS_CHOICE_ACTIONS:
            return self._tool_choices(action_id)
        if action_id in MCP_CHOICE_ACTIONS:
            return self._mcp_choices(action_id)
        if action_id == RESUME_SESSION_ACTION:
            return self._resume_session_choices()
        if action_id == SELECT_SESSION_ACTION:
            return self._session_choices()
        if action_id in PROFILES_CHOICE_ACTIONS:
            return self._profile_choices()
        if action_id not in MODEL_CHOICE_ACTIONS:
            return ()
        return self._inventory_choices()

    def _config_get_model(self, binary: str, profile: str | None = None):
        profile = profile or self._resource_profile()
        try:
            result = self._run_bounded([binary, "-p", profile, "config", "get", "model",
                                        "--json"], self.model_command_timeout, self.output_limit)
        except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
            return "unavailable", None
        return _probe_status(result)

    def _run_config_set(self, binary: str, key: str, value: str,
                        profile: str | None = None):
        if key not in {"model.default", "model.provider", "model.base_url", "model.api_mode"}:
            raise ValueError("Unsupported configuration key.")
        if not isinstance(value, str) or len(value) > 500:
            raise ValueError("Invalid configuration value.")
        if any(not ch.isprintable() or ch.isspace() for ch in value):
            raise ValueError("Invalid configuration value.")
        profile = profile or self._resource_profile()
        return self._run_bounded([binary, "-p", profile, "config", "set", key, value],
                                 self.model_command_timeout, self.output_limit)

    def _run_config_unset(self, binary: str, key: str, profile: str | None = None):
        if key not in {"model.default", "model.provider", "model.base_url", "model.api_mode"}:
            raise ValueError("Unsupported configuration key.")
        profile = profile or self._resource_profile()
        return self._run_bounded([binary, "-p", profile, "config", "unset", key],
                                 self.model_command_timeout, self.output_limit)

    @staticmethod
    def _plausible_own_failure_state(config: dict, old: dict, *, provider_changed: bool,
                                     default_changed: bool, target_provider: str,
                                     target_model: str, route_values: dict,
                                     default_attempted: bool) -> bool:
        """Whether a post-failure config is explainable by our own writes only."""
        fields, old_fields = config["fields"], old["fields"]
        if not _model_field_equal(fields["default"], old_fields["default"]):
            allowed_default = (default_attempted and fields["default"]["kind"] == "set"
                               and fields["default"]["value"] == target_model)
            if not (default_changed and allowed_default):
                return False
        if not _model_field_equal(fields["provider"], old_fields["provider"]):
            allowed_provider = (fields["provider"]["kind"] == "set"
                                and isinstance(fields["provider"]["value"], str)
                                and fields["provider"]["value"].lower()
                                == target_provider.lower())
            if not (provider_changed and allowed_provider):
                return False
        for key in ("base_url", "api_mode"):
            actual, previous = fields[key], old_fields[key]
            if _model_field_equal(actual, previous):
                continue
            if not provider_changed:
                return False
            if actual["kind"] in {"missing", "null", "empty"}:
                continue
            if actual["kind"] == "set" and actual["value"] in route_values.get(key, set()):
                continue
            return False
        return True

    def _restore_model_config(self, binary: str, old: dict, *, provider_changed: bool,
                              default_changed: bool, expected_current: dict,
                              profile: str | None = None) -> str:
        """Restore only fields our change touched, with concurrent-change detection.

        Returns ``verified``, ``concurrent`` or ``uncertain``.
        """
        profile = profile or self._resource_profile()
        order = []
        if default_changed:
            order.append("default")
        if provider_changed:
            order.extend(("provider", "base_url", "api_mode"))
        state, value = self._config_get_model(binary, profile)
        if state != "ok":
            return "uncertain"
        actual = _extract_model_config(value)
        if _model_config_signature(actual) != _model_config_signature(expected_current):
            return "concurrent"
        expected_fields = {key: dict(actual["fields"][key]) for key in _MODEL_CONFIG_KEYS}
        for key in order:
            desired = old["fields"][key]
            if _model_field_equal(expected_fields[key], desired):
                continue
            full_key = f"model.{key}"
            try:
                if desired["kind"] == "missing":
                    self._run_config_unset(binary, full_key, profile)
                elif desired["kind"] == "null":
                    self._run_config_set(binary, full_key, "null", profile)
                elif desired["kind"] == "empty":
                    self._run_config_set(binary, full_key, "", profile)
                elif desired["kind"] == "set":
                    self._run_config_set(binary, full_key, desired["value"], profile)
                else:
                    return "uncertain"
            except (OSError, ValueError, TimeoutError, subprocess.SubprocessError):
                return "uncertain"
            expected_fields[key] = dict(desired)
            state, value = self._config_get_model(binary, profile)
            if state != "ok":
                return "uncertain"
            actual = _extract_model_config(value)
            if _model_fields_signature(actual["fields"]) == _model_fields_signature(expected_fields):
                continue
            differing = [name for name in _MODEL_CONFIG_KEYS
                         if not _model_field_equal(actual["fields"][name],
                                                   expected_fields[name])]
            if differing == [key]:
                return "uncertain"
            return "concurrent"
        state, value = self._config_get_model(binary, profile)
        if state != "ok":
            return "uncertain"
        final = _extract_model_config(value)
        if _model_config_signature(final) == _model_config_signature(old):
            return "verified"
        if _model_fields_signature(final["fields"]) == _model_fields_signature(expected_fields):
            return "uncertain"
        return "concurrent"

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
        profile = self._resource_profile()
        state, value = self._config_get_model(binary, profile)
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
        restorable, why = _model_change_restorable(current, provider_changed, default_changed)
        if not restorable:
            return (False, _message(f"Model change not applied: {why}; use the native hermes "
                                    "model picker."), None)
        state_check, value_check = self._config_get_model(binary, profile)
        if state_check != "ok":
            return False, "Model change not applied: configuration could not be re-read.", None
        if _model_config_signature(_extract_model_config(value_check)) \
                != _model_config_signature(current):
            return (False, "Model change not applied: configuration changed externally while "
                           "preparing the change.", None)
        route_values = {"base_url": set(), "api_mode": set()}
        for key in ("base_url", "api_mode"):
            field = current["fields"][key]
            if field["kind"] == "set":
                route_values[key].add(field["value"])
        default_attempted = False
        try:
            if provider_changed:
                code, _stdout, _stderr = self._run_config_set(
                    binary, "model.provider", target_provider, profile)
                if code != 0:
                    raise RuntimeError("provider set failed")
                state2, value2 = self._config_get_model(binary, profile)
                if state2 != "ok":
                    raise RuntimeError("provider verification failed")
                now = _extract_model_config(value2)
                for key in ("base_url", "api_mode"):
                    field = now["fields"][key]
                    if field["kind"] == "set":
                        route_values[key].add(field["value"])
                if (now["provider"] or "").lower() != target_provider.lower():
                    raise RuntimeError("provider verification failed")
                if current["base_url"] is not None and now["base_url"] == current["base_url"]:
                    raise RuntimeError("previous endpoint would remain active")
                if (current["api_mode"] is not None and current["base_url"] is None
                        and now["api_mode"] == current["api_mode"]):
                    raise RuntimeError("previous API mode would remain active")
            if default_changed:
                default_attempted = True
                code, _stdout, _stderr = self._run_config_set(
                    binary, "model.default", target_model, profile)
                if code != 0:
                    raise RuntimeError("default model set failed")
            state3, value3 = self._config_get_model(binary, profile)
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
            reason = str(exc) if isinstance(exc, RuntimeError) else "configuration command failed"
            fail_state, fail_value = self._config_get_model(binary, profile)
            if fail_state != "ok":
                recovery = ("recovery could not be verified; check Hermes configuration "
                            "manually.")
            else:
                current_fail = _extract_model_config(fail_value)
                if not self._plausible_own_failure_state(
                        current_fail, current, provider_changed=provider_changed,
                        default_changed=default_changed, target_provider=target_provider,
                        target_model=target_model, route_values=route_values,
                        default_attempted=default_attempted):
                    recovery = ("concurrent external configuration change detected; recovery "
                                "was not attempted to avoid overwriting external changes; "
                                "check Hermes configuration manually.")
                else:
                    restored = self._restore_model_config(
                        binary, current, provider_changed=provider_changed,
                        default_changed=default_changed, expected_current=current_fail,
                        profile=profile)
                    if restored == "verified":
                        recovery = "previous configuration restored and verified."
                    elif restored == "concurrent":
                        recovery = ("concurrent external configuration change detected during "
                                    "rollback; recovery was not attempted further; check Hermes "
                                    "configuration manually.")
                    else:
                        recovery = ("recovery could not be verified; check Hermes configuration "
                                    "manually.")
            return False, _message(f"Model change failed: {reason}; {recovery}"), None

    def _apply_worker(self, binary: str, provider: str, model: str,
                      notice_token: int | None = None) -> None:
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
        self._publish_notice(notice, notice_token)
        self._checked = float("-inf")

    @staticmethod
    def _job_action_eligible(action_id: str, status: str) -> bool:
        if action_id == ENABLE_JOB_ACTION:
            return status == "Disabled"
        if action_id == DISABLE_JOB_ACTION:
            return status == "Enabled"
        if action_id == RUN_JOB_ACTION:
            return status == "Enabled"
        return False

    @staticmethod
    def _job_action_pre_state(raw_job: dict) -> dict:
        return {
            "status": _job_status(raw_job)[0],
            "last_run": _parse_iso_epoch(raw_job.get("last_run_at")),
            "manual_run": _parse_iso_epoch(raw_job.get("manual_run_at")),
            "next_run": _parse_iso_epoch(raw_job.get("next_run_at")),
            "next_raw": raw_job.get("next_run_at"),
        }

    def _refresh_jobs_cache_after_action(self) -> None:
        try:
            state = _read_jobs_store(self._home(), time.time())
        except Exception:
            state = {"values": {key: "Unavailable" for key in JOBS_STATE_IDS},
                     "jobs": (), "available": False}
        with self._jobs_lock:
            self._jobs_values = {key: state["values"].get(key, "Unavailable")
                                 for key in JOBS_STATE_IDS}
            self._jobs_catalog = state["jobs"]
            self._jobs_available = bool(state["available"])
            self._jobs_total = int(state.get("total_jobs", len(state["jobs"])) or 0)
            self._jobs_truncated = int(state.get("truncated_jobs", 0) or 0)
            self._jobs_invalid = int(state.get("invalid_jobs", 0) or 0)
            self._jobs_loaded = True
            self._jobs_loading = False
            self._jobs_checked = time.monotonic()

    def _manual_execution_rows(self, home: Path, job_id: str, started_epoch: float,
                               pre_ids: set[str]) -> tuple[str, list[dict], bool]:
        """Return new manual (non-scheduled, non-missed) execution rows and whether
        a new scheduled occurrence was also observed (which must not be attributed
        to our manual request)."""
        ledger = _read_execution_ledger(home, time.time())
        if ledger["state"] == "unavailable":
            return "unavailable", [], False
        manual_rows = []
        scheduled_seen = False
        for row in ledger["rows"]:
            if row["job_id"] != job_id:
                continue
            if row["id"] and row["id"] in pre_ids:
                continue
            if row["claim_epoch"] is None or row["claim_epoch"] < started_epoch - 2.0:
                continue
            if row["status"] == "missed":
                continue
            if row.get("scheduled_instant"):
                scheduled_seen = True
                continue
            manual_rows.append(row)
        return ledger["state"], manual_rows, scheduled_seen

    def _classify_run_outcome(self, post_job: dict, pre: dict, home: Path, job_id: str,
                              started_epoch: float, code: int, name: str,
                              pre_ids: set[str]) -> str:
        _state, manual_rows, scheduled_seen = self._manual_execution_rows(
            home, job_id, started_epoch, pre_ids)
        if manual_rows:
            row = manual_rows[0]
            status = row["status"]
            delivery = row.get("delivery")
            if status == "completed":
                if delivery == "failed":
                    return _message("Scheduled job ran and completed, but delivery failed; "
                                    f"see last execution/errors: {name}.")
                if delivery == "queued":
                    return _message("Scheduled job ran and completed; delivery is still "
                                    f"pending: {name}.")
                return _message(f"Scheduled job ran and completed successfully: {name}.")
            if status in {"claimed", "running"}:
                return _message(f"Scheduled job run observed in progress: {name}.")
            if status == "failed":
                return _message("Scheduled job run observed but failed; see last "
                                f"execution/errors: {name}.")
            if status in {"cancelled", "unknown"}:
                return _message(f"Scheduled job run observed but status is {status}; "
                                f"see last execution/errors: {name}.")
            return _message(f"Scheduled job run observed with status {status}; check Hermes "
                            "scheduled jobs manually.")
        post_manual = _parse_iso_epoch(post_job.get("manual_run_at"))
        trigger_accepted = False
        if (post_manual is not None and post_manual >= started_epoch - 2.0
                and (pre["manual_run"] is None
                     or abs(post_manual - pre["manual_run"]) > 0.5)):
            trigger_accepted = True
        if not trigger_accepted:
            post_next = _parse_iso_epoch(post_job.get("next_run_at"))
            if (post_next is not None and started_epoch - 2.0 <= post_next <= started_epoch + 10.0
                    and post_job.get("next_run_at") != pre["next_raw"]
                    and (pre["next_run"] is None
                         or abs(post_next - pre["next_run"]) > 0.5)):
                trigger_accepted = True
        if trigger_accepted:
            if code == 0:
                return _message("Scheduled job run accepted for the next scheduler tick: "
                                f"{name}.")
            return _message("Scheduled job run accepted for the next scheduler tick, but "
                            f"Hermes CLI reported an error: {name}.")
        if scheduled_seen:
            return _message("Scheduled job run outcome could not be confirmed (a scheduled "
                            "execution occurred but was not attributed to this manual "
                            "request); check Hermes scheduled jobs manually.")
        if code != 0:
            return _message("Scheduled job action failed: Hermes CLI returned an error.")
        return _message("Scheduled job run outcome could not be confirmed; check Hermes "
                        "scheduled jobs manually.")

    @staticmethod
    def _classify_toggle_outcome(action_id: str, post_job: dict, code: int, name: str) -> str:
        status, _terminal = _job_status(post_job)
        wanted = "Enabled" if action_id == ENABLE_JOB_ACTION else "Disabled"
        word = "enabled" if action_id == ENABLE_JOB_ACTION else "disabled"
        if status == wanted:
            if code == 0:
                return _message(f"Scheduled job {word} and verified: {name}.")
            return _message(f"Scheduled job {word} and verified, but Hermes CLI reported "
                            "an error; see last execution/errors.")
        if code != 0:
            return _message("Scheduled job action failed: Hermes CLI returned an error.")
        return _message("Scheduled job action result could not be verified; check Hermes "
                        "scheduled jobs manually.")

    def _job_action_worker(self, binary: str, action_id: str, job_id: str,
                           notice_token: int | None = None) -> None:
        notice = None
        try:
            verb = {ENABLE_JOB_ACTION: "resume", DISABLE_JOB_ACTION: "pause",
                    RUN_JOB_ACTION: "run"}[action_id]
            timeout = (self.job_run_timeout if action_id == RUN_JOB_ACTION
                       else self.job_command_timeout)
            profile = self._resource_profile()
            ok, records, _total = _read_jobs_raw(self._home())
            raw_job = next((item for item in records if item.get("id") == job_id), None) \
                if ok else None
            safe = _safe_job_record(raw_job) if isinstance(raw_job, dict) else None
            if not ok or raw_job is None or safe is None:
                notice = _message("Scheduled job selection is no longer valid (removed or "
                                  "changed); no action was taken.")
            else:
                status, _terminal = _job_status(raw_job)
                if not self._job_action_eligible(action_id, status):
                    notice = _message(f"Scheduled job selection is no longer valid "
                                      f"({safe['name']} is now {status}); no action was taken.")
                else:
                    pre = self._job_action_pre_state(raw_job)
                    pre_ledger = _read_execution_ledger(self._home(), time.time())
                    pre_ids = {row["id"] for row in pre_ledger.get("rows", [])
                               if row["job_id"] == job_id and row["id"]}
                    started_epoch = time.time()
                    try:
                        code, _stdout, _stderr = self._run_bounded(
                            [binary, "-p", profile, "cron", verb, job_id], timeout,
                            self.output_limit)
                    except TimeoutError:
                        notice = _message("Scheduled job action failed: Hermes CLI timed out; "
                                          "state could not be verified.")
                    except (OSError, ValueError, subprocess.SubprocessError):
                        notice = _message("Scheduled job action failed: Hermes CLI could not "
                                          "be run.")
                    else:
                        ok2, records2, _total2 = _read_jobs_raw(self._home())
                        post_job = next((item for item in records2
                                         if item.get("id") == job_id), None) if ok2 else None
                        if action_id == RUN_JOB_ACTION:
                            if post_job is None:
                                notice = _message("Scheduled job run outcome could not be "
                                                  "confirmed (job record unavailable after the "
                                                  "command); check Hermes scheduled jobs "
                                                  "manually.")
                            else:
                                notice = self._classify_run_outcome(
                                    post_job, pre, self._home(), job_id, started_epoch, code,
                                    safe["name"], pre_ids)
                        elif post_job is None:
                            notice = _message("Scheduled job action result could not be "
                                              "verified; check Hermes scheduled jobs manually.")
                        else:
                            notice = self._classify_toggle_outcome(
                                action_id, post_job, code, safe["name"])
        except Exception:
            notice = _message("Scheduled job action failed unexpectedly; state could not be "
                              "verified.")
        finally:
            try:
                self._refresh_jobs_cache_after_action()
            except Exception:
                pass
            with self._job_action_lock:
                self._job_action_running = False
            if notice is None:
                notice = _message("Scheduled job action failed unexpectedly; state could not "
                                  "be verified.")
            self._publish_notice(notice, notice_token)
            self._checked = float("-inf")

    def _invoke_job_choice(self, action_id: str, choice_id: str) -> Result:
        if not isinstance(choice_id, str) or len(choice_id) > MAX_JOB_ID \
                or not JOB_ID_PATTERN.fullmatch(choice_id):
            return Result(False, "Invalid scheduled job selection.")
        binary = self._resolve_binary()
        if binary is None:
            return Result(False, "Hermes CLI is unavailable.")
        with self._jobs_lock:
            loaded = self._jobs_loaded
            available = self._jobs_available
            jobs = self._jobs_catalog
        if not loaded:
            return Result(False, "Scheduled jobs are still loading; try again.")
        if not available:
            return Result(False, "Scheduled jobs are unavailable.")
        job = next((item for item in jobs if item["id"] == choice_id), None)
        if job is None:
            return Result(False, "Scheduled job was not found.")
        if not self._job_action_eligible(action_id, job["status"]):
            if action_id == ENABLE_JOB_ACTION:
                return Result(False, "Only disabled jobs can be enabled.")
            if action_id == DISABLE_JOB_ACTION:
                return Result(False, "Only enabled jobs can be disabled.")
            return Result(False, "Only enabled jobs can be run now; enable the job first.")
        with self._job_action_lock:
            if self._job_action_running:
                return Result(False, "A scheduled job action is already in progress.")
            self._job_action_running = True
            verb_text = {ENABLE_JOB_ACTION: "Enabling",
                         DISABLE_JOB_ACTION: "Disabling",
                         RUN_JOB_ACTION: "Triggering run for"}[action_id]
            pending = _message(f"{verb_text} scheduled job {job['name']} and verifying...")
            token = self._begin_notice(pending)
            thread = threading.Thread(
                target=self._job_action_worker,
                args=(binary, action_id, choice_id, token),
                name="menumenu-hermes-job-action", daemon=True)
            self._job_action_thread = thread
        try:
            thread.start()
        except Exception:
            with self._job_action_lock:
                self._job_action_running = False
            self._publish_notice("Scheduled job action failed to start; no action was taken.",
                                 token)
            self._checked = float("-inf")
            return Result(False, "Scheduled job action could not be started.")
        self._checked = float("-inf")
        return Result(True, pending)

    @_synchronized_adapter_call
    def invoke_choice(self, action_id: str, choice_id: str) -> Result:
        if action_id in JOB_CHOICE_ACTIONS:
            return self._invoke_job_choice(action_id, choice_id)
        if action_id in RESOURCE_SELECT_ACTIONS:
            return self._invoke_resource_selection(action_id, choice_id)
        if action_id in RESOURCE_TOGGLE_ACTIONS:
            return self._invoke_resource_toggle(action_id, choice_id)
        if action_id == RESUME_SESSION_ACTION:
            return self._invoke_resume_session(choice_id)
        if action_id == SELECT_SESSION_ACTION:
            return self._invoke_session_selection(choice_id)
        if action_id in PROFILES_CHOICE_ACTIONS:
            return self._invoke_profile_selection(choice_id)
        if action_id not in MODEL_CHOICE_ACTIONS:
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
            notice = _message(f"Applying default model {model} ({provider}) and verifying...")
            token = self._begin_notice(notice)
            thread = threading.Thread(target=self._apply_worker,
                                      args=(binary, provider, model, token),
                                      name="menumenu-hermes-apply-model", daemon=True)
            self._apply_thread = thread
        try:
            thread.start()
        except Exception:
            with self._model_lock:
                self._apply_running = False
                self._apply_thread = None
            self._publish_notice("Model change failed to start; no change was attempted.",
                                 token)
            self._checked = float("-inf")
            return Result(False, "Model change could not be started.")
        self._checked = float("-inf")
        return Result(True, notice)

    # ── adapter contract ─────────────────────────────────────────────────

    def _discover(self, now: float) -> Snapshot:
        notice, notice_revision = self._notice_snapshot()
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
        if (gateway is not None or binary is not None) and self.auto_refresh_sessions \
                and database is not None:
            self._start_sessions_refresh(database)
        sessions_values = self._sessions_display_values(database is not None)
        home_private = private_path(self._home(), stat.S_ISDIR)
        terminal_ready = self._resolve_terminal_info() is not None
        terminal_status = self._terminal_status_value()
        if (gateway is not None or binary is not None) and self.auto_refresh_profiles \
                and home_private:
            self._start_profiles_refresh()
        profiles_values = self._profiles_display_values(home_private)
        if home_private and self.auto_refresh_skills:
            self._start_skills_refresh()
        skills_values = self._skills_display_values(home_private)
        if binary is not None and home_private and self.auto_refresh_tools:
            self._start_tools_refresh(now, binary)
        tools_values = self._tools_display_values(home_private)
        if binary is not None and home_private and self.auto_refresh_mcp:
            self._start_mcp_refresh(now, binary)
        mcp_values = self._mcp_display_values(home_private)
        cron_present = False
        if home_private:
            try:
                (self._home() / "cron").lstat()
                cron_present = True
            except OSError:
                cron_present = False
        if (gateway is not None or binary is not None) and self.auto_refresh_jobs \
                and home_private:
            if cron_present:
                self._start_jobs_refresh()
            else:
                with self._jobs_lock:
                    if not self._jobs_loading:
                        self._jobs_values = _empty_jobs_values()
                        self._jobs_catalog = ()
                        self._jobs_available = True
                        self._jobs_loaded = True
                        self._jobs_checked = now
        jobs_values = self._jobs_display_values(home_private)
        job_actions = self._available_job_actions() if binary else set()
        resource_actions = self._resource_actions_enabled(binary, home_private)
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
                "hermes_terminal_status": terminal_status,
                "hermes_profile": gateway["profile"] or "Unavailable",
                "hermes_gateway": gateway["label"],
                "hermes_active_agents": str(agents) if agents is not None else "Unavailable",
                **activity_values,
                **usage_values,
                **sessions_values,
                **profiles_values,
                **skills_values,
                **tools_values,
                **mcp_values,
                **model_values,
                **jobs_values,
            }
            enabled = {CONTROL_ACTION, ACTIVITY_ACTION}
            enabled.update(resource_actions)
            if database is not None:
                enabled.update((USAGE_ACTION, SESSIONS_ACTION, SELECT_SESSION_ACTION))
            if home_private:
                enabled.update((JOBS_ACTION, PROFILES_ACTION, SELECT_PROFILE_ACTION))
            if binary:
                enabled.update((VERSION_ACTION, MODELS_ACTION, CHOOSE_ACTION, FAVORITE_ACTION))
                enabled.update(job_actions)
                if terminal_ready and home_private:
                    enabled.add(NEW_SESSION_ACTION)
                    if self._resumable_session_count() > 0:
                        enabled.add(RESUME_SESSION_ACTION)
            return Snapshot(True, frozenset(enabled), values,
                            f"Connected — gateway {gateway['label'].lower()}",
                            notice=notice, notice_revision=notice_revision)
        with self._activity_lock:
            self._activity_loaded = False
            self._activity_checked = float("-inf")
        activity_values = self._activity_display_values(False)
        if binary:
            version = self._cli_version(now, binary)
            values = {
                "hermes_version": version or "Unavailable",
                "hermes_terminal_status": terminal_status,
                "hermes_profile": "Unavailable",
                "hermes_gateway": "Stopped",
                "hermes_active_agents": "Unavailable",
                **activity_values,
                **usage_values,
                **sessions_values,
                **profiles_values,
                **skills_values,
                **tools_values,
                **mcp_values,
                **model_values,
                **jobs_values,
            }
            enabled = {CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION,
                       CHOOSE_ACTION, FAVORITE_ACTION}
            enabled.update(resource_actions)
            if database is not None:
                enabled.update((USAGE_ACTION, SESSIONS_ACTION, SELECT_SESSION_ACTION))
            if home_private:
                enabled.update((JOBS_ACTION, PROFILES_ACTION, SELECT_PROFILE_ACTION))
            enabled.update(job_actions)
            if terminal_ready and home_private:
                enabled.add(NEW_SESSION_ACTION)
                if self._resumable_session_count() > 0:
                    enabled.add(RESUME_SESSION_ACTION)
            return Snapshot(True, frozenset(enabled), values,
                            "Hermes CLI available — gateway offline",
                            notice=notice, notice_revision=notice_revision)
        return Snapshot(False, frozenset(), {}, None, notice=notice,
                        notice_revision=notice_revision)

    @_synchronized_adapter_call
    def snapshot(self) -> Snapshot:
        now = time.monotonic()
        if now - self._checked < self.snapshot_ttl:
            return self._cached
        self._cached = self._discover(now)
        self._checked = time.monotonic()
        return self._cached

    @_synchronized_adapter_call
    def invoke(self, action_id: str) -> Result:
        if action_id not in ACTION_IDS:
            return Result(False, "Unknown Hermes action.")
        if action_id in FORM_ACTIONS:
            return Result(False, "This action requires form input.")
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
            pending = "Refreshing usage and context..."
            started = self._start_usage_refresh(database, force=True, announce=True,
                                                pending_message=pending)
            self._checked = float("-inf")
            if started:
                return Result(True, pending)
            if self._usage_loading:
                return Result(True, "Usage refresh is already running.")
            return Result(False, "Usage data is unavailable.")
        if action_id == JOBS_ACTION:
            if not private_path(self._home(), stat.S_ISDIR):
                self._checked = float("-inf")
                return Result(False, "Scheduled jobs are unavailable.")
            pending = "Refreshing scheduled jobs..."
            started = self._start_jobs_refresh(force=True, announce=True,
                                               pending_message=pending)
            self._checked = float("-inf")
            if started:
                return Result(True, pending)
            if self._jobs_loading:
                return Result(True, "Scheduled jobs refresh is already running.")
            return Result(False, "Scheduled jobs are unavailable.")
        if action_id == SESSIONS_ACTION:
            database = self._state_db_path()
            if database is None:
                self._checked = float("-inf")
                return Result(False, "Session data is unavailable.")
            pending = "Refreshing sessions..."
            started = self._start_sessions_refresh(database, force=True, announce=True,
                                                   pending_message=pending)
            self._checked = float("-inf")
            if started:
                return Result(True, pending)
            if self._sessions_loading:
                return Result(True, "Sessions refresh is already running.")
            return Result(False, "Session data is unavailable.")
        if action_id == PROFILES_ACTION:
            if not private_path(self._home(), stat.S_ISDIR):
                self._checked = float("-inf")
                return Result(False, "Profile data is unavailable.")
            pending = "Refreshing profiles..."
            started = self._start_profiles_refresh(force=True, announce=True,
                                                   pending_message=pending)
            self._checked = float("-inf")
            if started:
                return Result(True, pending)
            if self._profiles_loading:
                return Result(True, "Profiles refresh is already running.")
            return Result(False, "Profile data is unavailable.")
        if action_id == SKILLS_ACTION:
            if not private_path(self._home(), stat.S_ISDIR):
                self._checked = float("-inf")
                return Result(False, "Skills are unavailable.")
            pending = "Refreshing skills..."
            started = self._start_skills_refresh(force=True, announce=True,
                                                 pending_message=pending)
            self._checked = float("-inf")
            if started:
                return Result(True, pending)
            if self._skills_loading:
                return Result(True, "Skills refresh is already running.")
            return Result(False, "Skills are unavailable.")
        binary = self._resolve_binary()
        if binary is None:
            self._checked = float("-inf")
            return Result(False, "Hermes CLI is unavailable.")
        if action_id in {TOOLS_ACTION, MCP_ACTION}:
            if not private_path(self._home(), stat.S_ISDIR):
                self._checked = float("-inf")
                return Result(False, "Hermes tools and MCP data are unavailable.")
            if action_id == TOOLS_ACTION:
                pending = "Refreshing tools..."
                started = self._start_tools_refresh(time.monotonic(), binary, force=True,
                                                    announce=True, pending_message=pending)
                loading = self._tools_loading
                unavailable = "Tools are unavailable."
            else:
                pending = "Refreshing MCP servers..."
                started = self._start_mcp_refresh(time.monotonic(), binary, force=True,
                                                  announce=True, pending_message=pending)
                loading = self._mcp_loading
                unavailable = "MCP servers are unavailable."
            self._checked = float("-inf")
            if started:
                return Result(True, pending)
            if loading:
                return Result(True, "Refresh is already running.")
            return Result(False, unavailable)
        if action_id == MODELS_ACTION:
            pending = "Refreshing model configuration..."
            started = self._start_model_refresh(binary, force=True,
                                                pending_message=pending)
            message = pending if started else "Model configuration refresh is already running."
            self._checked = float("-inf")
            return Result(True, message)
        version = self._run_version_check(binary)
        self._remember_version(version, binary, time.monotonic())
        self._checked = float("-inf")
        if version is None:
            return Result(False, "Hermes version check failed.")
        return Result(True, _message(f"Hermes {version}"))
