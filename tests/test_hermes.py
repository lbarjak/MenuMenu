"""Hermes adapter tests with a fake CLI executable and a fake gateway control socket."""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from menumenu.adapter import Application
from menumenu.model import Control, Group, Panel
from menumenu.runtime import Runtime
from menumenu.taxonomy import default_taxonomy
from menumenu_hermes.adapter import (ACTIONS, ACTION_ARGV, ACTION_IDS, ACTION_TRANSPORT,
                                     ACTIVITY_ACTION, ACTIVITY_STATE_IDS,
                                     ACTIVITY_VALUES_IDS, CHOICE_ACTIONS, CHOOSE_ACTION,
                                     CONTROL_ACTION, DISABLE_JOB_ACTION, ENABLE_JOB_ACTION,
                                     FAVORITE_ACTION, JOBS_ACTION, JOBS_STATE_IDS,
                                     MODEL_STATE_IDS, MODELS_ACTION, NEW_SESSION_ACTION,
                                     PROFILES_ACTION, PROFILES_STATE_IDS, RESUME_SESSION_ACTION,
                                     RUN_JOB_ACTION, SELECT_PROFILE_ACTION,
                                     SELECT_SESSION_ACTION, SESSIONS_ACTION,
                                     SESSIONS_STATE_IDS, SNAPSHOT_TTL, STATE_FIELDS,
                                     USAGE_ACTION, USAGE_STATE_IDS, VERSION_ACTION,
                                     SKILLS_ACTION, SELECT_SKILL_ACTION, ENABLE_SKILL_ACTION,
                                     DISABLE_SKILL_ACTION, TOOLS_ACTION, SELECT_TOOL_ACTION,
                                     ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION, MCP_ACTION,
                                     SELECT_MCP_ACTION, ENABLE_MCP_ACTION, DISABLE_MCP_ACTION,
                                     SKILLS_STATE_IDS, TOOLS_STATE_IDS, MCP_STATE_IDS,
                                     HermesAdapter as _RealHermesAdapter)
from menumenu_vscode.adapter import VSCodeAdapter

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:  # pragma: no cover - Tk is optional for non-graphical CI
    tk = None

IDENTIFY = {
    "protocol": 1, "kind": "hermes-gateway", "code_version": "1.2.3",
    "profile": "test", "state": "ready", "runtime_protocol": 1,
}
STATUS = {
    "protocol": 1, "kind": "hermes-gateway", "gateway_state": "running",
    "active_agents": 2, "code_version": "1.2.3",
}
ACTIVE_WORK = {"active_agents": 0, "active_work": []}


class HermesAdapter(_RealHermesAdapter):
    """Keep pre-HERMES-009 tests deterministic without resource auto-refresh."""

    def __init__(self, *args, auto_refresh_skills=False, auto_refresh_tools=False,
                 auto_refresh_mcp=False, **kwargs):
        super().__init__(*args, auto_refresh_skills=auto_refresh_skills,
                         auto_refresh_tools=auto_refresh_tools,
                         auto_refresh_mcp=auto_refresh_mcp, **kwargs)


def launch_actions(adapter):
    if adapter._resolve_terminal_info() and adapter._resolve_binary():
        return frozenset({NEW_SESSION_ACTION})
    return frozenset()


def resource_actions(adapter):
    from menumenu_hermes.adapter import private_path
    return adapter._resource_actions_enabled(adapter._resolve_binary(),
                                              private_path(adapter._home(), stat.S_ISDIR))


RESOURCE_NOT_LOADED_VALUES = {
    **{key: "Not loaded" for key in SKILLS_STATE_IDS},
    **{key: "Not loaded" for key in TOOLS_STATE_IDS},
    **{key: "Not loaded" for key in MCP_STATE_IDS},
}


class FakeGateway:
    """One request per connection, JSON-lines protocol 1, like the real control socket."""

    def __init__(self, directory: Path, responses: dict | None = None):
        self.directory = Path(directory)
        self.path = self.directory / "gateway.sock"
        self.responses = responses or {}
        self.requests: list[dict] = []
        self._server = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def start(self):
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.path))
        self.path.chmod(0o600)
        self._server.listen(16)
        self._server.settimeout(0.05)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def close(self):
        self._stop.set()
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        try:
            self.path.unlink()
        except OSError:
            pass

    def _serve(self):
        while not self._stop.is_set():
            server = self._server
            if server is None:
                break
            try:
                connection, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                with connection:
                    connection.settimeout(1.0)
                    data = b""
                    while b"\n" not in data:
                        chunk = connection.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    line = data.split(b"\n", 1)[0]
                    if not line:
                        continue
                    request = json.loads(line.decode("utf-8"))
                    with self._lock:
                        self.requests.append(request)
                    self._reply(connection, request)
            except (OSError, ValueError, UnicodeError):
                continue

    def _reply(self, connection, request):
        verb = request.get("verb")
        custom = self.responses.get(verb, self.responses.get("*"))
        if callable(custom):
            custom(connection, request)
            return
        if custom is None:
            if verb == "identify":
                result = IDENTIFY
            elif verb == "status":
                result = STATUS
            elif verb == "active-work":
                result = ACTIVE_WORK
            else:
                result = {}
            custom = {"protocol": 1, "id": request.get("id"), "ok": True, "result": result}
        if custom is False:
            return
        if isinstance(custom, bytes):
            connection.sendall(custom)
            return
        if isinstance(custom, dict):
            response = dict(custom)
            response.setdefault("protocol", 1)
            response.setdefault("id", request.get("id"))
            connection.sendall(json.dumps(response).encode("utf-8") + b"\n")
            return
        raise ValueError("Unsupported fake gateway response.")

    @property
    def verbs(self) -> list[str]:
        with self._lock:
            return [str(item.get("verb", "")) for item in self.requests]


def make_fake_hermes(directory: Path, body: str, name: str = "hermes") -> Path:
    path = Path(directory) / name
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(0o755)
    return path


EMPTY_JOBS_VALUES = {
    "hermes_jobs_scheduler": "Unavailable",
    "hermes_jobs_overview": "No scheduled jobs",
    "hermes_jobs_list": "No scheduled jobs",
    "hermes_jobs_next": "None scheduled",
    "hermes_jobs_last": "No executions recorded",
    "hermes_jobs_errors": "No errors",
    "hermes_jobs_history": "No executions recorded",
}


def wait_for_adapter_workers(adapter: HermesAdapter, timeout: float = 10.0) -> None:
    """Fixture cleanup: join all adapter background workers before temp deletion."""
    if not adapter.wait_for_background_workers(timeout):
        raise AssertionError("Hermes adapter background workers did not finish before cleanup.")


def wait_for_version(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._version_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._version_lock:
            loading = adapter._version_loading
            version = adapter._version
            checked = adapter._version_checked
        if loading or checked == float("-inf"):
            adapter.snapshot()
            time.sleep(0.02)
            continue
        snapshot = adapter.snapshot()
        if not snapshot.connected:
            time.sleep(0.02)
            continue
        value = snapshot.values.get("hermes_version")
        if value not in {"Loading...", "Not loaded"}:
            return dict(snapshot.values)
        time.sleep(0.02)
    raise AssertionError("Hermes version probe did not finish.")


def wait_for_models(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    """Wait for the background configuration loader, then return its snapshot values."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = adapter.snapshot()
        values = dict(snapshot.values)
        if all(values.get(key) not in {"Loading...", "Not loaded"} for key in MODEL_STATE_IDS):
            return values
        time.sleep(0.02)
    raise AssertionError("Model configuration did not finish loading.")


def wait_for_model_worker(adapter: HermesAdapter, timeout: float = 5.0) -> None:
    thread = adapter._model_thread
    if thread is not None:
        thread.join(timeout)
        if thread.is_alive():
            raise AssertionError("Model configuration worker did not finish.")


def wait_for_activity(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    """Wait for the background active-work poll, then return its snapshot values."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._activity_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._activity_lock:
            loaded = adapter._activity_loaded
            loading = adapter._activity_loading
        if loading:
            time.sleep(0.02)
            continue
        if not loaded:
            adapter.snapshot()
            time.sleep(0.02)
            continue
        snapshot = adapter.snapshot()
        if not snapshot.connected:
            time.sleep(0.02)
            continue
        values = dict(snapshot.values)
        if all(key in values and values[key] not in {"Loading...", "Not loaded"}
               for key in ACTIVITY_VALUES_IDS):
            return values
        time.sleep(0.02)
    raise AssertionError("Agent activity did not finish loading.")




def wait_for_usage(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    """Wait for the background usage poll, then return its snapshot values."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._usage_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._usage_lock:
            loaded = adapter._usage_loaded
            loading = adapter._usage_loading
        if loading:
            time.sleep(0.02)
            continue
        if not loaded:
            adapter.snapshot()
            time.sleep(0.02)
            continue
        snapshot = adapter.snapshot()
        if not snapshot.connected:
            time.sleep(0.02)
            continue
        values = dict(snapshot.values)
        if all(key in values and values[key] not in {"Loading...", "Not loaded"}
               for key in USAGE_STATE_IDS):
            return values
        time.sleep(0.02)
    raise AssertionError("Usage data did not finish loading.")


def wait_for_usage_worker(adapter: HermesAdapter, timeout: float = 5.0) -> None:
    thread = adapter._usage_thread
    if thread is not None:
        thread.join(timeout)
        if thread.is_alive():
            raise AssertionError("Usage worker did not finish.")


def hashlib_sha(value: str) -> str:
    import hashlib
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def wait_for_sessions(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._sessions_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._sessions_lock:
            loaded = adapter._sessions_loaded
            loading = adapter._sessions_loading
        if loading:
            time.sleep(0.02)
            continue
        if not loaded:
            adapter.snapshot()
            time.sleep(0.02)
            continue
        snapshot = adapter.snapshot()
        if not snapshot.connected:
            time.sleep(0.02)
            continue
        values = dict(snapshot.values)
        if all(key in values and values[key] not in {"Loading...", "Not loaded"}
               for key in SESSIONS_STATE_IDS):
            return values
        time.sleep(0.02)
    raise AssertionError("Sessions did not finish loading.")


def wait_for_profiles(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._profiles_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._profiles_lock:
            loaded = adapter._profiles_loaded
            loading = adapter._profiles_loading
        if loading:
            time.sleep(0.02)
            continue
        if not loaded:
            adapter.snapshot()
            time.sleep(0.02)
            continue
        snapshot = adapter.snapshot()
        if not snapshot.connected:
            time.sleep(0.02)
            continue
        values = dict(snapshot.values)
        if all(key in values and values[key] not in {"Loading...", "Not loaded"}
               for key in PROFILES_STATE_IDS):
            return values
        time.sleep(0.02)
    raise AssertionError("Profiles did not finish loading.")


def write_active_sessions(home: Path, entries: list[dict], *, file_mode: int = 0o660):
    runtime = home / "runtime"
    runtime.mkdir(exist_ok=True, mode=0o770)
    runtime.chmod(0o770)
    path = runtime / "active_sessions.json"
    path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    path.chmod(file_mode)
    return path


def write_projects_database(home: Path, projects: list[dict], folders: list[dict]) -> Path:
    database = home / "projects.db"
    if database.exists():
        database.unlink()
    connection = sqlite3.connect(database)
    connection.executescript("""
        CREATE TABLE projects (
            id TEXT PRIMARY KEY, slug TEXT, name TEXT, created_at INTEGER NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE project_folders (
            project_id TEXT NOT NULL, path TEXT NOT NULL, label TEXT,
            is_primary INTEGER NOT NULL DEFAULT 0, added_at INTEGER NOT NULL,
            PRIMARY KEY (project_id, path)
        );
    """)
    for item in projects:
        connection.execute(
            "INSERT INTO projects (id, slug, name, created_at, archived) VALUES (?, ?, ?, ?, ?)",
            (item["id"], item.get("slug", item["id"]), item["name"],
             int(item.get("created_at", 1)), int(item.get("archived", 0))))
    for item in folders:
        connection.execute(
            "INSERT INTO project_folders (project_id, path, label, is_primary, added_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (item["project_id"], item["path"], item.get("label"),
             int(item.get("is_primary", 0)), int(item.get("added_at", 1))))
    connection.commit()
    connection.close()
    database.chmod(0o600)
    return database


def make_fake_terminal(root: Path, log_path: Path, *, sleep: float = 0.0,
                       exit_code: int = 0, name: str = "xfce4-terminal") -> Path:
    executable = root / name
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys, time\n"
        f"with open({str(log_path)!r}, 'a', encoding='utf-8') as stream:\n"
        "    stream.write(json.dumps({'argv': sys.argv[1:], 'cwd': os.getcwd()}, "
        "ensure_ascii=False) + '\\n')\n"
        f"if {sleep!r}:\n    time.sleep({sleep!r})\n"
        f"sys.exit({int(exit_code)})\n",
        encoding="utf-8")
    executable.chmod(0o755)
    return executable


def wait_for_launch(adapter: HermesAdapter, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with adapter._launch_lock:
            threads = list(adapter._launch_threads)
        if not any(thread.is_alive() for thread in threads):
            return
        for thread in threads:
            thread.join(timeout=0.05)
    raise AssertionError("Terminal launch worker did not finish.")


def wait_for_terminal_log(path: Path, timeout: float = 3.0,
                          minimum: int = 1) -> list[dict]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.exists():
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
            if len(lines) >= minimum:
                return [json.loads(line) for line in lines]
        time.sleep(0.02)
    raise AssertionError("Fake terminal was not invoked.")


def write_profile_fixture(root: Path, name: str, config_text: str | None):
    profile_dir = root / "profiles" / name if name != "default" else root
    profile_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if name != "default":
        (root / "profiles").mkdir(parents=True, exist_ok=True)
        (root / "profiles").chmod(0o775)
    if config_text is not None:
        (profile_dir / "config.yaml").write_text(config_text, encoding="utf-8")
        (profile_dir / "config.yaml").chmod(0o600)
    return profile_dir


def write_usage_database(home: Path, sessions: list[dict], model_usage: list[dict]) -> Path:
    database = home / "state.db"
    if database.exists():
        database.unlink()
    connection = sqlite3.connect(database)
    connection.executescript("""
        CREATE TABLE sessions (
            id TEXT PRIMARY KEY, source TEXT, model TEXT, started_at REAL,
            last_activity_at REAL, ended_at REAL, end_reason TEXT,
            billing_provider TEXT, input_tokens INTEGER, output_tokens INTEGER,
            cache_read_tokens INTEGER, cache_write_tokens INTEGER,
            estimated_cost_usd REAL, actual_cost_usd REAL, cost_status TEXT,
            model_config TEXT, title TEXT, display_name TEXT, session_key TEXT,
            chat_id TEXT, cwd TEXT, archived INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0,
            pinned INTEGER DEFAULT 0, api_call_count INTEGER DEFAULT 0,
            profile_name TEXT, project_id TEXT
        );
        CREATE TABLE session_model_usage (
            session_id TEXT, model TEXT, billing_provider TEXT, task TEXT,
            api_call_count INTEGER DEFAULT 0, input_tokens INTEGER, output_tokens INTEGER,
            cache_read_tokens INTEGER, cache_write_tokens INTEGER
        );
    """)
    for row in sessions:
        values = {
            "id": row["id"], "source": row.get("source", "local"),
            "model": row.get("model"),
            "started_at": row.get("started_at"), "last_activity_at": row.get("last_activity_at"),
            "ended_at": row.get("ended_at"), "end_reason": row.get("end_reason"),
            "billing_provider": row.get("billing_provider"),
            "input_tokens": row.get("input_tokens"), "output_tokens": row.get("output_tokens"),
            "cache_read_tokens": row.get("cache_read_tokens"),
            "cache_write_tokens": row.get("cache_write_tokens"),
            "estimated_cost_usd": row.get("estimated_cost_usd"),
            "actual_cost_usd": row.get("actual_cost_usd"),
            "cost_status": row.get("cost_status"),
            "model_config": row.get("model_config"),
            "title": row.get("title"), "display_name": row.get("display_name"),
            "session_key": row.get("session_key"), "chat_id": row.get("chat_id"),
            "cwd": row.get("cwd"),
            "archived": row.get("archived", 0),
            "hidden": row.get("hidden", 0), "pinned": row.get("pinned", 0),
            "api_call_count": row.get("api_call_count", 0),
            "profile_name": row.get("profile_name"), "project_id": row.get("project_id"),
        }
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        connection.execute(f"INSERT INTO sessions ({columns}) VALUES ({marks})",
                           tuple(values.values()))
    for row in model_usage:
        values = {
            "session_id": row["session_id"], "model": row.get("model"),
            "billing_provider": row.get("billing_provider"), "task": row.get("task", ""),
            "api_call_count": row.get("api_call_count", 0),
            "input_tokens": row.get("input_tokens", 0),
            "output_tokens": row.get("output_tokens", 0),
            "cache_read_tokens": row.get("cache_read_tokens", 0),
            "cache_write_tokens": row.get("cache_write_tokens", 0),
        }
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        connection.execute(f"INSERT INTO session_model_usage ({columns}) VALUES ({marks})",
                           tuple(values.values()))
    connection.commit()
    connection.close()
    database.chmod(0o600)
    return database


def wait_for_apply(adapter: HermesAdapter, timeout: float = 5.0) -> None:
    thread = adapter._apply_thread
    if thread is not None:
        thread.join(timeout)
        if thread.is_alive():
            raise AssertionError("Model apply worker did not finish.")
    if not adapter.wait_for_background_workers(timeout):
        raise AssertionError("Background workers did not finish.")


SELECTION_SCRIPT = """
import json, sys
from pathlib import Path
raw_args = sys.argv[1:]
with Path(LOG).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(raw_args) + "\\n")
args = raw_args[2:] if len(raw_args) >= 2 and raw_args[0] == "-p" else raw_args
state_path = Path(STATE)
behavior_path = Path(BEHAVIOR)
marker = state_path.with_suffix(".after-set")
state = json.loads(state_path.read_text(encoding="utf-8"))
behavior = json.loads(behavior_path.read_text(encoding="utf-8")) if behavior_path.exists() else {}
if args == ["--version"]:
    print("Hermes Agent v9.9.9 (test)")
    sys.exit(0)
if args == ["config", "get", "model", "--json"]:
    if behavior.get("fail_get_after_set") and marker.exists():
        sys.stderr.write("simulated verification failure\\n")
        sys.exit(1)
    print(json.dumps(state))
    sys.exit(0)
if args == ["config", "get", "agent.reasoning_effort", "--json"]:
    print(json.dumps("medium"))
    sys.exit(0)
if args == ["config", "get", "fallback_providers", "--json"]:
    print("[]")
    sys.exit(0)
if args == ["config", "get", "fallback_model", "--json"]:
    sys.stderr.write("Config key not set: fallback_model\\n")
    sys.exit(1)
if len(args) == 3 and args[0] == "config" and args[1] == "unset":
    key = args[2]
    if behavior.get("fail_key") == key:
        sys.stderr.write("simulated failure\\n")
        sys.exit(1)
    if key.startswith("model."):
        state.pop(key.split(".", 1)[1], None)
    state_path.write_text(json.dumps(state), encoding="utf-8")
    print("Unset " + key + " in test config")
    sys.exit(0)
if len(args) == 4 and args[0] == "config" and args[1] == "set":
    key, value = args[2], args[3]
    if behavior.get("fail_key") == key:
        if behavior.get("external_change_on_failure"):
            state["provider"] = "external/prov"
            state_path.write_text(json.dumps(state), encoding="utf-8")
        sys.stderr.write("simulated failure\\n")
        sys.exit(1)
    if value == "null":
        value = None
    if behavior.get("external_change_on_provider_restore") and key == "model.provider" \
            and value == behavior.get("restore_provider_value"):
        state["api_mode"] = "external-mode"
    if key == "model.default":
        state["default"] = value
    elif key == "model.provider":
        old = state.get("provider")
        state["provider"] = value
        if (old and isinstance(value, str) and old.lower() != value.lower()
                and not behavior.get("keep_route")):
            base = state.get("base_url")
            if behavior.get("clear_route_keys") or (
                    isinstance(base, str) and base.startswith("https://openrouter.ai")):
                state.pop("base_url", None)
                state.pop("api_mode", None)
    elif key in ("model.base_url", "model.api_mode"):
        state[key.split(".", 1)[1]] = value
    state_path.write_text(json.dumps(state), encoding="utf-8")
    if behavior.get("fail_get_after_set"):
        marker.write_text("set", encoding="utf-8")
    print("Set " + key + " in test config")
    sys.exit(0)
sys.stderr.write("unexpected arguments\\n")
sys.exit(2)
"""


MODEL_RESPONSE_SCRIPT = """
import json, sys, time
from pathlib import Path
args = sys.argv[1:]
with Path(LOG).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(args) + "\\n")
responses = json.loads(Path(RESPONSES).read_text(encoding="utf-8"))
lookup_args = args[2:] if len(args) >= 2 and args[0] == "-p" else args
item = responses.get(" ".join(lookup_args), {"stdout": "Hermes Agent v9.9.9 (test)\\n"})
if item.get("sleep"):
    time.sleep(item["sleep"])
sys.stdout.write(item.get("stdout", ""))
sys.stderr.write(item.get("stderr", ""))
sys.exit(item.get("code", 0))
"""


MODEL_SCRIPT = """
import json, sys
from pathlib import Path
raw_args = sys.argv[1:]
args = raw_args[2:] if len(raw_args) >= 2 and raw_args[0] == "-p" else raw_args
if args == ["--version"]:
    print("Hermes Agent v9.9.9 (test) · local abc")
elif args == ["config", "get", "model", "--json"]:
    print(json.dumps({"default": "default/model", "provider": "testprov",
                      "base_url": "https://private.example/v1", "api_key": "private-model-key"}))
elif args == ["config", "get", "agent.reasoning_effort", "--json"]:
    sys.stderr.write("⚠ 'agent.reasoning_effort' is not a recognized config key; value from file\\n")
    print(json.dumps("high"))
elif args == ["config", "get", "fallback_providers", "--json"]:
    print(json.dumps([{"provider": "backup", "model": "backup/model",
                       "api_key": "private-fallback-key", "base_url": "https://private.example/v2"}]))
elif args == ["config", "get", "fallback_model", "--json"]:
    sys.stderr.write("Config key not set: fallback_model\\n")
    sys.exit(1)
else:
    sys.exit(2)
"""


class HermesCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"

    def test_catalog_and_taxonomy_stay_available_without_hermes(self):
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
        catalog = adapter.catalog()
        self.assertEqual(catalog.adapter_id, "hermes")
        self.assertEqual(len(ACTIONS), 29)
        self.assertEqual({action.id for action in catalog.actions},
                         {CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION,
                          CHOOSE_ACTION, FAVORITE_ACTION, ACTIVITY_ACTION, USAGE_ACTION,
                          JOBS_ACTION, ENABLE_JOB_ACTION, DISABLE_JOB_ACTION,
                          RUN_JOB_ACTION, SESSIONS_ACTION, SELECT_SESSION_ACTION,
                          NEW_SESSION_ACTION, RESUME_SESSION_ACTION,
                          PROFILES_ACTION, SELECT_PROFILE_ACTION,
                          SKILLS_ACTION, SELECT_SKILL_ACTION, ENABLE_SKILL_ACTION,
                          DISABLE_SKILL_ACTION, TOOLS_ACTION, SELECT_TOOL_ACTION,
                          ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION, MCP_ACTION,
                          SELECT_MCP_ACTION, ENABLE_MCP_ACTION, DISABLE_MCP_ACTION})
        self.assertEqual({action.id for action in catalog.actions if action.kind == "choice"},
                         {CHOOSE_ACTION, FAVORITE_ACTION, ENABLE_JOB_ACTION,
                          DISABLE_JOB_ACTION, RUN_JOB_ACTION, SELECT_SESSION_ACTION,
                          RESUME_SESSION_ACTION, SELECT_PROFILE_ACTION,
                          SELECT_SKILL_ACTION, ENABLE_SKILL_ACTION, DISABLE_SKILL_ACTION,
                          SELECT_TOOL_ACTION, ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION,
                          SELECT_MCP_ACTION, ENABLE_MCP_ACTION, DISABLE_MCP_ACTION})
        self.assertEqual({action.id for action in catalog.actions if action.kind == "form"},
                         {NEW_SESSION_ACTION})
        favorite_action = next(action for action in catalog.actions if action.id == FAVORITE_ACTION)
        self.assertTrue(favorite_action.favorites_only)
        self.assertTrue(all(action.category for action in catalog.actions))
        self.assertEqual([field.id for field in catalog.state_fields],
                         ["hermes_version", "hermes_terminal_status", "hermes_profile", "hermes_gateway",
                          "hermes_active_agents", "hermes_session_model", "hermes_default_model",
                          "hermes_provider", "hermes_reasoning", "hermes_fallbacks",
                          "hermes_agent_state", "hermes_work_units",
                          "hermes_current_activity", "hermes_elapsed",
                          "hermes_pending_approvals", "hermes_last_activity",
                          "hermes_completion_status", *USAGE_STATE_IDS, *JOBS_STATE_IDS,
                          *SESSIONS_STATE_IDS, *PROFILES_STATE_IDS,
                         *SKILLS_STATE_IDS, *TOOLS_STATE_IDS, *MCP_STATE_IDS])
        activity_fields = {field.id: field for field in catalog.state_fields}
        self.assertIn(("Working", "info"), activity_fields["hermes_agent_state"].tone_map)
        self.assertIn(("Error", "danger"), activity_fields["hermes_agent_state"].tone_map)
        self.assertIn(("Running", "success"), activity_fields["hermes_gateway"].tone_map)
        self.assertTrue(activity_fields["hermes_context_percent"].progress)
        self.assertIn(("[89]*%", "warning"),
                      activity_fields["hermes_context_percent"].tone_map)
        self.assertEqual(activity_fields["hermes_usage_session"].label,
                         "Session used for metrics")
        for field_id in ("hermes_daily_input_tokens", "hermes_daily_output_tokens",
                         "hermes_daily_cached_tokens", "hermes_daily_cost_estimated",
                         "hermes_daily_cost_actual", "hermes_usage_by_model",
                         "hermes_usage_by_provider"):
            self.assertTrue(activity_fields[field_id].label.startswith("Started today:"),
                            activity_fields[field_id].label)
        taxonomy = default_taxonomy(catalog)
        self.assertEqual(len(taxonomy.categories), 12)
        self.assertEqual(len(taxonomy.placements), 33)
        self.assertEqual({p.action_id for p in taxonomy.placements}, set(ACTION_IDS))
        for action_id in (CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION):
            self.assertEqual(len(taxonomy.placements_for(action_id)), 2)
        for action_id in (CHOOSE_ACTION, FAVORITE_ACTION):
            self.assertEqual({p.category_id for p in taxonomy.placements_for(action_id)},
                             {"hermes-models"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for(ACTIVITY_ACTION)},
                         {"hermes-activity"})
        activity_action = next(action for action in catalog.actions
                               if action.id == ACTIVITY_ACTION)
        self.assertTrue(set(ACTIVITY_STATE_IDS) <= set(activity_action.related_state_fields))
        self.assertEqual(taxonomy.path("hermes-activity"), ("Agent / Activity",))
        self.assertEqual({p.category_id for p in taxonomy.placements_for(USAGE_ACTION)},
                         {"hermes-usage"})
        usage_action = next(action for action in catalog.actions if action.id == USAGE_ACTION)
        self.assertEqual(set(USAGE_STATE_IDS), set(usage_action.related_state_fields))
        self.assertEqual(taxonomy.path("hermes-usage"), ("Usage & Context",))
        self.assertEqual(taxonomy.path("hermes-jobs"), ("Scheduled Jobs",))
        self.assertEqual(taxonomy.path("hermes-sessions"), ("Sessions",))
        self.assertEqual(taxonomy.path("hermes-profiles"), ("Profiles",))
        self.assertEqual({p.category_id for p in taxonomy.placements_for(SESSIONS_ACTION)},
                         {"hermes-sessions"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for(SELECT_SESSION_ACTION)},
                         {"hermes-sessions"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for(PROFILES_ACTION)},
                         {"hermes-profiles"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for(SELECT_PROFILE_ACTION)},
                         {"hermes-profiles"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for(NEW_SESSION_ACTION)},
                         {"hermes-sessions", "hermes-profiles"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for(RESUME_SESSION_ACTION)},
                         {"hermes-sessions"})
        for action_id, category in (
            (SKILLS_ACTION, "hermes-skills"), (SELECT_SKILL_ACTION, "hermes-skills"),
            (ENABLE_SKILL_ACTION, "hermes-skills"), (DISABLE_SKILL_ACTION, "hermes-skills"),
            (TOOLS_ACTION, "hermes-tools"), (SELECT_TOOL_ACTION, "hermes-tools"),
            (ENABLE_TOOL_ACTION, "hermes-tools"), (DISABLE_TOOL_ACTION, "hermes-tools"),
            (MCP_ACTION, "hermes-mcp"), (SELECT_MCP_ACTION, "hermes-mcp"),
            (ENABLE_MCP_ACTION, "hermes-mcp"), (DISABLE_MCP_ACTION, "hermes-mcp"),
        ):
            self.assertEqual({p.category_id for p in taxonomy.placements_for(action_id)},
                             {category})
        self.assertEqual([c.label for c in taxonomy.categories if c.id in
                          {"hermes-skills", "hermes-tools", "hermes-mcp"}],
                         ["Skills", "Tools", "MCP Servers"])
        sessions_action = next(action for action in catalog.actions
                               if action.id == SESSIONS_ACTION)
        self.assertEqual(set(SESSIONS_STATE_IDS), set(sessions_action.related_state_fields))
        profiles_action = next(action for action in catalog.actions
                               if action.id == PROFILES_ACTION)
        self.assertEqual(set(PROFILES_STATE_IDS), set(profiles_action.related_state_fields))
        for job_action_id in (JOBS_ACTION, ENABLE_JOB_ACTION, DISABLE_JOB_ACTION,
                              RUN_JOB_ACTION):
            self.assertEqual({p.category_id for p in taxonomy.placements_for(job_action_id)},
                             {"hermes-jobs"})
            job_action = next(action for action in catalog.actions
                              if action.id == job_action_id)
            self.assertEqual(set(JOBS_STATE_IDS), set(job_action.related_state_fields))
        self.assertIn(("Running", "success"), activity_fields["hermes_jobs_scheduler"].tone_map)
        self.assertIn(("No errors", "success"), activity_fields["hermes_jobs_errors"].tone_map)
        self.assertEqual(taxonomy.path("hermes-gateway"), ("Gateway",))
        self.assertEqual(taxonomy.path("hermes-models"), ("Models",))
        self.assertEqual({p.category_id for p in taxonomy.placements_for(MODELS_ACTION)},
                         {"hermes-models", "hermes-status"})
        self.assertNotIn("Command Palette", " ".join(c.label for c in taxonomy.categories))
        snapshot = adapter.snapshot()
        self.assertFalse(snapshot.connected)
        self.assertEqual(snapshot.enabled, frozenset())
        self.assertEqual(dict(snapshot.values), {})
        self.assertIsNone(snapshot.connection_label)
        self.assertFalse(adapter.invoke("hermes.notAllowed").ok)
        self.assertEqual(adapter.invoke("hermes.notAllowed").message, "Unknown Hermes action.")
        self.assertFalse(adapter.invoke(VERSION_ACTION).ok)
        self.assertIn("unavailable", adapter.invoke(VERSION_ACTION).message.lower())
        self.assertFalse(adapter.invoke(CONTROL_ACTION).ok)
        self.assertIn("unavailable", adapter.invoke(CONTROL_ACTION).message.lower())

    def test_manifest_is_a_fixed_argv_allowlist(self):
        self.assertEqual(ACTION_ARGV, {CONTROL_ACTION: None, VERSION_ACTION: ("--version",),
                                       MODELS_ACTION: None, CHOOSE_ACTION: None,
                                       FAVORITE_ACTION: None, ACTIVITY_ACTION: None,
                                       USAGE_ACTION: None, JOBS_ACTION: None,
                                       ENABLE_JOB_ACTION: None, DISABLE_JOB_ACTION: None,
                                       RUN_JOB_ACTION: None, SESSIONS_ACTION: None,
                                       SELECT_SESSION_ACTION: None, NEW_SESSION_ACTION: None,
                                       RESUME_SESSION_ACTION: None, PROFILES_ACTION: None,
                                       SELECT_PROFILE_ACTION: None, SKILLS_ACTION: None,
                                       SELECT_SKILL_ACTION: None, ENABLE_SKILL_ACTION: None,
                                       DISABLE_SKILL_ACTION: None, TOOLS_ACTION: None,
                                       SELECT_TOOL_ACTION: None, ENABLE_TOOL_ACTION: None,
                                       DISABLE_TOOL_ACTION: None, MCP_ACTION: None,
                                       SELECT_MCP_ACTION: None, ENABLE_MCP_ACTION: None,
                                       DISABLE_MCP_ACTION: None})
        self.assertEqual(ACTION_TRANSPORT, {CONTROL_ACTION: "control", VERSION_ACTION: "cli",
                                            MODELS_ACTION: "model_config",
                                            CHOOSE_ACTION: "choice", FAVORITE_ACTION: "choice",
                                            ACTIVITY_ACTION: "activity",
                                            USAGE_ACTION: "usage", JOBS_ACTION: "jobs",
                                            ENABLE_JOB_ACTION: "job_action",
                                            DISABLE_JOB_ACTION: "job_action",
                                            RUN_JOB_ACTION: "job_action",
                                            SESSIONS_ACTION: "sessions",
                                            SELECT_SESSION_ACTION: "choice",
                                            NEW_SESSION_ACTION: "form",
                                            RESUME_SESSION_ACTION: "choice",
                                            PROFILES_ACTION: "profiles",
                                            SELECT_PROFILE_ACTION: "choice",
                                            SKILLS_ACTION: "skills",
                                            SELECT_SKILL_ACTION: "choice",
                                            ENABLE_SKILL_ACTION: "choice",
                                            DISABLE_SKILL_ACTION: "choice",
                                            TOOLS_ACTION: "tools",
                                            SELECT_TOOL_ACTION: "choice",
                                            ENABLE_TOOL_ACTION: "choice",
                                            DISABLE_TOOL_ACTION: "choice",
                                            MCP_ACTION: "mcp",
                                            SELECT_MCP_ACTION: "choice",
                                            ENABLE_MCP_ACTION: "choice",
                                            DISABLE_MCP_ACTION: "choice"})
        self.assertEqual(CHOICE_ACTIONS, frozenset({CHOOSE_ACTION, FAVORITE_ACTION,
                                                    ENABLE_JOB_ACTION, DISABLE_JOB_ACTION,
                                                    RUN_JOB_ACTION, SELECT_SESSION_ACTION,
                                                    RESUME_SESSION_ACTION, SELECT_PROFILE_ACTION,
                                                    SELECT_SKILL_ACTION, ENABLE_SKILL_ACTION,
                                                    DISABLE_SKILL_ACTION, SELECT_TOOL_ACTION,
                                                    ENABLE_TOOL_ACTION, DISABLE_TOOL_ACTION,
                                                    SELECT_MCP_ACTION, ENABLE_MCP_ACTION,
                                                    DISABLE_MCP_ACTION}))
        self.assertEqual(SNAPSHOT_TTL, 1.0)
        self.assertEqual(len(STATE_FIELDS), 90)

    def test_runtime_binding_disables_unknown_and_disconnected_actions(self):
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
        panel = Panel("Hermes", "hermes", 1, (
            Group("g", "Status", (
                Control("version", "Hermes version", "indicator", "hermes_version"),
                Control("check", "Check Hermes version", "action", VERSION_ACTION),
                Control("refresh", "Refresh gateway status", "action", CONTROL_ACTION),
                Control("missing", "Removed action", "action", "hermes.removed"),
            )),
        )).validated()
        states = Runtime(adapter).display(panel)
        self.assertFalse(states["check"].enabled)
        self.assertEqual(states["check"].reason, "Disconnected")
        self.assertFalse(states["missing"].enabled)
        self.assertEqual(states["version"].value, "Unavailable")


class HermesCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.log = self.root / "argv.log"

    def fake_version(self, version: str = "9.9.9") -> Path:
        return make_fake_hermes(self.root, (
            "import sys\n"
            f"open({str(self.log)!r}, 'a', encoding='utf-8').write(' '.join(sys.argv[1:]) + '\\n')\n"
            f"print('Hermes Agent v{version} (test) · stable · local abcdef')\n"
        ))

    def test_cli_actions_remain_usable_while_gateway_is_offline(self):
        binary = self.fake_version()
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                auto_refresh_models=False, auto_refresh_profiles=False)
        snapshot = adapter.snapshot()
        self.assertTrue(snapshot.connected)
        self.assertEqual(snapshot.enabled, frozenset({VERSION_ACTION, CONTROL_ACTION,
                                                      MODELS_ACTION, CHOOSE_ACTION,
                                                      FAVORITE_ACTION, JOBS_ACTION,
                                                      PROFILES_ACTION, SELECT_PROFILE_ACTION})
                         | launch_actions(adapter) | resource_actions(adapter))
        self.assertEqual(snapshot.connection_label, "Hermes CLI available — gateway offline")
        waited_values = wait_for_version(adapter)
        self.assertEqual(waited_values, {
            "hermes_version": "9.9.9",
            "hermes_terminal_status": adapter._terminal_status_value(),
            "hermes_profile": "Unavailable",
            "hermes_gateway": "Stopped", "hermes_active_agents": "Unavailable",
            "hermes_session_model": "Unavailable",
            "hermes_agent_state": "Unavailable", "hermes_work_units": "Unavailable",
            "hermes_current_activity": "Unavailable", "hermes_elapsed": "Unavailable",
            "hermes_pending_approvals": "Unavailable", "hermes_last_activity": "Unavailable",
            "hermes_completion_status": "Unavailable",
            **{key: "Unavailable" for key in USAGE_STATE_IDS},
            **EMPTY_JOBS_VALUES,
            **{key: "Unavailable" for key in SESSIONS_STATE_IDS},
            **{key: "Not loaded" for key in PROFILES_STATE_IDS},
            **RESOURCE_NOT_LOADED_VALUES,
            "hermes_default_model": "Not loaded", "hermes_provider": "Not loaded",
            "hermes_reasoning": "Not loaded", "hermes_fallbacks": "Not loaded",
        })
        panel = Panel("Hermes", "hermes", 1, (
            Group("g", "Status", (
                Control("version", "Hermes version", "indicator", "hermes_version"),
                Control("gateway", "Gateway status", "indicator", "hermes_gateway"),
                Control("check", "Check Hermes version", "action", VERSION_ACTION),
                Control("refresh", "Refresh gateway status", "action", CONTROL_ACTION),
            )),
        )).validated()
        runtime = Runtime(adapter)
        states = runtime.display(panel)
        self.assertTrue(states["check"].enabled)
        self.assertTrue(states["refresh"].enabled)
        self.assertEqual(states["version"].value, "9.9.9")
        self.assertEqual(states["gateway"].value, "Stopped")
        result = runtime.invoke(panel, "check")
        self.assertTrue(result.ok)
        self.assertEqual(result.message, "Hermes 9.9.9")
        self.assertEqual(self.log.read_text(encoding="utf-8").splitlines(),
                         ["--version", "--version"])
        offline = runtime.invoke(panel, "refresh")
        self.assertFalse(offline.ok)
        self.assertEqual(offline.message, "Hermes gateway is not running.")

    def test_snapshot_caches_version_probe_and_action_refreshes_it(self):
        binary = make_fake_hermes(self.root, (
            "import sys\n"
            "from pathlib import Path\n"
            f"log = Path({str(self.log)!r})\n"
            "with log.open('a', encoding='utf-8') as stream:\n"
            "    stream.write(' '.join(sys.argv[1:]) + '\\n')\n"
            "count = len(log.read_text(encoding='utf-8').splitlines())\n"
            "print(f'Hermes Agent v9.9.{count} (test)')\n"
        ))
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, version_ttl=300, auto_refresh_models=False)
        first = adapter.snapshot()
        self.assertEqual(first.values["hermes_version"], "Loading...")
        self.assertEqual(wait_for_version(adapter)["hermes_version"], "9.9.1")
        second = adapter.snapshot()
        self.assertEqual(second.values["hermes_version"], "9.9.1")
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 1)
        result = adapter.invoke(VERSION_ACTION)
        self.assertTrue(result.ok)
        self.assertEqual(result.message, "Hermes 9.9.2")
        refreshed = adapter.snapshot()
        self.assertEqual(refreshed.values["hermes_version"], "9.9.2")
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 2)

    def test_negative_version_result_is_cached_until_explicit_check(self):
        binary = make_fake_hermes(self.root, (
            "import sys\n"
            f"open({str(self.log)!r}, 'a', encoding='utf-8').write('x\\n')\n"
            "print('Not a Hermes banner')\n"
        ))
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, version_ttl=300, auto_refresh_models=False)
        self.assertEqual(adapter.snapshot().values["hermes_version"], "Loading...")
        self.assertEqual(wait_for_version(adapter)["hermes_version"], "Unavailable")
        self.assertEqual(adapter.snapshot().values["hermes_version"], "Unavailable")
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 1)
        result = adapter.invoke(VERSION_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes version check failed.")
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 2)

    def test_command_timeout_is_bounded_and_cached(self):
        binary = make_fake_hermes(self.root, (
            "import time\n"
            f"open({str(self.log)!r}, 'a', encoding='utf-8').write('x\\n')\n"
            "time.sleep(5)\n"
            "print('Hermes Agent v9.9.9 (test)')\n"
        ))
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, version_ttl=300,
                                command_timeout=0.25, auto_refresh_models=False)
        started = time.monotonic()
        snapshot = adapter.snapshot()
        elapsed = time.monotonic() - started
        self.assertTrue(snapshot.connected)
        self.assertEqual(snapshot.values["hermes_version"], "Loading...")
        self.assertLess(elapsed, 0.35)
        self.assertEqual(wait_for_version(adapter)["hermes_version"], "Unavailable")
        adapter.snapshot()
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 1)
        started = time.monotonic()
        result = adapter.invoke(VERSION_ACTION)
        self.assertFalse(result.ok)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(result.message, "Hermes version check failed.")

    def test_oversized_command_output_is_rejected(self):
        binary = make_fake_hermes(self.root, (
            "print('Hermes Agent v9.9.9 ' + 'A' * 50000)\n"
        ))
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, version_ttl=300,
                                command_timeout=1.0, output_limit=1024, auto_refresh_models=False)
        snapshot = adapter.snapshot()
        self.assertTrue(snapshot.connected)
        self.assertEqual(wait_for_version(adapter)["hermes_version"], "Unavailable")
        result = adapter.invoke(VERSION_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes version check failed.")

    def test_binary_disappearing_disables_cli_action(self):
        binary = self.fake_version()
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, auto_refresh_models=False)
        self.assertTrue(adapter.snapshot().connected)
        binary.unlink()
        result = adapter.invoke(VERSION_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes CLI is unavailable.")
        self.assertFalse(adapter.snapshot().connected)


class HermesGatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"
        try:
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            probe.bind(str(self.home / "probe.sock"))
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EACCES) and os.environ.get("MENUMENU_REQUIRE_IPC") != "1":
                self.skipTest(f"Unix socket binding is restricted: {exc}")
            raise
        else:
            probe.close()
            (self.home / "probe.sock").unlink()
        self.log = self.root / "argv.log"

    def test_gateway_indicators_and_read_only_actions(self):
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_profiles=False)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.enabled, frozenset({CONTROL_ACTION, ACTIVITY_ACTION,
                                                           JOBS_ACTION, PROFILES_ACTION,
                                                           SELECT_PROFILE_ACTION})
                             | launch_actions(adapter) | resource_actions(adapter))
            self.assertEqual(snapshot.connection_label, "Connected — gateway running")
            values = wait_for_activity(adapter)
            self.assertEqual(values, {
                "hermes_version": "1.2.3",
                "hermes_terminal_status": adapter._terminal_status_value(),
                "hermes_profile": "test",
                "hermes_gateway": "Running", "hermes_active_agents": "2",
                "hermes_session_model": "No active turn",
                "hermes_agent_state": "Idle", "hermes_work_units": "0",
                "hermes_current_activity": "No active work", "hermes_elapsed": "None",
                "hermes_pending_approvals": "None", "hermes_last_activity": "Unavailable",
                "hermes_completion_status": "No active work",
                **{key: "Unavailable" for key in USAGE_STATE_IDS},
                **EMPTY_JOBS_VALUES,
                **{key: "Unavailable" for key in SESSIONS_STATE_IDS},
                **{key: "Not loaded" for key in PROFILES_STATE_IDS},
            **RESOURCE_NOT_LOADED_VALUES,
                "hermes_default_model": "Unavailable", "hermes_provider": "Unavailable",
                "hermes_reasoning": "Unavailable", "hermes_fallbacks": "Unavailable",
            })
            self.assertIn("active-work", gateway.verbs)
            self.assertNotIn("session-ticket", gateway.verbs)
            panel = Panel("Hermes", "hermes", 1, (
                Group("g", "Status", (
                    Control("version", "Hermes version", "indicator", "hermes_version"),
                    Control("profile", "Profile", "indicator", "hermes_profile"),
                    Control("gateway", "Gateway status", "indicator", "hermes_gateway"),
                    Control("agents", "Active agents", "indicator", "hermes_active_agents"),
                    Control("refresh", "Refresh gateway status", "action", CONTROL_ACTION),
                    Control("check", "Check Hermes version", "action", VERSION_ACTION),
                )),
            )).validated()
            runtime = Runtime(adapter)
            states = runtime.display(panel)
            self.assertTrue(states["refresh"].enabled)
            self.assertFalse(states["check"].enabled)
            self.assertEqual(states["version"].value, "1.2.3")
            self.assertEqual(states["profile"].value, "test")
            self.assertEqual(states["gateway"].value, "Running")
            self.assertEqual(states["agents"].value, "2")
            result = runtime.invoke(panel, "refresh")
            self.assertTrue(result.ok)
            self.assertEqual(result.message, "Gateway running — profile test.")
            self.assertEqual(gateway.verbs[-2:], ["identify", "status"])

    def test_gateway_and_cli_actions_coexist(self):
        binary = make_fake_hermes(self.root, "print('Hermes Agent v9.9.9 (test)')\n")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.enabled, frozenset({CONTROL_ACTION, ACTIVITY_ACTION,
                                                            VERSION_ACTION,
                                                            MODELS_ACTION, CHOOSE_ACTION,
                                                            FAVORITE_ACTION, JOBS_ACTION,
                                                            PROFILES_ACTION,
                                                            SELECT_PROFILE_ACTION})
                             | launch_actions(adapter) | resource_actions(adapter))
            self.assertEqual(snapshot.values["hermes_version"], "1.2.3")
            self.assertTrue(adapter.invoke(VERSION_ACTION).ok)
            self.assertEqual(adapter.invoke(VERSION_ACTION).message, "Hermes 9.9.9")

    def test_draining_state_and_partial_status_failure(self):
        responses = {
            "status": {"protocol": 1, "id": 1, "ok": True, "result": {
                "protocol": 1, "kind": "hermes-gateway", "gateway_state": "draining",
                "active_agents": 0, "code_version": "1.2.3"}},
        }
        with FakeGateway(self.home, responses) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertEqual(snapshot.values["hermes_gateway"], "Draining")
            self.assertEqual(snapshot.values["hermes_active_agents"], "0")
            self.assertEqual(snapshot.connection_label, "Connected — gateway draining")
            self.assertEqual(adapter.invoke(CONTROL_ACTION).message, "Gateway draining — profile test.")
            self.assertEqual(gateway.verbs[:2], ["identify", "status"])
        with FakeGateway(self.home, {"status": b"bad\n"}) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
            wait_for_activity(adapter)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.values["hermes_gateway"], "Running")
            self.assertEqual(snapshot.values["hermes_active_agents"], "Unavailable")
            self.assertEqual(gateway.verbs[:2], ["identify", "status"])
            self.assertIn("active-work", gateway.verbs)

    def test_malformed_protocol_responses_are_rejected(self):
        cases = {
            "not-json": ("identify", b"not json\n"),
            "not-object": ("identify", b"[]\n"),
            "bad-protocol": ("identify", {"protocol": 2, "id": 1, "ok": True, "result": IDENTIFY}),
            "bad-id": ("identify", {"protocol": 1, "id": 2, "ok": True, "result": IDENTIFY}),
            "not-ok": ("identify", {"protocol": 1, "id": 1, "ok": False, "error": "nope"}),
            "missing-result": ("identify", {"protocol": 1, "id": 1, "ok": True}),
            "bad-result-protocol": ("identify", {"protocol": 1, "id": 1, "ok": True,
                                                 "result": {**IDENTIFY, "protocol": 2}}),
            "wrong-kind": ("identify", {"protocol": 1, "id": 1, "ok": True,
                                        "result": {**IDENTIFY, "kind": "other-service"}}),
            "wrong-runtime-protocol": ("identify", {"protocol": 1, "id": 1, "ok": True,
                                                    "result": {**IDENTIFY, "runtime_protocol": 2}}),
            "oversized": ("identify", {"protocol": 1, "id": 1, "ok": True,
                                       "result": {**IDENTIFY, "padding": "x" * 70000}}),
        }
        for name, (verb, response) in cases.items():
            with self.subTest(name=name):
                with FakeGateway(self.home, {verb: response}):
                    adapter = HermesAdapter(self.home, binary=self.missing_binary,
                                            snapshot_ttl=0, auto_refresh_models=False)
                    snapshot = adapter.snapshot()
                    self.assertFalse(snapshot.connected)
                    self.assertEqual(snapshot.enabled, frozenset())
                    self.assertFalse(adapter.invoke(CONTROL_ACTION).ok)

    def test_invalid_status_fields_become_unavailable_not_trusted_text(self):
        responses = {
            "status": {"protocol": 1, "id": 1, "ok": True, "result": {
                "protocol": 1, "kind": "hermes-gateway", "gateway_state": "running",
                "active_agents": "2", "code_version": 123}},
        }
        with FakeGateway(self.home, responses):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.values["hermes_active_agents"], "Unavailable")
            self.assertEqual(snapshot.values["hermes_version"], "1.2.3")

    def test_untrusted_socket_and_home_permissions_are_ignored(self):
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
            self.assertTrue(adapter.snapshot().connected)
            gateway.path.chmod(0o666)
            self.assertFalse(adapter.snapshot().connected)
            gateway.path.chmod(0o600)
            self.assertTrue(adapter.snapshot().connected)
            self.home.chmod(0o755)
            self.assertFalse(adapter.snapshot().connected)
            self.home.chmod(0o700)
            self.assertTrue(adapter.snapshot().connected)

    def test_direct_regular_file_is_not_a_control_socket(self):
        fake = self.home / "gateway.sock"
        fake.write_text("not a socket", encoding="utf-8")
        fake.chmod(0o600)
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
        self.assertFalse(adapter.snapshot().connected)

    def test_private_pointer_file_fallback(self):
        runtime_dir = self.home / "run"
        runtime_dir.mkdir(mode=0o700)
        runtime_dir.chmod(0o700)
        with FakeGateway(runtime_dir) as gateway:
            pointer = self.home / "gateway.sock.path"
            pointer.write_text(str(gateway.path) + "\n", encoding="utf-8")
            pointer.chmod(0o600)
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0, auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.values["hermes_profile"], "test")
            pointer.chmod(0o644)
            self.assertFalse(adapter.snapshot().connected)
            pointer.chmod(0o600)
            pointer.write_text("relative/path.sock\n", encoding="utf-8")
            self.assertFalse(adapter.snapshot().connected)

    def test_refresh_bypasses_cache_and_reports_offline(self):
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=5,
                                    auto_refresh_models=False, auto_refresh_activity=False)
            self.assertTrue(adapter.snapshot().connected)
            self.assertEqual(len(gateway.verbs), 2)
            adapter.snapshot()
            self.assertEqual(len(gateway.verbs), 2)
            self.assertTrue(adapter.invoke(CONTROL_ACTION).ok)
            self.assertEqual(len(gateway.verbs), 4)
            gateway.close()
            result = adapter.invoke(CONTROL_ACTION)
            self.assertFalse(result.ok)
            self.assertEqual(result.message, "Hermes is unavailable.")
            self.assertFalse(adapter.snapshot().connected)

    def test_refresh_offline_with_cli_present_reports_gateway_offline(self):
        binary = make_fake_hermes(self.root, "print('Hermes Agent v9.9.9 (test)')\n")
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=5, auto_refresh_models=False)
        snapshot = adapter.snapshot()
        self.assertTrue(snapshot.connected)
        result = adapter.invoke(CONTROL_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes gateway is not running.")
        self.assertEqual(adapter.snapshot().values["hermes_gateway"], "Stopped")

    def test_hanging_socket_is_bounded(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        path = self.home / "gateway.sock"
        server.bind(str(path))
        path.chmod(0o600)
        server.listen(4)
        self.addCleanup(server.close)
        accepted = []

        def accept_and_hang():
            try:
                connection, _ = server.accept()
                accepted.append(connection)
                time.sleep(2)
            except OSError:
                pass

        thread = threading.Thread(target=accept_and_hang, daemon=True)
        thread.start()
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                socket_timeout=0.2, auto_refresh_models=False)
        started = time.monotonic()
        snapshot = adapter.snapshot()
        elapsed = time.monotonic() - started
        self.assertFalse(snapshot.connected)
        self.assertLess(elapsed, 1.5)
        for connection in accepted:
            connection.close()


class HermesActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"

    def activity_values(self, units, *, active_agents=1, responses=None, timeout=5.0):
        payload = {"active_agents": active_agents, "active_work": units}
        all_responses = {
            "active-work": {"protocol": 1, "id": 1, "ok": True, "result": payload},
        }
        if responses:
            all_responses.update(responses)
        with FakeGateway(self.home, all_responses) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_activity(adapter, timeout=timeout)
            self.assertIn("active-work", gateway.verbs)
            return values

    def test_agent_states_come_from_verified_runtime_flags(self):
        cases = [
            ("idle", [], {
                "hermes_agent_state": "Idle", "hermes_work_units": "0",
                "hermes_current_activity": "No active work", "hermes_elapsed": "None",
                "hermes_pending_approvals": "None", "hermes_last_activity": "Unavailable",
                "hermes_completion_status": "No active work",
            }),
            ("working", [{"kind": "chat", "model": "m/x", "current_tool": "terminal",
                          "elapsed_s": 65.4, "idle_s": 12.2}], {
                "hermes_agent_state": "Working", "hermes_work_units": "1 total (chat 1)",
                "hermes_current_activity": "Tool activity", "hermes_elapsed": "1m 5s",
                "hermes_pending_approvals": "None", "hermes_last_activity": "12s ago",
                "hermes_completion_status": "In progress (1)",
            }),
            ("waiting", [{"kind": "chat", "model": "m/x", "waiting_for_user": True,
                          "elapsed_s": 3.2}], {
                "hermes_agent_state": "Waiting for approval",
                "hermes_work_units": "1 total (chat 1)",
                "hermes_current_activity": "Chat turn (no tool reported)",
                "hermes_elapsed": "3.2s", "hermes_pending_approvals": "1 waiting (approval/input)",
                "hermes_last_activity": "Unavailable",
                "hermes_completion_status": "Waiting for approval/input",
            }),
            ("error", [{"kind": "cron", "wedged": True, "elapsed_s": 120}], {
                "hermes_agent_state": "Error", "hermes_work_units": "1 total (cron 1)",
                "hermes_current_activity": "cron 1", "hermes_elapsed": "2m 0s",
                "hermes_pending_approvals": "None", "hermes_last_activity": "Unavailable",
                "hermes_completion_status": "Error reported",
            }),
        ]
        for name, units, expected in cases:
            with self.subTest(name=name):
                values = self.activity_values(units)
                for key, value in expected.items():
                    self.assertEqual(values[key], value, key)

    def test_multiple_chats_report_max_elapsed_recent_activity_and_waiting_count(self):
        values = self.activity_values([
            {"kind": "chat", "model": "m/one", "current_tool": "terminal",
             "elapsed_s": 65.4, "idle_s": 12.2, "waiting_for_user": True},
            {"kind": "chat", "model": "m/two", "elapsed_s": 130.2, "idle_s": 0.5,
             "waiting_for_user": True},
        ])
        self.assertEqual(values["hermes_session_model"], "Multiple models")
        self.assertEqual(values["hermes_agent_state"], "Waiting for approval")
        self.assertEqual(values["hermes_work_units"], "2 total (chat 2)")
        self.assertEqual(values["hermes_current_activity"], "Tool activity (2 chats)")
        self.assertEqual(values["hermes_elapsed"], "2m 10s")
        self.assertEqual(values["hermes_pending_approvals"], "2 waiting (approval/input)")
        self.assertEqual(values["hermes_last_activity"], "0.5s ago")
        self.assertEqual(values["hermes_completion_status"], "Waiting for approval/input")

    def test_elapsed_time_never_infers_idle_stuck_or_waiting(self):
        values = self.activity_values([{"kind": "chat", "model": "m/x", "elapsed_s": 999999,
                                        "idle_s": 999999}])
        self.assertEqual(values["hermes_agent_state"], "Working")
        self.assertEqual(values["hermes_pending_approvals"], "None")
        self.assertEqual(values["hermes_completion_status"], "In progress (1)")
        self.assertEqual(values["hermes_elapsed"], "277h 46m")
        self.assertEqual(values["hermes_last_activity"], "277h 46m ago")

    def test_malformed_active_work_is_unavailable_not_idle(self):
        with FakeGateway(self.home, {"active-work": {
                "protocol": 1, "id": 1, "ok": True, "result": {"active_agents": 0}}}) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_activity(adapter)
            for key in ACTIVITY_VALUES_IDS:
                self.assertEqual(values[key], "Unavailable", key)
            self.assertNotEqual(values["hermes_agent_state"], "Idle")
            self.assertIn("active-work", gateway.verbs)

    def test_gateway_degraded_reports_error_and_refresh_action_verifies(self):
        responses = {"status": {"protocol": 1, "id": 1, "ok": True, "result": {
            "protocol": 1, "kind": "hermes-gateway", "gateway_state": "degraded",
            "active_agents": 1, "code_version": "1.2.3"}}}
        with FakeGateway(self.home, responses) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_activity(adapter)
            self.assertEqual(values["hermes_gateway"], "Degraded")
            self.assertEqual(values["hermes_agent_state"], "Error")
            self.assertEqual(values["hermes_completion_status"], "Gateway error")
            self.assertIn(ACTIVITY_ACTION, adapter.snapshot().enabled)
            result = adapter.invoke(ACTIVITY_ACTION)
            self.assertTrue(result.ok)
            self.assertEqual(result.message, "Agent activity refreshed — Error.")
            self.assertNotIn("session-ticket", gateway.verbs)

    def test_activity_action_enabled_with_gateway_and_disabled_offline_cli(self):
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertIn(ACTIVITY_ACTION, snapshot.enabled)
            result = adapter.invoke(ACTIVITY_ACTION)
            self.assertTrue(result.ok)
            self.assertEqual(result.message, "Agent activity refreshed — Idle.")
            self.assertIn("active-work", gateway.verbs)
        binary = make_fake_hermes(self.root, "print('Hermes Agent v9.9.9 (test)')\\n")
        offline = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        snapshot = offline.snapshot()
        self.assertNotIn(ACTIVITY_ACTION, snapshot.enabled)
        result = offline.invoke(ACTIVITY_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes gateway is not running.")

    def test_activity_polling_runs_in_background_without_blocking_snapshot(self):
        def slow_active_work(connection, request):
            time.sleep(0.5)
            body = {"protocol": 1, "id": request.get("id"), "ok": True, "result": {
                "active_agents": 1, "active_work": [{
                    "kind": "chat", "model": "live/model", "current_tool": "terminal",
                    "elapsed_s": 12.5, "idle_s": 1.0}]}}
            connection.sendall(json.dumps(body).encode("utf-8") + b"\n")

        with FakeGateway(self.home, {"active-work": slow_active_work}) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False, socket_timeout=0.2,
                                    activity_timeout=2.0)
            started = time.monotonic()
            snapshot = adapter.snapshot()
            elapsed = time.monotonic() - started
            self.assertLess(elapsed, 0.35)
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.values["hermes_agent_state"], "Loading...")
            values = wait_for_activity(adapter, timeout=3.0)
            self.assertEqual(values["hermes_agent_state"], "Working")
            self.assertEqual(values["hermes_session_model"], "live/model")
            self.assertEqual(values["hermes_elapsed"], "12s")
            self.assertIn("active-work", gateway.verbs)


class HermesModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"
        self.log = self.root / "model-argv.log"
        self.responses_file = self.root / "responses.json"
        self.responses = {
            "config get model --json": {"stdout": json.dumps({
                "default": "default/model", "provider": "testprov",
                "base_url": "https://private.example/v1", "api_key": "private-model-key"})},
            "config get agent.reasoning_effort --json": {
                "stdout": json.dumps("high"),
                "stderr": "warning: value comes from config file\n"},
            "config get fallback_providers --json": {"stdout": json.dumps([
                {"provider": "backup", "model": "backup/model",
                 "api_key": "private-fallback-key", "base_url": "https://private.example/v2"}])},
            "config get fallback_model --json": {
                "stderr": "Config key not set: fallback_model\n", "code": 1},
        }
        self.write_responses()
        self.binary = make_fake_hermes(self.root, (
            MODEL_RESPONSE_SCRIPT
            .replace("LOG", repr(str(self.log)))
            .replace("RESPONSES", repr(str(self.responses_file)))
        ))

    def write_responses(self):
        self.responses_file.write_text(json.dumps(self.responses), encoding="utf-8")

    def test_background_model_config_indicators_are_read_only_and_credential_free(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
        first = adapter.snapshot()
        self.assertTrue(first.connected)
        self.assertEqual(first.enabled, frozenset({CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION,
                                                   CHOOSE_ACTION, FAVORITE_ACTION, JOBS_ACTION,
                                                   PROFILES_ACTION, SELECT_PROFILE_ACTION})
                         | launch_actions(adapter) | resource_actions(adapter))
        self.assertEqual(first.connection_label, "Hermes CLI available — gateway offline")
        values = wait_for_models(adapter)
        self.assertEqual(values["hermes_default_model"], "default/model")
        self.assertEqual(values["hermes_provider"], "testprov")
        self.assertEqual(values["hermes_reasoning"], "high")
        self.assertEqual(values["hermes_fallbacks"], "backup:backup/model")
        self.assertEqual(values["hermes_session_model"], "Unavailable")
        self.assertNotEqual(values["hermes_session_model"], values["hermes_default_model"])
        text = repr(dict(adapter.snapshot().values)) + repr(adapter.invoke(MODELS_ACTION))
        self.assertNotIn("private-model-key", text)
        self.assertNotIn("private-fallback-key", text)
        self.assertNotIn("private.example", text)
        seen = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        allowed = {"--version", "config get model --json",
                   "config get agent.reasoning_effort --json",
                   "config get fallback_providers --json", "config get fallback_model --json"}
        for args in seen:
            if args == ["--version"]:
                continue
            self.assertEqual(args[:2], ["-p", "default"], args)
            self.assertIn(" ".join(args[2:]), allowed)
        self.assertIn(["-p", "default", "config", "get", "model", "--json"], seen)

    def test_refresh_action_reloads_changed_configuration(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
        wait_for_models(adapter)
        self.assertEqual(adapter.snapshot().values["hermes_default_model"], "default/model")
        self.responses["config get model --json"] = {"stdout": json.dumps({
            "default": "changed/model", "provider": "changedprov"})}
        self.responses["config get fallback_providers --json"] = {"stdout": "[]"}
        self.write_responses()
        result = adapter.invoke(MODELS_ACTION)
        self.assertTrue(result.ok)
        self.assertEqual(result.message, "Refreshing model configuration...")
        wait_for_model_worker(adapter)
        values = adapter.snapshot().values
        self.assertEqual(values["hermes_default_model"], "changed/model")
        self.assertEqual(values["hermes_provider"], "changedprov")
        self.assertEqual(values["hermes_fallbacks"], "None")
        self.assertEqual(adapter.snapshot().notice, "Model configuration refreshed.")

    def test_configured_default_is_never_shown_as_live_session_model(self):
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            values = wait_for_models(adapter)
            values = wait_for_activity(adapter)
            self.assertEqual(values["hermes_default_model"], "default/model")
            self.assertEqual(values["hermes_session_model"], "No active turn")
            self.assertIn("active-work", gateway.verbs)

    def test_reasoning_forms_and_missing_values(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
        wait_for_models(adapter)
        self.assertEqual(adapter.snapshot().values["hermes_reasoning"], "high")
        self.responses["config get agent.reasoning_effort --json"] = {
            "stdout": json.dumps({"enabled": False})}
        self.write_responses()
        adapter.invoke(MODELS_ACTION)
        wait_for_model_worker(adapter)
        self.assertEqual(adapter.snapshot().values["hermes_reasoning"], "Disabled")
        self.responses["config get agent.reasoning_effort --json"] = {
            "stdout": json.dumps({"enabled": True, "effort": "thinking"})}
        self.write_responses()
        adapter.invoke(MODELS_ACTION)
        wait_for_model_worker(adapter)
        self.assertEqual(adapter.snapshot().values["hermes_reasoning"], "thinking")
        self.responses["config get agent.reasoning_effort --json"] = {
            "stderr": "Config key not set: agent.reasoning_effort\n", "code": 1}
        self.write_responses()
        adapter.invoke(MODELS_ACTION)
        wait_for_model_worker(adapter)
        self.assertEqual(adapter.snapshot().values["hermes_reasoning"], "Not set")

    def test_fallback_merge_dedupe_and_truncation(self):
        long_provider = "provider-" + "p" * 30
        long_model = "model-" + "m" * 50
        self.responses["config get fallback_providers --json"] = {"stdout": json.dumps([
            {"provider": "provA", "model": "modelA"},
            {"provider": "provB", "model": "modelB"},
            {"provider": long_provider, "model": long_model},
        ])}
        self.responses["config get fallback_model --json"] = {"stdout": json.dumps(
            {"provider": "provA", "model": "modelA"})}
        self.write_responses()
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
        values = wait_for_models(adapter)
        self.assertNotIn("provA:modelA, provA:modelA", values["hermes_fallbacks"])
        self.assertLessEqual(len(values["hermes_fallbacks"]), 80)
        self.assertIn("(+2 more)", values["hermes_fallbacks"])
        self.assertTrue(values["hermes_fallbacks"].endswith("(+2 more)"))

    def test_model_probe_timeout_is_bounded_and_other_fields_survive(self):
        self.responses["config get model --json"] = {"sleep": 5, "stdout": json.dumps({})}
        self.write_responses()
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                model_command_timeout=0.2)
        started = time.monotonic()
        snapshot = adapter.snapshot()
        values = wait_for_models(adapter, timeout=4)
        self.assertLess(time.monotonic() - started, 4)
        self.assertTrue(snapshot.connected)
        self.assertEqual(values["hermes_default_model"], "Unavailable")
        self.assertEqual(values["hermes_provider"], "Unavailable")
        self.assertEqual(values["hermes_reasoning"], "high")
        self.assertEqual(values["hermes_fallbacks"], "backup:backup/model")

    def test_model_action_requires_cli_and_auto_refresh_can_be_disabled(self):
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
        result = adapter.invoke(MODELS_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes CLI is unavailable.")
        disabled = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                 auto_refresh_models=False)
        snapshot = disabled.snapshot()
        self.assertEqual(snapshot.values["hermes_default_model"], "Not loaded")
        wait_for_version(disabled)
        self.assertFalse(disabled._model_loading)
        preexisting = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(preexisting)
        self.assertTrue(all(args == ["--version"] for args in preexisting), preexisting)
        disabled.invoke(MODELS_ACTION)
        wait_for_model_worker(disabled)
        self.assertEqual(disabled.snapshot().values["hermes_default_model"], "default/model")

    def test_live_session_model_comes_only_from_active_work(self):
        cases = [
            ("one-chat", {"active_work": [{"kind": "chat", "model": "live/model-x"}]},
             "live/model-x"),
            ("same-model", {"active_work": [{"kind": "chat", "model": "live/model-x"},
                                            {"kind": "chat", "model": "live/model-x"}]},
             "live/model-x"),
            ("two-models", {"active_work": [{"kind": "chat", "model": "live/model-x"},
                                            {"kind": "chat", "model": "live/model-y"}]},
             "Multiple models"),
            ("no-chat", {"active_work": [{"kind": "cron", "job_id": "job-1"}]},
             "No active turn"),
            ("empty", {"active_work": []}, "No active turn"),
            ("malformed", {"active_work": "not-a-list"}, "Unavailable"),
            ("missing", {}, "Unavailable"),
        ]
        for name, result, expected in cases:
            with self.subTest(name=name):
                responses = {"active-work": {"protocol": 1, "id": 1, "ok": True, "result": result}}
                with FakeGateway(self.home, responses) as gateway:
                    adapter = HermesAdapter(self.home, binary=self.missing_binary,
                                            snapshot_ttl=0, auto_refresh_models=False)
                    values = wait_for_activity(adapter)
                    self.assertEqual(values["hermes_session_model"], expected)
                    self.assertEqual(gateway.verbs[:2], ["identify", "status"])
                    self.assertIn("active-work", gateway.verbs)

    def test_active_work_response_validation_and_no_private_fields_are_displayed(self):
        responses = {"active-work": {"protocol": 1, "id": 1, "ok": True, "result": {
            "active_work": [{"kind": "chat", "model": "live/model-x", "current_tool": "secret-tool",
                             "session": "private-session-key"}],
            "pid": 123}}}
        with FakeGateway(self.home, responses) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_activity(adapter)
            text = repr(values)
            self.assertIn("live/model-x", text)
            self.assertEqual(values["hermes_agent_state"], "Working")
            self.assertEqual(values["hermes_current_activity"], "Tool activity")
            self.assertNotIn("private-session-key", text)
            self.assertNotIn("secret-tool", text)
            self.assertIn("active-work", gateway.verbs)
            self.assertNotIn("session-ticket", gateway.verbs)


    def test_sticky_active_profile_does_not_redirect_model_cli_target(self):
        work_home = self.home / "profiles" / "work"
        work_home.mkdir(mode=0o700, parents=True)
        (work_home / "config.yaml").write_text("model:\n  default: work/model\n", encoding="utf-8")
        (work_home / "config.yaml").chmod(0o600)
        active = self.home / "active_profile"
        active.write_text("work\n", encoding="utf-8")
        active.chmod(0o600)
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
        wait_for_models(adapter)
        seen = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        model_calls = [args for args in seen if args[:1] != ["--version"]]
        self.assertTrue(model_calls)
        self.assertTrue(all(args[:2] == ["-p", "default"] for args in model_calls), model_calls)

class HermesSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"
        self.log = self.root / "selection-argv.log"
        self.state_file = self.root / "config-state.json"
        self.behavior_file = self.root / "behavior.json"
        self.initial_state = {
            "default": "old/model",
            "provider": "openrouter",
            "base_url": "https://openrouter.ai/api/v1",
            "api_mode": "chat_completions",
        }
        self.write_state(self.initial_state)
        self.binary = make_fake_hermes(self.root, (
            SELECTION_SCRIPT
            .replace("LOG", repr(str(self.log)))
            .replace("STATE", repr(str(self.state_file)))
            .replace("BEHAVIOR", repr(str(self.behavior_file)))
        ))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding="utf-8")

    def read_state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def write_behavior(self, behavior):
        self.behavior_file.write_text(json.dumps(behavior), encoding="utf-8")

    def raw_log_args(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def log_args(self):
        calls = []
        for args in self.raw_log_args():
            calls.append(args[2:] if len(args) >= 2 and args[0] == "-p" else args)
        return calls

    @staticmethod
    def choice_id(provider, model):
        return json.dumps([provider, model], separators=(",", ":"))

    def test_choices_use_local_inventory_current_config_and_scope_detail(self):
        cache = self.home / "cache"
        cache.mkdir(mode=0o700)
        (cache / "model_catalog.json").write_text(json.dumps({
            "version": 1,
            "providers": {
                "openrouter": {"models": [{"id": "a/model1"}, {"id": "b/model2"}]},
                "nous": {"models": [{"id": "n/model"}]},
            },
        }), encoding="utf-8")
        (self.home / "provider_models_cache.json").write_text(json.dumps({
            "openrouter": {"models": ["live/model"]},
        }), encoding="utf-8")
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0)
        wait_for_models(adapter)
        choices = adapter.choices(CHOOSE_ACTION)
        pairs = {(choice.group, choice.label) for choice in choices}
        self.assertIn(("openrouter", "a/model1"), pairs)
        self.assertIn(("openrouter", "live/model"), pairs)
        self.assertIn(("nous", "n/model"), pairs)
        self.assertIn(("openrouter", "old/model"), pairs)
        sample = next(choice for choice in choices if choice.label == "a/model1")
        self.assertIn("Scope: persistent default", sample.detail)
        self.assertIn("Current default: old/model (openrouter)", sample.detail)
        self.assertIn("Running sessions are not changed", sample.detail)
        self.assertEqual(adapter.choices(MODELS_ACTION), ())
        self.assertEqual(adapter.choices(FAVORITE_ACTION), choices)

    def test_same_provider_default_change_is_verified_and_preserves_route(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        result = adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("openrouter", "new/model"))
        self.assertTrue(result.ok)
        self.assertIn("Applying default model new/model (openrouter)", result.message)
        self.assertNotIn("set to", result.message)
        wait_for_apply(adapter)
        state = self.read_state()
        self.assertEqual(state["default"], "new/model")
        self.assertEqual(state["provider"], "openrouter")
        self.assertEqual(state["base_url"], self.initial_state["base_url"])
        self.assertEqual(state["api_mode"], self.initial_state["api_mode"])
        snapshot = adapter.snapshot()
        self.assertEqual(snapshot.values["hermes_default_model"], "new/model")
        self.assertEqual(snapshot.values["hermes_provider"], "openrouter")
        self.assertTrue(snapshot.notice.startswith(
            "Default model set to new/model (openrouter) and verified."))
        sets = [args for args in self.log_args() if args[:3] == ["config", "set", "model.default"]]
        self.assertEqual(sets, [["config", "set", "model.default", "new/model"]])
        self.assertTrue(adapter.wait_for_background_workers())

    def test_provider_change_clears_route_and_verifies(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        state = self.read_state()
        self.assertEqual(state["default"], "n/model")
        self.assertEqual(state["provider"], "nous")
        self.assertNotIn("base_url", state)
        self.assertNotIn("api_mode", state)
        self.assertIn("verified", adapter.snapshot().notice)
        set_calls = [args for args in self.log_args() if args[:2] == ["config", "set"]]
        self.assertEqual(set_calls, [
            ["config", "set", "model.provider", "nous"],
            ["config", "set", "model.default", "n/model"],
        ])
        self.assertTrue(adapter.wait_for_background_workers())

    def test_stale_route_is_detected_and_restored(self):
        state = dict(self.initial_state, base_url="https://private.example/v1")
        self.write_state(state)
        self.write_behavior({"keep_route": True})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), state)
        notice = adapter.snapshot().notice
        self.assertIsNotNone(notice)
        self.assertIn("Model change failed: previous endpoint would remain active", notice)
        self.assertIn("previous configuration restored and verified.", notice)
        self.assertTrue(adapter.wait_for_background_workers())

    def test_provider_change_with_inline_credentials_is_refused(self):
        state = dict(self.initial_state, api_key="dummy-secret-value")
        self.write_state(state)
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), state)
        notice = adapter.snapshot().notice
        self.assertIn("endpoint-bound credentials", notice)
        self.assertNotIn("dummy-secret-value", notice)
        self.assertFalse(any(args[:2] == ["config", "set"] for args in self.log_args()))
        self.assertTrue(adapter.wait_for_background_workers())

    def test_failed_default_change_rolls_back_provider_and_route(self):
        self.write_behavior({"fail_key": "model.default"})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), self.initial_state)
        notice = adapter.snapshot().notice
        self.assertIsNotNone(notice)
        self.assertIn("Model change failed: default model set failed", notice)
        self.assertIn("previous configuration restored and verified.", notice)
        self.assertTrue(adapter.wait_for_background_workers())

    def test_uncertain_recovery_is_reported_when_restore_verification_fails(self):
        self.write_behavior({"fail_get_after_set": True})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        notice = adapter.snapshot().notice
        self.assertIsNotNone(notice)
        self.assertIn("Model change failed", notice)
        self.assertIn("recovery could not be verified; check Hermes configuration manually.",
                      notice)
        self.assertNotIn("restored and verified", notice)
        self.assertTrue(adapter.wait_for_background_workers())

    def test_already_selected_model_needs_no_config_write(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("openrouter", "old/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), self.initial_state)
        self.assertEqual(adapter.snapshot().notice,
                         "Default model is already old/model (openrouter).")
        self.assertFalse(any(args[:2] == ["config", "set"] for args in self.log_args()))
        self.assertTrue(adapter.wait_for_background_workers())

    def test_invalid_choice_and_missing_binary_are_rejected(self):
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        for bad in ("not-json", "[]", json.dumps(["-bad", "model"]),
                    json.dumps(["provider", "bad model"]), json.dumps(["only-one"])):
            result = adapter.invoke_choice(CHOOSE_ACTION, bad)
            self.assertFalse(result.ok)
            self.assertEqual(result.message, "Invalid model selection.")
        self.assertFalse(adapter.invoke(CHOOSE_ACTION).ok)
        missing = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        result = missing.invoke_choice(FAVORITE_ACTION, self.choice_id("openrouter", "old/model"))
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes CLI is unavailable.")


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class HermesUsageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"

    def default_rows(self):
        from datetime import datetime
        now = time.time()
        day_start = (datetime.now().astimezone().replace(hour=0, minute=0, second=0,
                                                         microsecond=0).timestamp())
        current_start = max(day_start + 1, now - 30)
        earlier_start = max(day_start + 0.5, current_start - 10)
        private_config = json.dumps({
            "_usage_anchor": {"prompt_tokens": 3000, "completion_tokens": 200,
                              "base_last_fp": "private-fingerprint"},
            "_context_route": {"context_length": 10000, "base_url": "https://private.example"},
            "api_key": "private-key",
        })
        earlier_config = json.dumps({
            "_usage_anchor": {"prompt_tokens": 900, "completion_tokens": 50},
            "_context_route": {"context_length": 4000},
        })
        sessions = [
            {"id": "session-current", "model": "m/one", "started_at": current_start,
             "last_activity_at": now, "input_tokens": 1000, "output_tokens": 200,
             "cache_read_tokens": 5000, "cache_write_tokens": 50,
             "estimated_cost_usd": 0.1234, "actual_cost_usd": None,
             "cost_status": "estimated", "model_config": private_config, "api_call_count": 6},
            {"id": "session-earlier", "model": "m/two", "started_at": earlier_start,
             "last_activity_at": now - 20, "input_tokens": 200, "output_tokens": 50,
             "cache_read_tokens": 100, "cache_write_tokens": 0,
             "estimated_cost_usd": 0.02, "actual_cost_usd": 0.02,
             "cost_status": "actual", "model_config": earlier_config, "api_call_count": 2},
            {"id": "session-old", "model": "m/old", "started_at": day_start - 3600,
             "last_activity_at": day_start - 3500, "input_tokens": 99999,
             "output_tokens": 999, "cache_read_tokens": 0, "cache_write_tokens": 0,
             "estimated_cost_usd": 9.99, "actual_cost_usd": None,
             "cost_status": "estimated", "model_config": None, "api_call_count": 1},
        ]
        model_usage = [
            {"session_id": "session-current", "model": "m/one", "billing_provider": "prov-a",
             "task": "", "api_call_count": 4, "input_tokens": 1000, "output_tokens": 200,
             "cache_read_tokens": 5000, "cache_write_tokens": 50},
            {"session_id": "session-current", "model": "m/one", "billing_provider": "prov-a",
             "task": "compression", "api_call_count": 2, "input_tokens": 100,
             "output_tokens": 20, "cache_read_tokens": 10, "cache_write_tokens": 0},
            {"session_id": "session-earlier", "model": "m/two", "billing_provider": "prov-b",
             "task": "", "api_call_count": 2, "input_tokens": 200, "output_tokens": 50,
             "cache_read_tokens": 100, "cache_write_tokens": 0},
            {"session_id": "session-old", "model": "m/old", "billing_provider": "prov-old",
             "task": "", "api_call_count": 1, "input_tokens": 99999, "output_tokens": 999,
             "cache_read_tokens": 0, "cache_write_tokens": 0},
        ]
        return sessions, model_usage

    def test_usage_and_context_values_distinguish_scopes_estimates_and_context(self):
        sessions, model_usage = self.default_rows()
        database = write_usage_database(self.home, sessions, model_usage)
        before = database.read_bytes()
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_usage(adapter)
            self.assertEqual(values["hermes_session_input_tokens"], "1,000")
            self.assertEqual(values["hermes_session_output_tokens"], "200")
            self.assertEqual(values["hermes_session_cached_tokens"], "5,050")
            self.assertEqual(values["hermes_daily_input_tokens"], "1,200")
            self.assertEqual(values["hermes_daily_output_tokens"], "250")
            self.assertEqual(values["hermes_daily_cached_tokens"], "5,150")
            self.assertEqual(values["hermes_context_used"], "3,200 tokens")
            self.assertEqual(values["hermes_context_limit"], "10,000 tokens")
            self.assertEqual(values["hermes_context_percent"], "32%")
            self.assertEqual(values["hermes_session_cost_estimated"], "~$0.12")
            self.assertEqual(values["hermes_session_cost_actual"], "Unavailable")
            self.assertEqual(values["hermes_daily_cost_estimated"], "~$0.14")
            self.assertEqual(values["hermes_daily_cost_actual"], "$0.02 (partial)")
            self.assertEqual(values["hermes_compressions"], "2")
            self.assertEqual(values["hermes_usage_by_model"], "m/one 6.4K; m/two 350")
            self.assertEqual(values["hermes_usage_by_provider"], "prov-a 6.4K; prov-b 350")
            self.assertNotIn("private-key", repr(values))
            self.assertNotIn("private.example", repr(values))
            self.assertNotIn("private-fingerprint", repr(values))
            self.assertNotIn("session-current", repr(values))
            self.assertNotIn("session-earlier", repr(values))
            import hashlib
            expected_ref = hashlib.sha256(b"session-current").hexdigest()[:8]
            session_label = values["hermes_usage_session"]
            self.assertIn("Most recent session", session_label)
            self.assertIn("local", session_label)
            self.assertNotIn("m/one", session_label)
            self.assertIn(f"ref {expected_ref}", session_label)
            self.assertIn(USAGE_ACTION, adapter.snapshot().enabled)
            self.assertNotIn("session-ticket", gateway.verbs)
        self.assertEqual(database.read_bytes(), before)

    def test_missing_values_are_unavailable_never_zero(self):
        from datetime import datetime
        now = time.time()
        day_start = (datetime.now().astimezone().replace(hour=0, minute=0, second=0,
                                                         microsecond=0).timestamp())
        write_usage_database(self.home, [{
            "id": "session-empty", "model": None, "started_at": max(day_start + 1, now - 5),
            "last_activity_at": now, "input_tokens": None, "output_tokens": None,
            "cache_read_tokens": None, "cache_write_tokens": None,
            "estimated_cost_usd": None, "actual_cost_usd": None,
            "cost_status": "unknown", "model_config": "{}", "api_call_count": 0,
        }], [])
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_usage(adapter)
            for key in USAGE_STATE_IDS:
                if key == "hermes_usage_session":
                    self.assertIn("Most recent session", values[key])
                    self.assertNotIn("session-empty", values[key])
                    continue
                self.assertEqual(values[key], "Unavailable", key)
                self.assertNotEqual(values[key], "0", key)

    def test_session_actual_cost_and_full_context_percent(self):
        from datetime import datetime
        now = time.time()
        day_start = (datetime.now().astimezone().replace(hour=0, minute=0, second=0,
                                                         microsecond=0).timestamp())
        config = json.dumps({"_usage_anchor": {"prompt_tokens": 950, "completion_tokens": 50},
                             "_context_route": {"context_length": 1000}})
        write_usage_database(self.home, [{
            "id": "session-actual", "model": "m/actual", "started_at": max(day_start + 1, now - 5),
            "last_activity_at": now, "input_tokens": 10, "output_tokens": 5,
            "cache_read_tokens": 0, "cache_write_tokens": 0,
            "estimated_cost_usd": 0.02, "actual_cost_usd": 0.02,
            "cost_status": "actual", "model_config": config, "api_call_count": 1,
        }], [{"session_id": "session-actual", "model": "m/actual",
              "billing_provider": "prov-a", "task": "", "api_call_count": 1,
              "input_tokens": 10, "output_tokens": 5, "cache_read_tokens": 0,
              "cache_write_tokens": 0}])
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_usage(adapter)
            self.assertEqual(values["hermes_session_cost_estimated"], "~$0.02")
            self.assertEqual(values["hermes_session_cost_actual"], "$0.02")
            self.assertEqual(values["hermes_daily_cost_actual"], "$0.02")
            self.assertEqual(values["hermes_context_used"], "1,000 tokens")
            self.assertEqual(values["hermes_context_limit"], "1,000 tokens")
            self.assertEqual(values["hermes_context_percent"], "100%")

    def test_missing_database_and_untrusted_permissions_are_unavailable(self):
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertNotIn(USAGE_ACTION, snapshot.enabled)
            for key in USAGE_STATE_IDS:
                self.assertEqual(snapshot.values[key], "Unavailable", key)
            result = adapter.invoke(USAGE_ACTION)
            self.assertFalse(result.ok)
            self.assertEqual(result.message, "Usage data is unavailable.")
            sessions, model_usage = self.default_rows()
            database = write_usage_database(self.home, sessions, model_usage)
            database.chmod(0o644)
            snapshot = adapter.snapshot()
            self.assertNotIn(USAGE_ACTION, snapshot.enabled)
            self.assertEqual(snapshot.values["hermes_session_input_tokens"], "Unavailable")
            database.chmod(0o600)
            snapshot = adapter.snapshot()
            self.assertIn(USAGE_ACTION, snapshot.enabled)

    def test_incompatible_schema_is_unavailable_without_crashing(self):
        database = self.home / "state.db"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE sessions (id TEXT)")
        connection.commit()
        connection.close()
        database.chmod(0o600)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_usage(adapter)
            for key in USAGE_STATE_IDS:
                self.assertEqual(values[key], "Unavailable", key)

    def test_refresh_usage_action_is_background_and_publishes_notice(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module
        sessions, model_usage = self.default_rows()
        write_usage_database(self.home, sessions, model_usage)
        original = adapter_module._read_usage_database

        def slow_read(path):
            time.sleep(0.4)
            return original(path)

        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_usage=False)
            snapshot = adapter.snapshot()
            self.assertIn(USAGE_ACTION, snapshot.enabled)
            self.assertEqual(snapshot.values["hermes_session_input_tokens"], "Not loaded")
            with patch("menumenu_hermes.adapter._read_usage_database", side_effect=slow_read):
                started = time.monotonic()
                result = adapter.invoke(USAGE_ACTION)
                elapsed = time.monotonic() - started
                self.assertLess(elapsed, 0.25)
                self.assertTrue(result.ok)
                self.assertEqual(result.message, "Refreshing usage and context...")
                self.assertEqual(adapter.snapshot().values["hermes_session_input_tokens"],
                                 "Loading...")
                wait_for_usage_worker(adapter)
            self.assertEqual(adapter.snapshot().notice, "Usage and context refreshed.")
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_session_input_tokens"], "1,000")
            self.assertEqual(values["hermes_context_percent"], "32%")


def wait_for_jobs(adapter: HermesAdapter, timeout: float = 5.0) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._jobs_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._jobs_lock:
            loaded = adapter._jobs_loaded
            loading = adapter._jobs_loading
        if loading:
            time.sleep(0.02)
            continue
        if not loaded:
            adapter.snapshot()
            time.sleep(0.02)
            continue
        snapshot = adapter.snapshot()
        if not snapshot.connected:
            time.sleep(0.02)
            continue
        values = dict(snapshot.values)
        if all(key in values and values[key] not in {"Loading...", "Not loaded"}
               for key in JOBS_STATE_IDS):
            return values
        time.sleep(0.02)
    raise AssertionError("Scheduled job data did not finish loading.")


def wait_for_job_action(adapter: HermesAdapter, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        thread = adapter._job_action_thread
        if thread is not None and thread.is_alive():
            thread.join(max(0.01, min(0.1, deadline - time.monotonic())))
            continue
        with adapter._job_action_lock:
            running = adapter._job_action_running
        if not running:
            return
        time.sleep(0.02)
    raise AssertionError("Scheduled job action did not finish.")


def iso_at(epoch: float) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(epoch).astimezone().isoformat()


def write_jobs_store(home: Path, jobs: list[dict]) -> Path:
    cron_dir = home / "cron"
    cron_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    cron_dir.chmod(0o700)
    path = cron_dir / "jobs.json"
    path.write_text(json.dumps({"jobs": jobs, "updated_at": iso_at(time.time())}),
                    encoding="utf-8")
    path.chmod(0o600)
    return path


def write_executions_store(home: Path, rows: list[dict],
                           incidents: list[dict] | None = None) -> Path:
    cron_dir = home / "cron"
    cron_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    cron_dir.chmod(0o700)
    database = cron_dir / "executions.db"
    if database.exists():
        database.unlink()
    connection = sqlite3.connect(database)
    connection.executescript("""
        CREATE TABLE executions (
            id TEXT PRIMARY KEY, job_id TEXT NOT NULL, source TEXT NOT NULL,
            process_id TEXT NOT NULL, pid INTEGER NOT NULL, process_started_at INTEGER,
            status TEXT NOT NULL, claimed_at TEXT NOT NULL, started_at TEXT,
            finished_at TEXT, error TEXT, delivery_outcome TEXT,
            scheduled_instant TEXT
        );
        CREATE TABLE cron_incidents (
            id TEXT PRIMARY KEY, job_id TEXT NOT NULL, error_sig TEXT NOT NULL,
            state TEXT NOT NULL, failure_type TEXT NOT NULL DEFAULT 'unknown',
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
            error TEXT NOT NULL, output_file TEXT
        );
    """)
    for index, row in enumerate(rows):
        values = {
            "id": row.get("id", f"exec-{index}"), "job_id": row["job_id"],
            "source": "cli", "process_id": "proc", "pid": 123,
            "process_started_at": None, "status": row.get("status", "completed"),
            "claimed_at": row.get("claimed_at", iso_at(time.time())),
            "started_at": row.get("started_at"), "finished_at": row.get("finished_at"),
            "error": row.get("error"), "delivery_outcome": row.get("delivery_outcome"),
        }
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        connection.execute(f"INSERT INTO executions ({columns}) VALUES ({marks})",
                           tuple(values.values()))
    for index, incident in enumerate(incidents or []):
        values = {
            "id": incident.get("id", f"inc-{index}"), "job_id": incident["job_id"],
            "error_sig": "sig", "state": incident.get("state", "detected"),
            "failure_type": incident.get("failure_type", "timeout"),
            "first_seen_at": iso_at(time.time() - 100),
            "last_seen_at": iso_at(time.time() - 10),
            "error": incident.get("error", "failure"), "output_file": None,
        }
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        connection.execute(f"INSERT INTO cron_incidents ({columns}) VALUES ({marks})",
                           tuple(values.values()))
    connection.commit()
    connection.close()
    database.chmod(0o600)
    return database


def write_scheduler_heartbeat(home: Path, age: float = 1.0, pid: int | None = None,
                              success_age: float | None = None) -> None:
    cron_dir = home / "cron"
    cron_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    cron_dir.chmod(0o700)
    now = time.time()
    heartbeat = cron_dir / "ticker_heartbeat"
    heartbeat.write_text(f"{now - age} {os.getpid() if pid is None else pid}", encoding="utf-8")
    heartbeat.chmod(0o600)
    success = cron_dir / "ticker_last_success"
    success.write_text(str(now - (age if success_age is None else success_age)),
                       encoding="utf-8")
    success.chmod(0o600)


def make_fake_job_cli(root: Path, mode: str = "success") -> Path:
    log = root / "job-cli.log"
    script = root / "fake-hermes-jobs"
    body = f"""
import json, os, sys, time
from datetime import datetime
from pathlib import Path
MODE = {mode!r}
log = Path({str(log)!r})
raw_args = sys.argv[1:]
with log.open("a", encoding="utf-8") as handle:
    handle.write(" ".join(raw_args) + "\\n")
args = raw_args[2:] if len(raw_args) >= 2 and raw_args[0] == "-p" else raw_args
if {mode!r} == "fail":
    print("boom: private detail")
    raise SystemExit(1)
if {mode!r} == "sleep":
    time.sleep(1.0)
    raise SystemExit(0)
if {mode!r} == "noop":
    raise SystemExit(0)
if len(args) >= 3 and args[0] == "cron":
    import sqlite3
    home = Path(os.environ.get("HERMES_HOME", ""))
    jobs_file = home / "cron" / "jobs.json"
    data = json.loads(jobs_file.read_text(encoding="utf-8"))
    verb, job_id = args[1], args[2]
    now = time.time()
    stamp = datetime.fromtimestamp(now).astimezone().isoformat()
    mode = MODE
    for job in data.get("jobs", []):
        if job.get("id") != job_id:
            continue
        if verb == "pause":
            job["enabled"] = False
            job["state"] = "paused"
            job["paused_at"] = stamp
        elif verb == "resume":
            job["enabled"] = True
            job["state"] = "scheduled"
            job["paused_at"] = None
            job["next_run_at"] = datetime.fromtimestamp(now + 120).astimezone().isoformat()
        elif verb == "run":
            if mode in ("completed", "running", "failed", "delivery_failed",
                        "scheduled_only"):
                db = home / "cron" / "executions.db"
                ledger_status = {{"completed": "completed", "running": "running",
                                  "failed": "failed", "delivery_failed": "completed",
                                  "scheduled_only": "completed"}}[mode]
                delivery = "failed" if mode == "delivery_failed" else "delivered"
                error = "boom" if mode == "failed" else None
                scheduled = stamp if mode == "scheduled_only" else None
                if db.exists():
                    con = sqlite3.connect(db)
                    con.execute(
                        "INSERT INTO executions (id, job_id, source, process_id, pid, "
                        "process_started_at, status, claimed_at, started_at, finished_at, "
                        "error, delivery_outcome, scheduled_instant) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (f"exec-{{int(now * 1000)}}", job_id, "direct", "test", 1, None,
                         ledger_status, stamp, stamp, stamp, error, delivery, scheduled))
                    con.commit()
                    con.close()
                if mode != "running":
                    job["last_run_at"] = stamp
                    if mode == "failed":
                        job["last_status"] = "error"
                        job["last_error"] = "boom"
                    elif mode == "delivery_failed":
                        job["last_status"] = "delivery_failed"
                        job["last_delivery_error"] = "chat not found"
                    else:
                        job["last_status"] = "ok"
            else:
                job["enabled"] = True
                job["state"] = "scheduled"
                job["paused_at"] = None
                job["manual_run_at"] = stamp
                job["last_run_at"] = stamp
                job["last_status"] = "ok"
    jobs_file.write_text(json.dumps(data), encoding="utf-8")
if {mode!r} == "fail_after_change":
    raise SystemExit(1)
raise SystemExit(0)
"""
    script.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    script.chmod(0o755)
    return script


def default_job_records() -> list[dict]:
    now = time.time()
    return [
        {"id": "aaa111bbb222", "name": "Morning digest", "prompt": "SECRET PROMPT CONTENT",
         "origin": {"chat_id": "private-chat", "platform": "local"},
         "base_url": "https://private.example", "script": "/home/user/private.py",
         "workdir": "/home/user/private-work", "enabled": True, "state": "scheduled",
         "schedule": {"kind": "cron", "expr": "0 9 * * *"},
         "schedule_display": "0 9 * * *", "next_run_at": iso_at(now + 3600),
         "last_run_at": iso_at(now - 7200), "last_status": "ok", "last_error": None},
        {"id": "ccc333ddd444", "name": "Backup cleanup", "prompt": "SECRET PROMPT CONTENT",
         "enabled": False, "state": "paused", "paused_at": iso_at(now - 500),
         "paused_reason": "Private operator reason", "next_run_at": None,
         "schedule": {"kind": "interval", "minutes": 360}, "schedule_display": "every 6h",
         "last_run_at": iso_at(now - 86400), "last_status": "error",
         "last_error": "Timeout contacting provider api_key=sk-secret1234567890 "
                       "chat_id=local-deadbeef12345678"},
        {"id": "eee555fff666", "name": "One shot report", "prompt": "SECRET PROMPT CONTENT",
         "enabled": False, "state": "completed", "next_run_at": None,
         "schedule": {"kind": "once", "run_at": iso_at(now - 4000)},
         "schedule_display": "once 2026-12-20 10:00",
         "last_run_at": iso_at(now - 3000), "last_status": "ok", "last_error": None},
        {"id": "ggg777hhh888", "name": "No runs yet", "prompt": "SECRET PROMPT CONTENT",
         "enabled": False, "state": "paused", "paused_at": iso_at(now - 200),
         "next_run_at": None, "schedule": {"kind": "interval", "minutes": 60},
         "schedule_display": "every 60m", "last_run_at": None, "last_status": None},
    ]


class HermesJobsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"

    def test_jobs_overview_choices_history_and_privacy(self):
        now = time.time()
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid(), success_age=1.0)
        write_jobs_store(self.home, default_job_records())
        database = write_executions_store(self.home, [
            {"job_id": "ccc333ddd444", "status": "failed", "claimed_at": iso_at(now - 60),
             "started_at": iso_at(now - 59), "finished_at": iso_at(now - 30),
             "error": "Model timeout token=sk-secret1234567890"},
            {"job_id": "aaa111bbb222", "status": "completed", "claimed_at": iso_at(now - 120),
             "started_at": iso_at(now - 119), "finished_at": iso_at(now - 100),
             "delivery_outcome": "delivered"},
            {"job_id": "eee555fff666", "status": "completed", "claimed_at": iso_at(now - 3000),
             "started_at": iso_at(now - 2999), "finished_at": iso_at(now - 2900),
             "delivery_outcome": "suppressed"},
            {"job_id": "ggg777hhh888", "status": "missed", "claimed_at": iso_at(now - 4000),
             "error": "Not attempted"},
        ], incidents=[{"job_id": "ccc333ddd444", "state": "detected",
                       "error": "Repeated model timeout"}])
        before = database.read_bytes()
        binary = make_fake_job_cli(self.root)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertEqual(values["hermes_jobs_scheduler"], "Running")
            self.assertEqual(values["hermes_jobs_overview"],
                             "4 jobs · 1 enabled · 2 disabled · 1 completed")
            self.assertIn("Morning digest [Enabled]", values["hermes_jobs_list"])
            self.assertIn("0 9 * * *", values["hermes_jobs_list"])
            self.assertLessEqual(len(values["hermes_jobs_list"]), 120)
            self.assertTrue(values["hermes_jobs_next"].startswith("Morning digest · "))
            self.assertTrue(values["hermes_jobs_last"].startswith("One shot report · "))
            self.assertTrue(values["hermes_jobs_last"].endswith("ok"))
            self.assertIn("Backup cleanup", values["hermes_jobs_history"])
            self.assertIn("failed", values["hermes_jobs_history"])
            self.assertIn("[redacted]", values["hermes_jobs_history"])
            self.assertIn("Morning digest completed/delivered",
                          values["hermes_jobs_history"])
            self.assertIn("Backup cleanup:", values["hermes_jobs_errors"])
            self.assertIn("[redacted]", values["hermes_jobs_errors"])
            self.assertIn("open incident", values["hermes_jobs_errors"])
            self.assertLessEqual(len(values["hermes_jobs_errors"]), 120)
            snapshot = adapter.snapshot()
            self.assertIn(JOBS_ACTION, snapshot.enabled)
            self.assertTrue({ENABLE_JOB_ACTION, DISABLE_JOB_ACTION,
                             RUN_JOB_ACTION} <= snapshot.enabled)
            enable_choices = adapter.choices(ENABLE_JOB_ACTION)
            self.assertEqual({choice.id for choice in enable_choices},
                             {"ccc333ddd444", "ggg777hhh888"})
            disable_choices = adapter.choices(DISABLE_JOB_ACTION)
            self.assertEqual({choice.id for choice in disable_choices}, {"aaa111bbb222"})
            run_choices = adapter.choices(RUN_JOB_ACTION)
            self.assertEqual({choice.id for choice in run_choices}, {"aaa111bbb222"})
            self.assertTrue(all(choice.detail.startswith("Run now may start immediately")
                                for choice in run_choices))
            combined = (repr(values) + repr(enable_choices) + repr(disable_choices)
                        + repr(run_choices))
            for private in ("SECRET PROMPT", "private-chat", "private.example",
                            "private.py", "private-work", "paused_reason",
                            "Private operator reason", "sk-secret1234567890",
                            "local-deadbeef12345678"):
                self.assertNotIn(private, combined)
        self.assertEqual(database.read_bytes(), before)

    def test_no_jobs_and_missing_store_are_not_unavailable(self):
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, [])
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertEqual(values["hermes_jobs_scheduler"], "Running")
            self.assertEqual(values["hermes_jobs_overview"], "No scheduled jobs")
            self.assertEqual(values["hermes_jobs_list"], "No scheduled jobs")
            self.assertEqual(values["hermes_jobs_next"], "None scheduled")
            self.assertEqual(values["hermes_jobs_last"], "No executions recorded")
            self.assertEqual(values["hermes_jobs_errors"], "No errors")
            self.assertEqual(values["hermes_jobs_history"], "No executions recorded")
            snapshot = adapter.snapshot()
            self.assertIn(JOBS_ACTION, snapshot.enabled)
            self.assertNotIn(ENABLE_JOB_ACTION, snapshot.enabled)
            self.assertNotIn(DISABLE_JOB_ACTION, snapshot.enabled)
            self.assertNotIn(RUN_JOB_ACTION, snapshot.enabled)
            self.assertEqual(adapter.choices(ENABLE_JOB_ACTION), ())

    def test_missing_cron_dir_reports_empty_without_background_race(self):
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertIsNone(adapter._jobs_thread)
            for key in JOBS_STATE_IDS:
                self.assertEqual(snapshot.values[key], EMPTY_JOBS_VALUES[key], key)

    def test_untrusted_permissions_and_invalid_schema_are_unavailable(self):
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        (self.home / "cron").chmod(0o755)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            for key in JOBS_STATE_IDS:
                self.assertEqual(values[key], "Unavailable", key)
            self.assertNotIn(ENABLE_JOB_ACTION, adapter.snapshot().enabled)
        (self.home / "cron").chmod(0o700)
        jobs_path = self.home / "cron" / "jobs.json"
        jobs_path.chmod(0o666)
        write_executions_store(self.home, [])
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            for key in ("hermes_jobs_overview", "hermes_jobs_list", "hermes_jobs_next",
                        "hermes_jobs_last", "hermes_jobs_errors", "hermes_jobs_history"):
                self.assertEqual(values[key], "Unavailable", key)
        jobs_path.chmod(0o600)
        database = self.home / "cron" / "executions.db"
        con = sqlite3.connect(database)
        con.execute("DROP TABLE executions")
        con.commit()
        con.close()
        database.chmod(0o600)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertEqual(values["hermes_jobs_overview"],
                             "4 jobs · 1 enabled · 2 disabled · 1 completed")
            self.assertEqual(values["hermes_jobs_history"], "Unavailable")
            self.assertEqual(values["hermes_jobs_errors"], "Unavailable")

    def test_refresh_jobs_action_is_background_and_publishes_notice(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        original = adapter_module._read_jobs_store

        def slow_read(home, now):
            time.sleep(0.4)
            return original(home, now)

        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_jobs=False)
            snapshot = adapter.snapshot()
            self.assertIn(JOBS_ACTION, snapshot.enabled)
            self.assertEqual(snapshot.values["hermes_jobs_overview"], "Not loaded")
            with patch("menumenu_hermes.adapter._read_jobs_store", side_effect=slow_read):
                started = time.monotonic()
                result = adapter.invoke(JOBS_ACTION)
                self.assertLess(time.monotonic() - started, 0.25)
                self.assertTrue(result.ok)
                self.assertEqual(result.message, "Refreshing scheduled jobs...")
                self.assertEqual(adapter.snapshot().values["hermes_jobs_overview"],
                                 "Loading...")
                wait_for_jobs(adapter)
                if adapter._jobs_thread is not None:
                    adapter._jobs_thread.join(2)
            self.assertEqual(adapter.snapshot().notice, "Scheduled jobs refreshed.")
            self.assertEqual(adapter.snapshot().values["hermes_jobs_overview"],
                             "4 jobs · 1 enabled · 2 disabled · 1 completed")

    def test_enable_disable_and_run_now_actions_verify_results(self):
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        binary = make_fake_job_cli(self.root)
        log = self.root / "job-cli.log"
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            result = adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222")
            self.assertTrue(result.ok)
            self.assertIn("Disabling scheduled job Morning digest", result.message)
            wait_for_job_action(adapter)
            snapshot = adapter.snapshot()
            self.assertEqual(snapshot.notice,
                             "Scheduled job disabled and verified: Morning digest.")
            self.assertIn("0 enabled", snapshot.values["hermes_jobs_overview"])
            self.assertIn("cron pause aaa111bbb222", log.read_text(encoding="utf-8"))

            result = adapter.invoke_choice(ENABLE_JOB_ACTION, "aaa111bbb222")
            self.assertTrue(result.ok)
            wait_for_job_action(adapter)
            snapshot = adapter.snapshot()
            self.assertEqual(snapshot.notice,
                             "Scheduled job enabled and verified: Morning digest.")
            self.assertIn("1 enabled", snapshot.values["hermes_jobs_overview"])
            self.assertIn("cron resume aaa111bbb222", log.read_text(encoding="utf-8"))

            result = adapter.invoke_choice(RUN_JOB_ACTION, "aaa111bbb222")
            self.assertTrue(result.ok)
            self.assertIn("Triggering run for scheduled job Morning digest", result.message)
            wait_for_job_action(adapter)
            snapshot = adapter.snapshot()
            self.assertEqual(snapshot.notice,
                             "Scheduled job run accepted for the next scheduler tick: "
                             "Morning digest.")
            self.assertIn("cron run aaa111bbb222", log.read_text(encoding="utf-8"))

    def test_job_actions_fail_closed_on_invalid_targets_and_verification_failures(self):
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        binary = make_fake_job_cli(self.root, mode="noop")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            self.assertFalse(adapter.invoke_choice(ENABLE_JOB_ACTION, "bad id!").ok)
            self.assertFalse(adapter.invoke_choice(ENABLE_JOB_ACTION, "missing00000").ok)
            self.assertFalse(adapter.invoke_choice(ENABLE_JOB_ACTION, "aaa111bbb222").ok)
            self.assertEqual(adapter.invoke_choice(ENABLE_JOB_ACTION, "aaa111bbb222").message,
                             "Only disabled jobs can be enabled.")
            self.assertEqual(adapter.invoke_choice(RUN_JOB_ACTION, "ccc333ddd444").message,
                             "Only enabled jobs can be run now; enable the job first.")
            result = adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222")
            self.assertTrue(result.ok)
            wait_for_job_action(adapter)
            snapshot = adapter.snapshot()
            self.assertIn("could not be verified", snapshot.notice)
            self.assertIn("check Hermes scheduled jobs manually", snapshot.notice)
            self.assertIn("1 enabled", snapshot.values["hermes_jobs_overview"])
        # CLI nonzero
        write_jobs_store(self.home, default_job_records())
        fail_binary = make_fake_job_cli(self.root, mode="fail")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=fail_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            self.assertTrue(adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222").ok)
            wait_for_job_action(adapter)
            self.assertEqual(adapter.snapshot().notice,
                             "Scheduled job action failed: Hermes CLI returned an error.")
        # Non-zero CLI exit after the store was actually updated -> verified with warning
        write_jobs_store(self.home, default_job_records())
        warn_binary = make_fake_job_cli(self.root, mode="fail_after_change")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=warn_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            self.assertTrue(adapter.invoke_choice(ENABLE_JOB_ACTION, "ccc333ddd444").ok)
            wait_for_job_action(adapter)
            notice = adapter.snapshot().notice
            self.assertIn("Scheduled job enabled and verified", notice)
            self.assertIn("Hermes CLI reported an error", notice)
            self.assertIn("2 enabled", adapter.snapshot().values["hermes_jobs_overview"])
        # Timeout
        write_jobs_store(self.home, default_job_records())
        sleep_binary = make_fake_job_cli(self.root, mode="sleep")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=sleep_binary, snapshot_ttl=0,
                                    auto_refresh_models=False, job_command_timeout=0.1)
            wait_for_jobs(adapter)
            self.assertTrue(adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222").ok)
            wait_for_job_action(adapter, timeout=3.0)
            self.assertIn("timed out", adapter.snapshot().notice)
            self.assertIn("could not be verified", adapter.snapshot().notice)

    def test_job_action_concurrency_and_missing_binary(self):
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        binary = make_fake_job_cli(self.root, mode="sleep")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            self.assertTrue(adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222").ok)
            second = adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222")
            self.assertFalse(second.ok)
            self.assertIn("already in progress", second.message)
            wait_for_job_action(adapter, timeout=3.0)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            result = adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222")
            self.assertFalse(result.ok)
            self.assertEqual(result.message, "Hermes CLI is unavailable.")

    def test_job_result_variants_and_scheduler_states(self):
        now = time.time()
        write_scheduler_heartbeat(self.home, age=500.0, pid=os.getpid())
        write_jobs_store(self.home, [{
            "id": "jjj111kkk222", "name": "Delivery test", "enabled": True,
            "state": "scheduled", "schedule_display": "every 5m",
            "next_run_at": iso_at(now + 300), "last_run_at": iso_at(now - 50),
            "last_status": "delivery_failed",
            "last_delivery_error": "chat not found password=hunter2",
        }])
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertEqual(values["hermes_jobs_scheduler"], "Stopped")
            self.assertIn("delivery failed: chat not found", values["hermes_jobs_last"])
            self.assertIn("[redacted]", values["hermes_jobs_last"])
            self.assertNotIn("hunter2", values["hermes_jobs_last"])
        write_scheduler_heartbeat(self.home, age=1.0, pid=999999999)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertEqual(values["hermes_jobs_scheduler"], "Stopped")
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid(), success_age=500.0)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertEqual(values["hermes_jobs_scheduler"], "Stale")


    def test_job_action_explicitly_targets_owning_profile_when_sticky_differs(self):
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        work_home = self.home / "profiles" / "work"
        work_home.mkdir(mode=0o700, parents=True)
        (work_home / "config.yaml").write_text("model:\n  default: work/model\n", encoding="utf-8")
        (work_home / "config.yaml").chmod(0o600)
        active = self.home / "active_profile"
        active.write_text("work\n", encoding="utf-8")
        active.chmod(0o600)
        binary = make_fake_job_cli(self.root)
        log = self.root / "job-cli.log"
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            result = adapter.invoke_choice(DISABLE_JOB_ACTION, "aaa111bbb222")
            self.assertTrue(result.ok)
            wait_for_job_action(adapter)
            self.assertIn("Scheduled job disabled and verified", adapter.snapshot().notice)
        self.assertIn("-p default cron pause aaa111bbb222", log.read_text(encoding="utf-8"))
        self.assertNotIn("-p work", log.read_text(encoding="utf-8"))



class HermesJobReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def new_home(self):
        self.counter += 1
        home = self.root / f"home-{self.counter}"
        home.mkdir(mode=0o700)
        return home

    def single_job(self, **overrides):
        now = time.time()
        job = {
            "id": "aaa111bbb222", "name": "Manual job", "prompt": "private prompt text",
            "enabled": True, "state": "scheduled", "schedule_display": "0 9 * * *",
            "next_run_at": iso_at(now + 3600), "last_run_at": None, "last_status": None,
        }
        job.update(overrides)
        return job

    def test_run_now_never_accepts_unchanged_next_run_or_prior_manual_stamp(self):
        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        now = time.time()
        write_jobs_store(home, [self.single_job(next_run_at=iso_at(now + 30),
                                                manual_run_at=iso_at(now - 1))])
        write_executions_store(home, [])
        binary = make_fake_job_cli(self.root, mode="noop")
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            self.assertTrue(adapter.invoke_choice(RUN_JOB_ACTION, "aaa111bbb222").ok)
            wait_for_job_action(adapter)
            notice = adapter.snapshot().notice
            self.assertIn("could not be confirmed", notice)
            self.assertNotIn("accepted", notice)
            self.assertNotIn("completed successfully", notice)

    def test_run_now_distinguishes_completion_observation_failure_and_delivery(self):
        cases = {
            "completed": "Scheduled job ran and completed successfully: Manual job.",
            "running": "Scheduled job run observed in progress: Manual job.",
            "failed": ("Scheduled job run observed but failed; see last execution/errors: "
                       "Manual job."),
            "delivery_failed": ("Scheduled job ran and completed, but delivery failed; see "
                                "last execution/errors: Manual job."),
        }
        for mode, expected in cases.items():
            with self.subTest(mode=mode):
                home = self.new_home()
                write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
                write_jobs_store(home, [self.single_job()])
                write_executions_store(home, [])
                mode_root = home / "fake"
                mode_root.mkdir(mode=0o700)
                binary = make_fake_job_cli(mode_root, mode=mode)
                with FakeGateway(home):
                    adapter = HermesAdapter(home, binary=binary, snapshot_ttl=0,
                                            auto_refresh_models=False)
                    wait_for_jobs(adapter)
                    self.assertTrue(adapter.invoke_choice(RUN_JOB_ACTION,
                                                          "aaa111bbb222").ok)
                    wait_for_job_action(adapter)
                    self.assertEqual(adapter.snapshot().notice, expected)

    def test_unrelated_scheduled_execution_is_not_attributed_to_manual_request(self):
        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        now = time.time()
        write_jobs_store(home, [self.single_job(next_run_at=iso_at(now + 30))])
        write_executions_store(home, [])
        binary = make_fake_job_cli(self.root, mode="scheduled_only")
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            self.assertTrue(adapter.invoke_choice(RUN_JOB_ACTION, "aaa111bbb222").ok)
            wait_for_job_action(adapter)
            notice = adapter.snapshot().notice
            self.assertIn("not attributed", notice)
            self.assertNotIn("completed successfully", notice)
            self.assertNotIn("accepted for the next scheduler tick", notice)

    def test_stale_removed_and_ineligible_job_selections_are_rejected_before_cli(self):
        for mutation in ("disabled", "removed"):
            with self.subTest(mutation=mutation):
                home = self.new_home()
                write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
                write_jobs_store(home, [self.single_job()])
                mode_root = home / "fake"
                mode_root.mkdir(mode=0o700)
                binary = make_fake_job_cli(mode_root, mode="success")
                log = mode_root / "job-cli.log"
                with FakeGateway(home):
                    adapter = HermesAdapter(home, binary=binary, snapshot_ttl=0,
                                            auto_refresh_models=False)
                    wait_for_jobs(adapter)
                    if mutation == "disabled":
                        write_jobs_store(home, [self.single_job(
                            enabled=False, state="paused", paused_at=iso_at(time.time()))])
                    else:
                        write_jobs_store(home, [])
                    self.assertTrue(adapter.invoke_choice(DISABLE_JOB_ACTION,
                                                          "aaa111bbb222").ok)
                    wait_for_job_action(adapter)
                    notice = adapter.snapshot().notice
                    self.assertIn("selection is no longer valid", notice)
                    self.assertIn("no action was taken", notice)
                    self.assertFalse(log.exists() and log.read_text(encoding="utf-8").strip())
                    self.assertFalse(adapter._job_action_running)

    def test_unexpected_job_worker_exception_cleans_up_and_reports(self):
        from unittest.mock import patch
        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        write_jobs_store(home, [self.single_job()])
        mode_root = home / "fake"
        mode_root.mkdir(mode=0o700)
        binary = make_fake_job_cli(mode_root, mode="success")
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            with patch("menumenu_hermes.adapter._read_jobs_raw",
                       side_effect=RuntimeError("unexpected")):
                self.assertTrue(adapter.invoke_choice(DISABLE_JOB_ACTION,
                                                      "aaa111bbb222").ok)
                wait_for_job_action(adapter)
            notice = adapter.snapshot().notice
            self.assertIn("unexpectedly", notice)
            self.assertFalse(adapter._job_action_running)
            self.assertFalse(adapter._job_action_thread.is_alive())

    def test_large_job_inventory_truncation_is_explicit(self):
        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        jobs = [{
            "id": f"j{index:05d}", "name": f"Job {index}", "enabled": False,
            "state": "paused", "paused_at": iso_at(time.time()),
            "schedule_display": "every 1h", "next_run_at": None,
        } for index in range(1001)]
        write_jobs_store(home, jobs)
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "missing",
                                    snapshot_ttl=0, auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            self.assertIn("1001 jobs (1000 inspected, 1 beyond limit 1000",
                          values["hermes_jobs_overview"])
            choices = adapter.choices(ENABLE_JOB_ACTION)
            self.assertEqual(len(choices), 201)
            self.assertEqual(choices[-1].id, "__truncated__")
            self.assertIn("800 more eligible jobs not shown", choices[-1].label)
            self.assertIn("1 stored records beyond limit 1000", choices[-1].detail)

    def test_prompt_derived_names_and_url_credentials_are_hidden(self):
        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        now = time.time()
        prompt = "Top secret launch plan alpha"
        write_jobs_store(home, [
            {"id": "priv0000001", "name": prompt, "prompt": prompt,
             "enabled": False, "state": "paused", "paused_at": iso_at(now),
             "schedule_display": "every 1h", "next_run_at": None},
            {"id": "priv0000002", "name": "Sync https://svc:secretpass@example.com/hook",
             "prompt": "different prompt", "enabled": False, "state": "paused",
             "paused_at": iso_at(now), "schedule_display": "every 1h",
             "next_run_at": None, "last_run_at": iso_at(now - 10),
             "last_status": "delivery_failed",
             "last_delivery_error": "posting https://hookuser:hookpass@example.com/x failed"},
        ])
        write_executions_store(home, [{
            "job_id": "priv0000002", "status": "failed", "claimed_at": iso_at(now - 5),
            "finished_at": iso_at(now - 5),
            "error": "connect https://dbuser:dbpass@example.com/db failed",
        }])
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "missing",
                                    snapshot_ttl=0, auto_refresh_models=False)
            values = wait_for_jobs(adapter)
            combined = repr(values) + repr(adapter.choices(ENABLE_JOB_ACTION))
            self.assertIn("(prompt-derived name hidden)", values["hermes_jobs_list"])
            self.assertNotIn("Top secret", combined)
            self.assertNotIn("launch plan alpha", combined)
            for secret in ("secretpass", "hookpass", "hookuser", "svc:",
                           "dbpass", "dbuser"):
                self.assertNotIn(secret, combined)
            self.assertIn("[redacted]", values["hermes_jobs_errors"])

    def test_fast_job_and_usage_workers_do_not_get_overwritten_by_pending_notice(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module

        class ImmediateThread:
            def __init__(self, target=None, args=(), kwargs=None, **ignored):
                self._target, self._args, self._kwargs = target, args, kwargs or {}

            def start(self):
                if self._target is not None:
                    self._target(*self._args, **self._kwargs)

            def join(self, timeout=None):
                return None

            def is_alive(self):
                return False

        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        write_jobs_store(home, [self.single_job()])
        write_usage_database(home, [{
            "id": "session-fast", "model": "m/one", "started_at": time.time() - 5,
            "last_activity_at": time.time(), "input_tokens": 10, "output_tokens": 2,
            "cache_read_tokens": 0, "cache_write_tokens": 0,
            "estimated_cost_usd": 0.01, "actual_cost_usd": None,
            "cost_status": "estimated", "model_config": "{}",
        }], [])
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "missing", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_jobs=False,
                                    auto_refresh_usage=False, auto_refresh_activity=False)
            with patch.object(adapter_module.threading, "Thread", ImmediateThread):
                result = adapter.invoke(JOBS_ACTION)
                self.assertEqual(result.message, "Refreshing scheduled jobs...")
                self.assertEqual(adapter.snapshot().notice, "Scheduled jobs refreshed.")
                result = adapter.invoke(USAGE_ACTION)
                self.assertEqual(result.message, "Refreshing usage and context...")
                self.assertEqual(adapter.snapshot().notice,
                                 "Usage and context refreshed.")

    def test_overlapping_operations_keep_newest_notice_and_ignore_stale_completion(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module

        home = self.new_home()
        write_scheduler_heartbeat(home, age=1.0, pid=os.getpid())
        write_jobs_store(home, [self.single_job()])
        write_usage_database(home, [{
            "id": "session-overlap", "model": "m/one", "started_at": time.time() - 5,
            "last_activity_at": time.time(), "input_tokens": 10, "output_tokens": 2,
            "cache_read_tokens": 0, "cache_write_tokens": 0,
            "estimated_cost_usd": 0.01, "actual_cost_usd": None,
            "cost_status": "estimated", "model_config": "{}",
        }], [])
        usage_started, usage_release = threading.Event(), threading.Event()
        jobs_started, jobs_release = threading.Event(), threading.Event()
        original_usage = adapter_module._read_usage_database
        original_jobs = adapter_module._read_jobs_store

        def slow_usage(path, *args, **kwargs):
            usage_started.set()
            usage_release.wait(2)
            return original_usage(path, *args, **kwargs)

        def slow_jobs(current_home, now):
            jobs_started.set()
            jobs_release.wait(2)
            return original_jobs(current_home, now)

        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "missing", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_jobs=False,
                                    auto_refresh_usage=False)
            with patch.object(adapter_module, "_read_usage_database", side_effect=slow_usage), \
                    patch.object(adapter_module, "_read_jobs_store", side_effect=slow_jobs):
                self.assertTrue(adapter.invoke(USAGE_ACTION).ok)
                self.assertTrue(usage_started.wait(2))
                self.assertTrue(adapter.invoke(JOBS_ACTION).ok)
                self.assertTrue(jobs_started.wait(2))
                self.assertEqual(adapter.snapshot().notice,
                                 "Refreshing scheduled jobs...")
                usage_release.set()
                adapter._usage_thread.join(2)
                self.assertEqual(adapter.snapshot().notice,
                                 "Refreshing scheduled jobs...")
                jobs_release.set()
                adapter._jobs_thread.join(2)
                self.assertEqual(adapter.snapshot().notice, "Scheduled jobs refreshed.")


class HermesUsageDstTests(unittest.TestCase):
    def test_local_day_bounds_across_dst_transitions(self):
        from datetime import date, datetime
        from zoneinfo import ZoneInfo
        from menumenu_hermes.adapter import _local_day_bounds

        tz = ZoneInfo("Europe/Budapest")
        for day, hours in ((date(2026, 3, 29), 23), (date(2026, 10, 25), 25),
                           (date(2026, 6, 15), 24)):
            midpoint = datetime(day.year, day.month, day.day, 12, 0, tzinfo=tz)
            start, end = _local_day_bounds(midpoint.timestamp(), tz)
            self.assertEqual(end - start, hours * 3600, day)
            self.assertEqual(datetime.fromtimestamp(start, tz).replace(tzinfo=None),
                             datetime(day.year, day.month, day.day, 0, 0), day)
            next_day = date.fromordinal(day.toordinal() + 1)
            self.assertEqual(datetime.fromtimestamp(end, tz).replace(tzinfo=None),
                             datetime(next_day.year, next_day.month, next_day.day, 0, 0), day)
            self.assertLess(start, midpoint.timestamp())
            self.assertLess(midpoint.timestamp(), end)

    def test_usage_day_queries_use_both_bounds_and_dst_midnights(self):
        from datetime import date, datetime, timedelta
        from zoneinfo import ZoneInfo
        from menumenu_hermes.adapter import _read_usage_database

        tz = ZoneInfo("Europe/Budapest")
        for day, hours in ((date(2026, 3, 29), 23), (date(2026, 10, 25), 25)):
            with self.subTest(day=day):
                temp = tempfile.TemporaryDirectory()
                self.addCleanup(temp.cleanup)
                home = Path(temp.name) / "home"
                home.mkdir(mode=0o700)
                start_dt = datetime(day.year, day.month, day.day, tzinfo=tz)
                next_day = date.fromordinal(day.toordinal() + 1)
                end_dt = datetime(next_day.year, next_day.month, next_day.day, tzinfo=tz)
                start, end = start_dt.timestamp(), end_dt.timestamp()
                self.assertEqual(end - start, hours * 3600)
                sessions = [
                    {"id": "before", "model": "m_before", "started_at": start - 1,
                     "input_tokens": 1, "output_tokens": 1, "cache_read_tokens": 0,
                     "cache_write_tokens": 0, "estimated_cost_usd": 1.0,
                     "cost_status": "estimated", "model_config": "{}"},
                    {"id": "inside-start", "model": "m_in", "started_at": start + 1,
                     "input_tokens": 10, "output_tokens": 2, "cache_read_tokens": 3,
                     "cache_write_tokens": 4, "estimated_cost_usd": 0.1,
                     "cost_status": "estimated", "model_config": "{}"},
                    {"id": "inside-end", "model": "m_in", "started_at": end - 1,
                     "input_tokens": 20, "output_tokens": 4, "cache_read_tokens": 5,
                     "cache_write_tokens": 6, "estimated_cost_usd": 0.2,
                     "actual_cost_usd": 0.2, "cost_status": "actual",
                     "model_config": "{}"},
                    {"id": "after", "model": "m_after", "started_at": end + 1,
                     "input_tokens": 40, "output_tokens": 8, "cache_read_tokens": 0,
                     "cache_write_tokens": 0, "estimated_cost_usd": 4.0,
                     "cost_status": "estimated", "model_config": "{}"},
                ]
                usage_rows = [
                    {"session_id": "before", "model": "m_before", "billing_provider": "p_b",
                     "input_tokens": 1, "output_tokens": 1, "cache_read_tokens": 0,
                     "cache_write_tokens": 0},
                    {"session_id": "inside-start", "model": "m_in", "billing_provider": "p_in",
                     "input_tokens": 10, "output_tokens": 2, "cache_read_tokens": 3,
                     "cache_write_tokens": 4},
                    {"session_id": "inside-end", "model": "m_in", "billing_provider": "p_in",
                     "input_tokens": 20, "output_tokens": 4, "cache_read_tokens": 5,
                     "cache_write_tokens": 6},
                    {"session_id": "after", "model": "m_after", "billing_provider": "p_a",
                     "input_tokens": 40, "output_tokens": 8, "cache_read_tokens": 0,
                     "cache_write_tokens": 0},
                ]
                database = write_usage_database(home, sessions, usage_rows)
                midpoint = start + (hours / 2) * 3600
                values = _read_usage_database(database, now_epoch=midpoint, tz=tz)
                self.assertEqual(values["hermes_daily_input_tokens"], "30")
                self.assertEqual(values["hermes_daily_output_tokens"], "6")
                self.assertEqual(values["hermes_daily_cached_tokens"], "18")
                self.assertEqual(values["hermes_daily_cost_estimated"], "~$0.30")
                self.assertEqual(values["hermes_daily_cost_actual"], "$0.20 (partial)")
                self.assertEqual(values["hermes_usage_by_model"], "m_in 54")
                self.assertEqual(values["hermes_usage_by_provider"], "p_in 54")
                self.assertNotIn("m_before", values["hermes_usage_by_model"])
                self.assertNotIn("m_after", values["hermes_usage_by_model"])


class HermesModelRollbackReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.log = self.root / "selection-argv.log"
        self.state_file = self.root / "config-state.json"
        self.behavior_file = self.root / "behavior.json"
        self.binary = make_fake_hermes(self.root, (
            SELECTION_SCRIPT
            .replace("LOG", repr(str(self.log)))
            .replace("STATE", repr(str(self.state_file)))
            .replace("BEHAVIOR", repr(str(self.behavior_file)))
        ))

    def write_state(self, state):
        self.state_file.write_text(json.dumps(state), encoding="utf-8")

    def read_state(self):
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def write_behavior(self, behavior):
        self.behavior_file.write_text(json.dumps(behavior), encoding="utf-8")

    def raw_log_args(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def log_args(self):
        calls = []
        for args in self.raw_log_args():
            calls.append(args[2:] if len(args) >= 2 and args[0] == "-p" else args)
        return calls

    @staticmethod
    def choice_id(provider, model):
        return json.dumps([provider, model], separators=(",", ":"))

    def test_missing_provider_and_route_are_restored_with_unset(self):
        initial = {"default": "old/model"}
        self.write_state(initial)
        self.write_behavior({"fail_key": "model.default"})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), initial)
        notice = adapter.snapshot().notice
        self.assertIn("previous configuration restored and verified.", notice)
        calls = self.log_args()
        self.assertIn(["config", "unset", "model.provider"], calls)

    def test_explicit_null_route_fields_are_restored_exactly(self):
        initial = {"default": "old/model", "provider": "openrouter",
                   "base_url": None, "api_mode": None}
        self.write_state(initial)
        self.write_behavior({"fail_key": "model.default", "clear_route_keys": True})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), initial)
        self.assertIn("previous configuration restored and verified.",
                      adapter.snapshot().notice)
        calls = self.log_args()
        self.assertIn(["config", "set", "model.base_url", "null"], calls)
        self.assertIn(["config", "set", "model.api_mode", "null"], calls)

    def test_unrestorable_base_url_credentials_are_rejected_before_writing(self):
        initial = {"default": "old/model", "provider": "openrouter",
                   "base_url": "https://user:***@example.com/v1",
                   "api_mode": "chat_completions"}
        self.write_state(initial)
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), initial)
        notice = adapter.snapshot().notice
        self.assertIn("cannot be restored safely", notice)
        self.assertIn("credentials", notice)
        self.assertFalse(any(args[:2] == ["config", "set"] for args in self.log_args()))
        self.assertFalse(any(args[:2] == ["config", "unset"] for args in self.log_args()))

    def test_unsupported_model_shape_is_rejected_before_writing(self):
        self.write_state("legacy/model")
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        self.assertEqual(self.read_state(), "legacy/model")
        notice = adapter.snapshot().notice
        self.assertIn("cannot be restored safely", notice)
        self.assertFalse(any(args[:2] in (["config", "set"], ["config", "unset"])
                             for args in self.log_args()))

    def test_concurrent_external_change_before_rollback_is_detected_not_overwritten(self):
        initial = {"default": "old/model", "provider": "openrouter",
                   "base_url": "https://openrouter.ai/api/v1", "api_mode": "chat_completions"}
        self.write_state(initial)
        self.write_behavior({"fail_key": "model.default",
                             "external_change_on_failure": True})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        state = self.read_state()
        self.assertEqual(state["provider"], "external/prov")
        notice = adapter.snapshot().notice
        self.assertIn("concurrent external configuration change detected", notice)
        self.assertIn("recovery was not attempted", notice)
        self.assertNotIn("restored and verified", notice)
        self.assertFalse(any(args == ["config", "set", "model.provider", "openrouter"]
                             for args in self.log_args()))

    def test_concurrent_external_change_during_rollback_is_detected(self):
        initial = {"default": "old/model", "provider": "openrouter",
                   "base_url": "https://openrouter.ai/api/v1", "api_mode": "chat_completions"}
        self.write_state(initial)
        self.write_behavior({"fail_key": "model.default",
                             "external_change_on_provider_restore": True,
                             "restore_provider_value": "openrouter"})
        adapter = HermesAdapter(self.home, binary=self.binary, snapshot_ttl=0,
                                auto_refresh_models=False)
        adapter.invoke_choice(CHOOSE_ACTION, self.choice_id("nous", "n/model"))
        wait_for_apply(adapter)
        notice = adapter.snapshot().notice
        self.assertIn("concurrent external configuration change detected during rollback",
                      notice)
        self.assertNotIn("restored and verified", notice)
        self.assertEqual(self.read_state().get("api_mode"), "external-mode")


class HermesSessionsProfilesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def new_home(self):
        self.counter += 1
        home = self.root / f"home-{self.counter}"
        home.mkdir(mode=0o700)
        return home

    def session_fixture(self):
        home = self.new_home()
        now = time.time()
        raw_active = "raw-session-id-private-active-0001"
        raw_inactive = "raw-session-id-private-open-0002"
        raw_completed = "raw-session-id-private-done-0003"
        raw_hidden = "raw-session-id-private-hidden-0004"
        raw_archived = "raw-session-id-private-archive-0005"
        config = json.dumps({
            "_usage_anchor": {"prompt_tokens": 500, "completion_tokens": 100},
            "_context_route": {"context_length": 1000},
            "api_key": "sk-secret-model-config-key",
            "base_url": "https://user:pass@example.invalid/v1",
        })
        sessions = [
            {"id": raw_active, "source": "cli", "model": "model-alpha",
             "billing_provider": "prov-a", "started_at": now - 100,
             "last_activity_at": now - 10, "input_tokens": 1000, "output_tokens": 200,
             "cache_read_tokens": 30, "cache_write_tokens": 40,
             "estimated_cost_usd": 0.12, "cost_status": "estimated",
             "model_config": config, "title": "Private title active",
             "session_key": "private-session-key-alpha", "chat_id": "private-chat-id",
             "cwd": "/home/private/project-alpha"},
            {"id": raw_inactive, "source": "desktop", "model": "model-beta",
             "billing_provider": "prov-b", "started_at": now - 300,
             "last_activity_at": now - 200, "input_tokens": 50, "output_tokens": 5,
             "cache_read_tokens": 0, "cache_write_tokens": 0,
             "estimated_cost_usd": 0.0, "cost_status": "estimated",
             "model_config": "{}", "title": "Private title open"},
            {"id": raw_completed, "source": "telegram", "model": "model-gamma",
             "billing_provider": "prov-c", "started_at": now - 1000,
             "last_activity_at": now - 900, "ended_at": now - 800,
             "end_reason": "tui_close", "input_tokens": 5, "output_tokens": 1,
             "cache_read_tokens": 1, "cache_write_tokens": 1,
             "estimated_cost_usd": 0.05, "actual_cost_usd": 0.03,
             "cost_status": "actual", "model_config": "{}",
             "title": "Private title completed"},
            {"id": raw_hidden, "source": "cli", "model": "hidden-model",
             "started_at": now - 50, "last_activity_at": now - 5,
             "input_tokens": 999, "output_tokens": 999, "hidden": 1,
             "title": "Hidden private title"},
            {"id": raw_archived, "source": "cli", "model": "archived-model",
             "started_at": now - 60, "last_activity_at": now - 6,
             "input_tokens": 888, "output_tokens": 888, "archived": 1,
             "title": "Archived private title"},
        ]
        usage = [
            {"session_id": raw_active, "model": "model-alpha", "billing_provider": "prov-a",
             "task": "compression", "api_call_count": 2, "input_tokens": 10,
             "output_tokens": 2, "cache_read_tokens": 1, "cache_write_tokens": 1},
            {"session_id": raw_active, "model": "model-alpha", "billing_provider": "prov-a",
             "task": "", "api_call_count": 3, "input_tokens": 30,
             "output_tokens": 5, "cache_read_tokens": 2, "cache_write_tokens": 2},
            {"session_id": raw_completed, "model": "model-gamma",
             "billing_provider": "prov-c", "task": "", "api_call_count": 1,
             "input_tokens": 5, "output_tokens": 1, "cache_read_tokens": 1,
             "cache_write_tokens": 1},
        ]
        database = write_usage_database(home, sessions, usage)
        registry = write_active_sessions(home, [
            {"lease_id": "lease-active", "session_id": raw_active, "pid": os.getpid(),
             "surface": "cli", "started_at": now - 50},
            {"lease_id": "lease-dead", "session_id": raw_inactive, "pid": 999999,
             "surface": "desktop", "started_at": now - 40},
        ])
        refs = {name: hashlib_sha(raw)[:12] for name, raw in (
            ("active", raw_active), ("inactive", raw_inactive),
            ("completed", raw_completed), ("hidden", raw_hidden),
            ("archived", raw_archived))}
        return home, database, registry, refs, {
            "active": raw_active, "inactive": raw_inactive, "completed": raw_completed,
            "hidden": raw_hidden, "archived": raw_archived, "now": now,
        }

    def test_sessions_list_order_active_state_choices_and_selected_metrics(self):
        home, database, registry, refs, raw = self.session_fixture()
        db_before = database.read_bytes()
        registry_before = registry.read_bytes()
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_profiles=False)
            values = wait_for_sessions(adapter)
            self.assertEqual(values["hermes_sessions_overview"],
                             "3 sessions · 1 active · 1 inactive · 1 completed")
            self.assertIn(f"ref {refs['active']}", values["hermes_sessions_active"])
            self.assertNotIn(f"ref {refs['inactive']}", values["hermes_sessions_active"])
            listing = values["hermes_sessions_list"]
            self.assertIn(f"ref {refs['active']}", listing)
            self.assertIn(f"ref {refs['inactive']}", listing)
            self.assertLess(listing.index(f"ref {refs['active']}"),
                            listing.index(f"ref {refs['inactive']}"))
            self.assertIn("+1 more older", listing)
            self.assertEqual(values["hermes_sessions_selected"], "None selected")
            self.assertNotIn("hidden-model", listing)
            self.assertNotIn("archived-model", listing)
            choices = adapter.choices(SELECT_SESSION_ACTION)
            self.assertEqual([choice.id for choice in choices],
                             [refs["active"], refs["inactive"], refs["completed"]])
            self.assertIn("Active", choices[0].group)
            self.assertIn("Inactive", choices[1].group)
            self.assertIn("Completed", choices[2].group)
            self.assertIn("model-alpha", choices[0].label)
            self.assertIn("prov-a", choices[0].detail)
            combined = repr(values) + repr(choices)
            for secret in (raw["active"], raw["inactive"], raw["completed"],
                           raw["hidden"], raw["archived"], "Private title",
                           "private-session-key", "private-chat-id",
                           "/home/private/", "sk-secret-model-config-key",
                           "user:pass@"):
                self.assertNotIn(secret, combined)
            result = adapter.invoke_choice(SELECT_SESSION_ACTION, refs["active"])
            self.assertTrue(result.ok)
            self.assertIn(refs["active"], result.message)
            self.assertNotIn(raw["active"], result.message)
            values = adapter.snapshot().values
            self.assertIn(f"ref {refs['active']} · cli · started", values["hermes_sessions_selected"])
            self.assertEqual(values["hermes_sessions_selected_state"],
                             "Active — currently active")
            self.assertIn("Last activity", values["hermes_sessions_selected_activity"])
            self.assertEqual(values["hermes_sessions_selected_model"], "model-alpha · prov-a")
            self.assertEqual(values["hermes_sessions_selected_input_tokens"], "1,000")
            self.assertEqual(values["hermes_sessions_selected_output_tokens"], "200")
            self.assertEqual(values["hermes_sessions_selected_cached_tokens"], "70")
            self.assertEqual(values["hermes_sessions_selected_cost_estimated"], "~$0.12")
            self.assertEqual(values["hermes_sessions_selected_cost_actual"], "Unavailable")
            self.assertEqual(values["hermes_sessions_selected_context_used"], "600 tokens")
            self.assertEqual(values["hermes_sessions_selected_context_limit"], "1,000 tokens")
            self.assertEqual(values["hermes_sessions_selected_context_percent"], "60%")
            self.assertEqual(values["hermes_sessions_selected_compressions"], "2")
            # Selecting another session updates both selected state and metric scope,
            # while the active session fields remain distinct and unchanged.
            result = adapter.invoke_choice(SELECT_SESSION_ACTION, refs["inactive"])
            self.assertTrue(result.ok)
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_sessions_selected_state"],
                             "Inactive — not currently active")
            self.assertIn(f"ref {refs['inactive']}", values["hermes_sessions_selected"])
            self.assertIn(f"ref {refs['active']}", values["hermes_sessions_active"])
            self.assertEqual(values["hermes_sessions_selected_input_tokens"], "50")
            self.assertEqual(values["hermes_sessions_selected_compressions"], "Unavailable")
            result = adapter.invoke_choice(SELECT_SESSION_ACTION, refs["completed"])
            self.assertTrue(result.ok)
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_sessions_selected_state"], "Completed — ended")
            self.assertEqual(values["hermes_sessions_selected_cost_actual"], "$0.03")
            self.assertEqual(values["hermes_sessions_selected_cost_estimated"], "~$0.05")
            self.assertEqual(values["hermes_sessions_selected_compressions"], "0")
            self.assertEqual(database.read_bytes(), db_before)
            self.assertEqual(registry.read_bytes(), registry_before)

    def test_active_registry_dead_entries_and_unavailable_state(self):
        home, database, registry, refs, raw = self.session_fixture()
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_profiles=False)
            wait_for_sessions(adapter)
            self.assertTrue(adapter.invoke_choice(SELECT_SESSION_ACTION, refs["inactive"]).ok)
            self.assertEqual(adapter.snapshot().values["hermes_sessions_selected_state"],
                             "Inactive — not currently active")
            registry.chmod(0o666)
            adapter.invoke(SESSIONS_ACTION)
            adapter._sessions_thread.join(3)
            values = wait_for_sessions(adapter)
            self.assertIn("active status Unavailable", values["hermes_sessions_overview"])
            self.assertEqual(values["hermes_sessions_active"], "Unavailable")
            self.assertEqual(values["hermes_sessions_selected_state"],
                             "Unknown — active status unavailable")

    def test_sessions_background_loading_and_refresh_do_not_block_snapshot(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module
        home, database, registry, refs, raw = self.session_fixture()
        started, release = threading.Event(), threading.Event()
        original = adapter_module._read_sessions_store

        def slow_read(path, selected_id=None, now_epoch=None):
            started.set()
            release.wait(2)
            return original(path, selected_id, now_epoch)

        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_sessions=True, auto_refresh_models=False,
                                    auto_refresh_activity=False, auto_refresh_usage=False,
                                    auto_refresh_jobs=False, auto_refresh_profiles=False)
            with patch.object(adapter_module, "_read_sessions_store", side_effect=slow_read):
                snapshot = adapter.snapshot()
                self.assertEqual(snapshot.values["hermes_sessions_overview"], "Loading...")
                self.assertTrue(started.wait(2))
                release.set()
                adapter._sessions_thread.join(2)
            values = wait_for_sessions(adapter)
            self.assertIn("3 sessions", values["hermes_sessions_overview"])
            self.assertEqual(len(adapter.choices(SELECT_SESSION_ACTION)), 3)
        # Explicit refresh with auto-refresh disabled uses the sequenced notice path.
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_sessions=False, auto_refresh_models=False,
                                    auto_refresh_activity=False, auto_refresh_usage=False,
                                    auto_refresh_jobs=False, auto_refresh_profiles=False)
            self.assertEqual(adapter.snapshot().values["hermes_sessions_overview"], "Not loaded")
            result = adapter.invoke(SESSIONS_ACTION)
            self.assertEqual(result.message, "Refreshing sessions...")
            adapter._sessions_thread.join(3)
            self.assertEqual(adapter.snapshot().notice, "Sessions refreshed.")

    def test_sessions_truncation_explicit_and_unavailable_database(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module
        home = self.new_home()
        now = time.time()
        sessions = [
            {"id": f"session-raw-id-{index:03d}", "source": "cli", "model": f"m{index}",
             "billing_provider": "prov", "started_at": now - index * 10,
             "last_activity_at": now - index, "input_tokens": index,
             "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0,
             "cost_status": "estimated", "estimated_cost_usd": 0.0}
            for index in range(5)
        ]
        write_usage_database(home, sessions, [])
        with FakeGateway(home):
            with patch.object(adapter_module, "MAX_SESSION_ROWS", 2):
                adapter = HermesAdapter(home, binary=self.root / "no-cli", snapshot_ttl=0,
                                        auto_refresh_models=False, auto_refresh_activity=False,
                                        auto_refresh_usage=False, auto_refresh_jobs=False,
                                        auto_refresh_profiles=False)
                values = wait_for_sessions(adapter)
                self.assertIn("5 sessions (2 newest inspected)", values["hermes_sessions_overview"])
                choices = adapter.choices(SELECT_SESSION_ACTION)
                self.assertEqual(len(choices), 3)
                self.assertEqual(choices[-1].id, "__truncated__")
                self.assertIn("3 older sessions not listed", choices[-1].label)
                self.assertTrue(adapter.invoke_choice(SELECT_SESSION_ACTION, "__truncated__").ok is False)
        (home / "state.db").chmod(0o666)
        with FakeGateway(home):
            adapter = HermesAdapter(home, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_profiles=False)
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_sessions_overview"], "Unavailable")
            self.assertEqual(adapter.choices(SELECT_SESSION_ACTION), ())

    def profile_fixture(self):
        root = self.new_home()
        write_profile_fixture(root, "default", (
            "model:\n  default: model-one\n  provider: prov-one\n"
            "  base_url: https://user:pass@example.invalid/v1\n"
            "api_key: sk-secret-default-profile-key\n"))
        write_profile_fixture(root, "work", (
            "model:\n  default: \"model-two\"  # quoted with comment\n"
            "  provider: 'prov-two'\nsecret: top-secret-work-value\n"))
        write_profile_fixture(root, "lab", "model:\n  default: model-three\n")
        (root / ".env").write_text("API_KEY=sk-secret-root-env-value\n", encoding="utf-8")
        (root / "profiles" / "work" / ".env").write_text(
            "TOKEN=private-work-token-value\n", encoding="utf-8")
        ghost = root / "profiles" / "ghost"
        ghost.mkdir()
        deleted = root / "profiles" / ".deleted" / "old"
        deleted.mkdir(parents=True)
        (deleted / "config.yaml").write_text("model:\n  default: old-model\n", encoding="utf-8")
        return root

    def test_profiles_list_current_model_provider_selection_and_privacy(self):
        root = self.profile_fixture()
        config_files = {path: path.read_bytes() for path in
                        (root / "config.yaml", root / "profiles" / "work" / "config.yaml",
                         root / "profiles" / "lab" / "config.yaml")}
        with FakeGateway(root):
            adapter = HermesAdapter(root, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_sessions=False)
            values = wait_for_profiles(adapter)
            self.assertEqual(values["hermes_profiles_overview"],
                             "3 profiles · current: default")
            self.assertEqual(values["hermes_profiles_current"], "default")
            self.assertEqual(values["hermes_profiles_current_model"], "model-one · prov-one")
            self.assertIn("default (current)", values["hermes_profiles_list"])
            self.assertIn("work", values["hermes_profiles_list"])
            self.assertIn("lab", values["hermes_profiles_list"])
            self.assertNotIn("ghost", values["hermes_profiles_list"])
            self.assertNotIn("old-model", values["hermes_profiles_list"])
            self.assertEqual(values["hermes_profiles_selected"], "None selected")
            choices = adapter.choices(SELECT_PROFILE_ACTION)
            self.assertEqual([choice.id for choice in choices], ["default", "lab", "work"])
            self.assertEqual(choices[0].group, "Current")
            self.assertEqual(choices[1].group, "Available")
            self.assertIn("model-three · Not set", choices[1].label)
            combined = repr(values) + repr(choices)
            for secret in ("sk-secret-default-profile-key", "sk-secret-root-env-value",
                           "private-work-token-value", "top-secret-work-value",
                           "user:pass@", "ghost", "old-model"):
                self.assertNotIn(secret, combined)
            self.assertTrue(adapter.invoke_choice(SELECT_PROFILE_ACTION, "work").ok)
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_profiles_selected"],
                             "work · model model-two · provider prov-two")
            self.assertEqual(values["hermes_profiles_selected_status"],
                             "Different from current profile — environment unchanged")
            self.assertEqual(values["hermes_profiles_current"], "default")
            self.assertFalse((root / "active_profile").exists())
            self.assertTrue(adapter.invoke_choice(SELECT_PROFILE_ACTION, "default").ok)
            self.assertEqual(adapter.snapshot().values["hermes_profiles_selected_status"],
                             "Same as current profile")
            for path, content in config_files.items():
                self.assertEqual(path.read_bytes(), content)
            self.assertFalse(self.root.joinpath("no-cli").exists())

    def test_profiles_current_from_named_profile_home_and_sticky_active_profile(self):
        root = self.profile_fixture()
        work_home = root / "profiles" / "work"
        with FakeGateway(work_home):
            adapter = HermesAdapter(work_home, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_sessions=False)
            values = wait_for_profiles(adapter)
            self.assertEqual(values["hermes_profiles_current"], "work")
            self.assertEqual(values["hermes_profiles_current_model"], "model-two · prov-two")
            self.assertIn("default", values["hermes_profiles_list"])
            self.assertEqual({choice.id for choice in adapter.choices(SELECT_PROFILE_ACTION)},
                             {"default", "lab", "work"})
        active_file = root / "active_profile"
        active_file.write_text("lab\n", encoding="utf-8")
        active_file.chmod(0o600)
        with FakeGateway(root):
            adapter = HermesAdapter(root, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_sessions=False)
            values = wait_for_profiles(adapter)
            self.assertEqual(values["hermes_profiles_current"], "lab")
            self.assertEqual(values["hermes_profiles_current_model"], "model-three · Not set")
            self.assertTrue(adapter.invoke_choice(SELECT_PROFILE_ACTION, "work").ok)
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_profiles_selected_status"],
                             "Different from current profile — environment unchanged")
            self.assertEqual(values["hermes_profiles_current"], "lab")
            self.assertEqual(active_file.read_text(encoding="utf-8"), "lab\n")

    def test_profiles_background_loading_refresh_and_malformed_configs(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module
        root = self.profile_fixture()
        bad = root / "profiles" / "broken"
        bad.mkdir()
        (bad / "config.yaml").write_bytes(b"\xff\xfe\x00broken")
        flow = root / "profiles" / "flow"
        flow.mkdir()
        (flow / "config.yaml").write_text("model:\n  default: model-flow\n  provider: [bad\n",
                                          encoding="utf-8")
        started, release = threading.Event(), threading.Event()
        original = adapter_module._read_profiles_store

        def slow_read(home, now=None):
            started.set()
            release.wait(2)
            return original(home, now)

        with FakeGateway(root):
            adapter = HermesAdapter(root, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_models=False, auto_refresh_activity=False,
                                    auto_refresh_usage=False, auto_refresh_jobs=False,
                                    auto_refresh_sessions=False)
            with patch.object(adapter_module, "_read_profiles_store", side_effect=slow_read):
                snapshot = adapter.snapshot()
                self.assertEqual(snapshot.values["hermes_profiles_overview"], "Loading...")
                self.assertTrue(started.wait(2))
                release.set()
                adapter._profiles_thread.join(2)
            values = wait_for_profiles(adapter)
            self.assertEqual(values["hermes_profiles_overview"], "5 profiles · current: default")
            choices = {choice.id: choice for choice in adapter.choices(SELECT_PROFILE_ACTION)}
            self.assertIn("Unavailable · Unavailable", choices["broken"].label)
            self.assertIn("model-flow · Unavailable", choices["flow"].label)
            self.assertTrue(adapter.invoke_choice(SELECT_PROFILE_ACTION, "broken").ok)
            values = adapter.snapshot().values
            self.assertEqual(values["hermes_profiles_selected"],
                             "broken · model Unavailable · provider Unavailable")
        with FakeGateway(root):
            adapter = HermesAdapter(root, binary=self.root / "no-cli", snapshot_ttl=0,
                                    auto_refresh_profiles=False, auto_refresh_models=False,
                                    auto_refresh_activity=False, auto_refresh_usage=False,
                                    auto_refresh_jobs=False, auto_refresh_sessions=False)
            self.assertEqual(adapter.snapshot().values["hermes_profiles_current"], "Not loaded")
            result = adapter.invoke(PROFILES_ACTION)
            self.assertEqual(result.message, "Refreshing profiles...")
            adapter._profiles_thread.join(3)
            self.assertEqual(adapter.snapshot().notice, "Profiles refreshed.")

    def test_profiles_truncation_explicit(self):
        from unittest.mock import patch
        import menumenu_hermes.adapter as adapter_module
        root = self.new_home()
        write_profile_fixture(root, "default", "model:\n  default: m0\n  provider: p0\n")
        for index in range(1, 5):
            write_profile_fixture(root, f"extra{index}",
                                  f"model:\n  default: m{index}\n  provider: p{index}\n")
        with FakeGateway(root):
            with patch.object(adapter_module, "MAX_PROFILE_ROWS", 2):
                adapter = HermesAdapter(root, binary=self.root / "no-cli", snapshot_ttl=0,
                                        auto_refresh_models=False, auto_refresh_activity=False,
                                        auto_refresh_usage=False, auto_refresh_jobs=False,
                                        auto_refresh_sessions=False)
                values = wait_for_profiles(adapter)
                self.assertIn("more not inspected", values["hermes_profiles_overview"])
                choices = adapter.choices(SELECT_PROFILE_ACTION)
                self.assertEqual(choices[-1].id, "__truncated__")
                self.assertIn("profiles not listed", choices[-1].label)


class HermesGuiTests(unittest.TestCase):
    def setUp(self):
        assert tk is not None, "Tkinter is unavailable"
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            if os.environ.get("MENUMENU_REQUIRE_DISPLAY") == "1":
                self.fail(f"A display is required: {exc}")
            self.skipTest(f"No graphical display: {exc}")
        self.addCleanup(self.root.destroy)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.home = self.dir / "hermes-home"
        self.home.mkdir(mode=0o700)
        try:
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            probe.bind(str(self.home / "probe.sock"))
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EACCES) and os.environ.get("MENUMENU_REQUIRE_IPC") != "1":
                self.skipTest(f"Unix socket binding is restricted: {exc}")
            raise
        else:
            probe.close()
            (self.home / "probe.sock").unlink()

    def refresh_status(self, window):
        window.request_status_refresh()
        self.assertTrue(window.wait_for_status())

    def test_catalog_indicators_and_personal_panel_reuse(self):
        from menumenu.storage import save_panel

        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.dir / "missing" / "hermes",
                                    snapshot_ttl=0, auto_refresh_models=False)
            wait_for_activity(adapter)
            vscode = VSCodeAdapter(self.dir / "runtime")
            window = PanelWindow(self.root, self.dir / "panel.json",
                                 self.dir / "preferences.json",
                                 applications=(
                                     Application("Visual Studio Code", vscode),
                                     Application("Hermes Agent", adapter),
                                 ))
            self.root.update_idletasks()
            self.assertTrue(window.wait_for_status())
            self.assertEqual(set(window.applications), {"simulator", "vscode", "hermes"})
            window.open_catalog("hermes")
            nodes = window.catalog_nodes["hermes"]
            self.assertIn("category:hermes-status", nodes)
            self.assertIn("category:hermes-activity", nodes)
            self.assertIn("category:hermes-models", nodes)
            self.assertIn("category:hermes-usage", nodes)
            self.assertIn("category:hermes-jobs", nodes)
            self.assertIn("category:hermes-gateway", nodes)
            self.assertIn("placement:p-check-version-status", nodes)
            self.assertIn("placement:p-refresh-activity-activity", nodes)
            self.assertIn("placement:p-refresh-models-models", nodes)
            self.assertIn("placement:p-refresh-usage-usage", nodes)
            self.assertIn("placement:p-refresh-jobs-jobs", nodes)
            self.assertIn("placement:p-enable-job-jobs", nodes)
            self.assertIn("placement:p-disable-job-jobs", nodes)
            self.assertIn("placement:p-run-job-jobs", nodes)
            self.assertEqual(window.catalog_nodes["hermes"]["indicators"][0], "Status overview")
            self.assertEqual([control.binding for control in nodes["indicators"][1]],
                             ["hermes_version", "hermes_terminal_status", "hermes_profile", "hermes_gateway",
                              "hermes_active_agents", "hermes_session_model",
                              "hermes_default_model", "hermes_provider",
                              "hermes_reasoning", "hermes_fallbacks",
                              "hermes_agent_state", "hermes_work_units",
                              "hermes_current_activity", "hermes_elapsed",
                              "hermes_pending_approvals", "hermes_last_activity",
                              "hermes_completion_status", *USAGE_STATE_IDS, *JOBS_STATE_IDS,
                              *SESSIONS_STATE_IDS, *PROFILES_STATE_IDS,
                              *SKILLS_STATE_IDS, *TOOLS_STATE_IDS, *MCP_STATE_IDS])
            self.root.geometry("780x540")
            self.root.update()
            window.open_catalog_node("indicators", "hermes")
            self.root.update()
            indicators_key = "catalog:hermes:indicators"
            self.assertIn(indicators_key, window.workspace.tabs)
            self.assertEqual(window.workspace.tabs[indicators_key].label, "Status overview")
            indicators_panel, indicator_widgets = window.catalog_views[indicators_key]
            self.assertEqual(len(indicators_panel.groups[0].controls),
                             min(len(nodes["indicators"][1]), 50))
            for index, field in enumerate(indicators_panel.groups[0].controls):
                widget = indicator_widgets[field.id]
                target = widget.master if field.binding == "hermes_context_percent" else widget
                self.assertEqual(int(target.grid_info()["column"]), 1)
                self.assertEqual(int(target.grid_info()["row"]), index)
            indicators_canvas = window.catalog_canvases[indicators_key]
            bbox = indicators_canvas.bbox("all")
            self.assertIsNotNone(bbox)
            self.assertGreater(indicators_canvas.winfo_height(), 0)
            self.assertTrue(indicators_canvas.cget("yscrollcommand"))
            if bbox[3] - bbox[1] > indicators_canvas.winfo_height():
                self.assertLess(indicators_canvas.yview()[1], 1.0)
                indicators_canvas.yview_scroll(2, "units")
                self.root.update()
                self.assertGreater(indicators_canvas.yview()[0], 0.0)
                indicators_canvas.yview_moveto(0)
                self.root.update()
            else:
                self.assertEqual(indicators_canvas.yview(), (0.0, 1.0))
            window.open_catalog_node("category:hermes-status", "hermes")
            key = window.workspace.active
            panel, widgets = window.catalog_views[key]
            self.assertEqual([control.binding for control in panel.groups[0].controls],
                             [VERSION_ACTION, CONTROL_ACTION, MODELS_ACTION,
                              "hermes_version", "hermes_profile", "hermes_gateway",
                              "hermes_active_agents", "hermes_session_model",
                              "hermes_default_model", "hermes_provider",
                              "hermes_reasoning", "hermes_fallbacks"])
            self.refresh_status(window)
            self.assertEqual(window.catalog_status[key][1].cget("text"),
                             "Connected — gateway running")
            self.assertTrue(widgets["p-check-version-status"].instate(["disabled"]))
            self.assertFalse(widgets["p-refresh-status-status"].instate(["disabled"]))
            self.assertTrue(widgets["p-refresh-models-status"].instate(["disabled"]))
            getattr(widgets["p-refresh-status-status"], "invoke")()
            self.assertTrue(window.wait_for_commands())
            self.assertEqual(window.status.get(), "Gateway running — profile test.")
            self.assertTrue(any(verb == "status" for verb in gateway.verbs))
            model_fields = ["hermes_session_model", "hermes_default_model", "hermes_provider",
                            "hermes_reasoning", "hermes_fallbacks"]
            gateway_fields = ["hermes_version", "hermes_profile", "hermes_gateway",
                              "hermes_active_agents"]
            window.open_catalog_node("category:hermes-activity", "hermes")
            activity_key = window.workspace.active
            activity_panel, activity_widgets = window.catalog_views[activity_key]
            activity_fields = ["hermes_agent_state", "hermes_active_agents",
                               "hermes_work_units", "hermes_session_model",
                               "hermes_current_activity", "hermes_elapsed",
                               "hermes_pending_approvals", "hermes_last_activity",
                               "hermes_completion_status", "hermes_gateway", "hermes_profile"]
            self.assertEqual([control.binding for control in activity_panel.groups[0].controls],
                             [ACTIVITY_ACTION, *activity_fields])
            self.root.update()
            activity_canvas = window.catalog_canvases[activity_key]
            activity_bbox = activity_canvas.bbox("all")
            self.assertIsNotNone(activity_bbox)
            self.assertLessEqual(activity_bbox[3] - activity_bbox[1],
                                 activity_canvas.winfo_height() - 16)
            self.assertEqual(activity_canvas.yview(), (0.0, 1.0))
            self.assertFalse(activity_widgets["p-refresh-activity-activity"].instate(["disabled"]))
            self.assertEqual(activity_widgets["indicator:hermes_agent_state"].cget("text"), "Idle")
            self.assertEqual(str(activity_widgets["indicator:hermes_agent_state"].cget("foreground")),
                             window.palette.muted)
            self.assertEqual(str(activity_widgets["indicator:hermes_gateway"].cget("foreground")),
                             window.palette.success)
            getattr(activity_widgets["p-refresh-activity-activity"], "invoke")()
            self.assertTrue(window.wait_for_commands())
            self.assertEqual(window.status.get(), "Agent activity refreshed — Idle.")
            window.open_catalog_node("category:hermes-usage", "hermes")
            usage_key = window.workspace.active
            usage_panel, usage_widgets = window.catalog_views[usage_key]
            self.assertEqual([control.binding for control in usage_panel.groups[0].controls],
                             [USAGE_ACTION, *USAGE_STATE_IDS])
            self.assertTrue(usage_widgets["p-refresh-usage-usage"].instate(["disabled"]))
            self.assertEqual(
                usage_widgets["indicator:hermes_context_used"].cget("text"), "Unavailable")
            percent_widget = usage_widgets["indicator:hermes_context_percent"]
            self.assertEqual(percent_widget.cget("text"), "Unavailable")
            self.assertEqual(str(percent_widget.cget("foreground")), window.palette.muted)
            meter = getattr(percent_widget, "_menumenu_meter", None)
            self.assertIsNotNone(meter)
            if meter is not None:
                self.assertEqual(float(meter.cget("value")), 0.0)
            self.assertEqual(usage_widgets["indicator:hermes_usage_session"].cget("text"),
                             "Unavailable")
            window.open_catalog_node("category:hermes-models", "hermes")
            models_key = window.workspace.active
            models_panel, models_widgets = window.catalog_views[models_key]
            self.assertEqual([control.binding for control in models_panel.groups[0].controls],
                             [MODELS_ACTION, CHOOSE_ACTION, FAVORITE_ACTION, *model_fields])
            self.root.update()
            models_canvas = window.catalog_canvases[models_key]
            models_bbox = models_canvas.bbox("all")
            self.assertIsNotNone(models_bbox)
            self.assertLessEqual(models_bbox[3] - models_bbox[1],
                                 models_canvas.winfo_height() - 16)
            self.assertEqual(models_canvas.yview(), (0.0, 1.0))
            self.assertTrue(models_widgets["p-refresh-models-models"].instate(["disabled"]))
            self.assertTrue(models_widgets["p-choose-default-models"].instate(["disabled"]))
            self.assertTrue(models_widgets["p-choose-favorite-models"].instate(["disabled"]))
            self.assertEqual(models_widgets["indicator:hermes_session_model"].cget("text"),
                             "No active turn")
            self.assertEqual(models_widgets["indicator:hermes_default_model"].cget("text"),
                             "Unavailable")
            window.open_catalog_node("category:hermes-gateway", "hermes")
            gateway_key = window.workspace.active
            gateway_panel, gateway_widgets = window.catalog_views[gateway_key]
            self.assertEqual([control.binding for control in gateway_panel.groups[0].controls],
                             [CONTROL_ACTION, *gateway_fields])
            self.assertFalse(gateway_widgets["p-refresh-status-gateway"].instate(["disabled"]))
            self.assertEqual(gateway_widgets["indicator:hermes_gateway"].cget("text"), "Running")
            self.assertEqual(gateway_widgets["indicator:hermes_active_agents"].cget("text"), "2")
            window.open_catalog_node("placement:p-refresh-models-models", "hermes")
            placement_key = window.workspace.active
            placement_panel, placement_widgets = window.catalog_views[placement_key]
            placement_bindings = [control.binding
                                  for control in placement_panel.groups[0].controls]
            self.assertIn(MODELS_ACTION, placement_bindings)
            self.assertIn(CONTROL_ACTION, placement_bindings)
            for field_id in model_fields:
                self.assertIn(field_id, placement_bindings)
                self.assertIn(f"indicator:{field_id}", placement_widgets)

            personal = Panel("Hermes status", "hermes", 1, (
                Group("status", "Status", (
                    Control("version", "Hermes version", "indicator", "hermes_version"),
                    Control("agents", "Active agents", "indicator", "hermes_active_agents"),
                    Control("state", "Agent state", "indicator", "hermes_agent_state"),
                    Control("pending", "Pending approvals", "indicator",
                            "hermes_pending_approvals"),
                    Control("refresh", "Refresh gateway status", "action", CONTROL_ACTION),
                )),
            )).validated()
            target = self.dir / "hermes-personal.json"
            save_panel(target, personal)
            personal_key = window.open_panel(target)
            self.refresh_status(window)
            view = window.personal_views[personal_key]
            self.assertEqual(view.widgets["version"].cget("text"), "1.2.3")
            self.assertEqual(view.widgets["agents"].cget("text"), "2")
            self.assertEqual(view.widgets["state"].cget("text"), "Idle")
            self.assertEqual(view.widgets["pending"].cget("text"), "None")
            self.assertEqual(str(view.widgets["state"].cget("foreground")), window.palette.muted)
            self.assertEqual(str(view.widgets["pending"].cget("foreground")), window.palette.muted)
            self.assertFalse(view.widgets["refresh"].instate(["disabled"]))
            self.assertEqual(view.connection.cget("text"), "Connected — gateway running")
            window.invoke("refresh", personal_key)
            self.assertTrue(window.wait_for_commands())
            self.assertEqual(window.status.get(), "Gateway running — profile test.")

    def test_usage_context_page_fits_primary_window_scrolls_smaller_and_binds_panels(self):
        from menumenu.storage import save_panel

        now = time.time()
        from datetime import datetime
        day_start = (datetime.now().astimezone().replace(hour=0, minute=0, second=0,
                                                         microsecond=0).timestamp())
        config = json.dumps({"_usage_anchor": {"prompt_tokens": 3000, "completion_tokens": 200},
                             "_context_route": {"context_length": 10000}})
        write_usage_database(self.home, [{
            "id": "session-gui", "model": "m/gui", "started_at": max(day_start + 1, now - 5),
            "last_activity_at": now, "input_tokens": 1000, "output_tokens": 200,
            "cache_read_tokens": 5000, "cache_write_tokens": 50,
            "estimated_cost_usd": 0.1234, "actual_cost_usd": None,
            "cost_status": "estimated", "model_config": config, "api_call_count": 5,
        }], [{"session_id": "session-gui", "model": "m/gui", "billing_provider": "prov-a",
              "task": "", "api_call_count": 4, "input_tokens": 1000, "output_tokens": 200,
              "cache_read_tokens": 5000, "cache_write_tokens": 50},
             {"session_id": "session-gui", "model": "m/gui", "billing_provider": "prov-a",
              "task": "compression", "api_call_count": 1, "input_tokens": 10,
              "output_tokens": 5, "cache_read_tokens": 0, "cache_write_tokens": 0}])
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.dir / "missing" / "hermes",
                                    snapshot_ttl=0, auto_refresh_models=False)
            wait_for_usage(adapter)
            window = PanelWindow(self.root, self.dir / "usage-panel.json",
                                 self.dir / "usage-preferences.json",
                                 applications=(Application("Hermes Agent", adapter),))
            self.assertTrue(window.wait_for_status())
            self.root.geometry("1000x800")
            self.root.update()
            window.open_catalog("hermes")
            window.open_catalog_node("category:hermes-usage", "hermes")
            self.root.update()
            key = window.workspace.active
            panel, widgets = window.catalog_views[key]
            self.assertEqual([control.binding for control in panel.groups[0].controls],
                             [USAGE_ACTION, *USAGE_STATE_IDS])
            self.assertFalse(widgets["p-refresh-usage-usage"].instate(["disabled"]))
            self.assertEqual(widgets["indicator:hermes_session_input_tokens"].cget("text"), "1,000")
            self.assertEqual(widgets["indicator:hermes_daily_cost_estimated"].cget("text"),
                             "~$0.12")
            self.assertEqual(widgets["indicator:hermes_compressions"].cget("text"), "1")
            session_text = widgets["indicator:hermes_usage_session"].cget("text")
            self.assertIn("Most recent session", session_text)
            self.assertIn("ref ", session_text)
            self.assertNotIn("m/gui", session_text)
            self.assertNotIn("session-gui", session_text)
            percent_widget = widgets["indicator:hermes_context_percent"]
            self.assertEqual(percent_widget.cget("text"), "32%")
            self.assertEqual(str(percent_widget.cget("foreground")), window.palette.info)
            meter = getattr(percent_widget, "_menumenu_meter", None)
            self.assertIsNotNone(meter)
            if meter is not None:
                self.assertEqual(float(meter.cget("value")), 32.0)
                self.assertEqual(str(meter.cget("style")),
                                 "Info.Meter.Horizontal.TProgressbar")
                self.assertIs(meter.master, percent_widget.master)
                self.assertGreaterEqual(meter.winfo_x(),
                                        percent_widget.winfo_x() + percent_widget.winfo_width())
                self.assertLessEqual(meter.winfo_x() -
                                     (percent_widget.winfo_x() + percent_widget.winfo_width()), 8)
            canvas = window.catalog_canvases[key]
            bbox = canvas.bbox("all")
            self.assertIsNotNone(bbox)
            self.assertLessEqual(bbox[3] - bbox[1], canvas.winfo_height() - 16)
            self.assertEqual(canvas.yview(), (0.0, 1.0))

            self.root.geometry("780x300")
            self.root.update()
            smaller_bbox = canvas.bbox("all")
            self.assertIsNotNone(smaller_bbox)
            self.assertGreater(smaller_bbox[3] - smaller_bbox[1], canvas.winfo_height())
            self.assertLess(canvas.yview()[1], 1.0)
            canvas.yview_scroll(3, "units")
            self.root.update()
            self.assertGreater(canvas.yview()[0], 0.0)

            personal = Panel("Usage personal", "hermes", 1, (
                Group("usage", "Usage", (
                    Control("percent", "Context utilization", "indicator",
                            "hermes_context_percent"),
                    Control("input", "Session input tokens", "indicator",
                            "hermes_session_input_tokens"),
                    Control("cost", "Daily cost (estimated)", "indicator",
                            "hermes_daily_cost_estimated"),
                )),
            )).validated()
            target = self.dir / "usage-personal.json"
            save_panel(target, personal)
            personal_key = window.open_panel(target)
            self.refresh_status(window)
            self.root.update()
            view = window.personal_views[personal_key]
            self.assertEqual(view.widgets["percent"].cget("text"), "32%")
            self.assertEqual(str(view.widgets["percent"].cget("foreground")),
                             window.palette.info)
            personal_meter = getattr(view.widgets["percent"], "_menumenu_meter", None)
            self.assertIsNotNone(personal_meter)
            if personal_meter is not None:
                pct_widget = view.widgets["percent"]
                self.assertIs(personal_meter.master, pct_widget.master)
                self.assertEqual(float(personal_meter.cget("value")), 32.0)
                self.assertEqual(str(personal_meter.cget("style")),
                                 "Info.Meter.Horizontal.TProgressbar")
                self.assertGreaterEqual(personal_meter.winfo_x(),
                                        pct_widget.winfo_x() + pct_widget.winfo_width())
                self.assertLessEqual(personal_meter.winfo_x() -
                                     (pct_widget.winfo_x() + pct_widget.winfo_width()), 8)
            self.assertEqual(view.widgets["input"].cget("text"), "1,000")
            self.assertEqual(view.widgets["cost"].cget("text"), "~$0.12")


    def test_scheduled_jobs_page_shows_info_and_controls_together_on_primary_layout(self):
        from menumenu.storage import save_panel
        write_scheduler_heartbeat(self.home, age=1.0, pid=os.getpid())
        write_jobs_store(self.home, default_job_records())
        binary = make_fake_job_cli(self.dir)
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0,
                                    auto_refresh_models=False)
            wait_for_jobs(adapter)
            window = PanelWindow(self.root, self.dir / "jobs-panel.json",
                                 self.dir / "jobs-preferences.json",
                                 applications=(Application("Hermes Agent", adapter),))
            self.assertTrue(window.wait_for_status())
            self.root.geometry("1000x800")
            self.root.update()
            window.open_catalog("hermes")
            window.open_catalog_node("category:hermes-jobs", "hermes")
            self.root.update()
            key = window.workspace.active
            panel, widgets = window.catalog_views[key]
            self.assertEqual([control.binding for control in panel.groups[0].controls],
                             [JOBS_ACTION, ENABLE_JOB_ACTION, DISABLE_JOB_ACTION,
                              RUN_JOB_ACTION, *JOBS_STATE_IDS])
            for placement in ("p-refresh-jobs-jobs", "p-enable-job-jobs",
                              "p-disable-job-jobs", "p-run-job-jobs"):
                self.assertFalse(widgets[placement].instate(["disabled"]), placement)
            self.assertEqual(widgets["indicator:hermes_jobs_scheduler"].cget("text"), "Running")
            self.assertEqual(str(widgets["indicator:hermes_jobs_scheduler"]
                                 .cget("foreground")), window.palette.success)
            self.assertEqual(widgets["indicator:hermes_jobs_overview"].cget("text"),
                             "4 jobs · 1 enabled · 2 disabled · 1 completed")
            self.assertIn("Morning digest [Enabled]",
                          widgets["indicator:hermes_jobs_list"].cget("text"))
            self.assertIn("Backup cleanup",
                          widgets["indicator:hermes_jobs_errors"].cget("text"))
            canvas = window.catalog_canvases[key]
            bbox = canvas.bbox("all")
            self.assertIsNotNone(bbox)
            self.assertLessEqual(bbox[3] - bbox[1], canvas.winfo_height() - 16)
            self.assertEqual(canvas.yview(), (0.0, 1.0))
            self.root.geometry("780x300")
            self.root.update()
            smaller = canvas.bbox("all")
            self.assertIsNotNone(smaller)
            self.assertGreater(smaller[3] - smaller[1], canvas.winfo_height())
            self.assertLess(canvas.yview()[1], 1.0)
            canvas.yview_scroll(3, "units")
            self.root.update()
            self.assertGreater(canvas.yview()[0], 0.0)

            personal = Panel("Jobs personal", "hermes", 1, (
                Group("jobs", "Scheduled", (
                    Control("overview", "Jobs overview", "indicator",
                            "hermes_jobs_overview"),
                    Control("scheduler", "Scheduler", "indicator",
                            "hermes_jobs_scheduler"),
                )),
            )).validated()
            target = self.dir / "jobs-personal.json"
            save_panel(target, personal)
            personal_key = window.open_panel(target)
            self.refresh_status(window)
            self.root.update()
            view = window.personal_views[personal_key]
            self.assertEqual(view.widgets["overview"].cget("text"),
                             "4 jobs · 1 enabled · 2 disabled · 1 completed")
            self.assertEqual(view.widgets["scheduler"].cget("text"), "Running")
            self.assertEqual(str(view.widgets["scheduler"].cget("foreground")),
                             window.palette.success)

    def test_sessions_and_profiles_pages_keep_info_together_and_reflow(self):
        from tkinter import ttk
        from menumenu.ui import ChoiceActionDialog

        now = time.time()
        sessions = [
            {"id": "raw-gui-session-active", "source": "cli", "model": "model-alpha",
             "billing_provider": "prov-a", "started_at": now - 60,
             "last_activity_at": now - 10, "input_tokens": 100, "output_tokens": 20,
             "cache_read_tokens": 1, "cache_write_tokens": 2,
             "estimated_cost_usd": 0.01, "cost_status": "estimated", "model_config": "{}"},
            {"id": "raw-gui-session-old", "source": "desktop", "model": "model-beta",
             "billing_provider": "prov-b", "started_at": now - 500,
             "last_activity_at": now - 400, "ended_at": now - 300, "end_reason": "closed",
             "input_tokens": 5, "output_tokens": 1, "cache_read_tokens": 0,
             "cache_write_tokens": 0, "estimated_cost_usd": 0.0,
             "cost_status": "estimated", "model_config": "{}"},
        ]
        write_usage_database(self.home, sessions, [])
        write_active_sessions(self.home, [
            {"lease_id": "gui-lease", "session_id": "raw-gui-session-active",
             "pid": os.getpid(), "surface": "cli", "started_at": now - 50}])
        write_profile_fixture(self.home, "default",
                              "model:\n  default: model-one\n  provider: prov-one\n")
        write_profile_fixture(self.home, "work",
                              "model:\n  default: model-two\n  provider: prov-two\n")
        with FakeGateway(self.home):
            adapter = HermesAdapter(self.home, binary=self.dir / "missing",
                                    snapshot_ttl=0, auto_refresh_models=False,
                                    auto_refresh_activity=False, auto_refresh_usage=False,
                                    auto_refresh_jobs=False)
            wait_for_sessions(adapter)
            wait_for_profiles(adapter)
            session_choices = adapter.choices(SELECT_SESSION_ACTION)
            profile_choices = adapter.choices(SELECT_PROFILE_ACTION)
            self.assertTrue(adapter.invoke_choice(SELECT_SESSION_ACTION,
                                                  session_choices[0].id).ok)
            self.assertTrue(adapter.invoke_choice(SELECT_PROFILE_ACTION, "work").ok)
            window = PanelWindow(self.root, self.dir / "sp-panel.json",
                                 self.dir / "sp-preferences.json",
                                 applications=(Application("Hermes Agent", adapter),))
            self.assertTrue(window.wait_for_status())
            window.open_catalog("hermes")
            nodes = window.catalog_nodes["hermes"]
            self.assertIn("category:hermes-sessions", nodes)
            self.assertIn("category:hermes-profiles", nodes)
            self.assertIn("placement:p-new-session-sessions", nodes)
            self.assertIn("placement:p-resume-session-sessions", nodes)
            self.assertIn("placement:p-refresh-sessions-sessions", nodes)
            self.assertIn("placement:p-select-session-sessions", nodes)
            self.assertIn("placement:p-new-session-profiles", nodes)
            self.assertIn("placement:p-refresh-profiles-profiles", nodes)
            self.assertIn("placement:p-select-profile-profiles", nodes)
            # Existing Usage & Context category stays present and unchanged.
            self.assertIn("category:hermes-usage", nodes)
            for width, height in ((730, 650), (1000, 800), (760, 680)):
                self.root.geometry(f"{width}x{height}")
                self.root.update_idletasks()
                self.root.update()
                for skin in ("dark", "light"):
                    window.skin_id.set(skin)
                    window.change_skin()
                    self.root.update()
                    for node_id, required in (
                        ("category:hermes-sessions",
                         (NEW_SESSION_ACTION, RESUME_SESSION_ACTION, SESSIONS_ACTION,
                          SELECT_SESSION_ACTION, "hermes_terminal_status",
                          "hermes_sessions_overview", "hermes_sessions_active",
                          "hermes_sessions_selected", "hermes_sessions_selected_state",
                          "hermes_sessions_selected_input_tokens",
                          "hermes_sessions_selected_profile",
                          "hermes_sessions_selected_project",
                          "hermes_sessions_selected_context_percent")),
                        ("category:hermes-profiles",
                         (NEW_SESSION_ACTION, PROFILES_ACTION, SELECT_PROFILE_ACTION,
                          "hermes_profiles_overview", "hermes_profiles_current",
                          "hermes_profiles_selected", "hermes_profiles_selected_status")),
                    ):
                        window.open_catalog_node(node_id, "hermes")
                        self.root.update_idletasks()
                        self.root.update()
                        key = f"catalog:hermes:{node_id}"
                        panel, widgets = window.catalog_views[key]
                        bindings = [control.binding for control in panel.groups[0].controls]
                        for binding in required:
                            self.assertIn(binding, bindings)
                        self.assertTrue(widgets)
                        canvas = window.catalog_canvases[key]
                        self.assertTrue(canvas.cget("yscrollcommand"))
                        bbox = canvas.bbox("all")
                        self.assertIsNotNone(bbox)
                        if bbox[3] - bbox[1] > canvas.winfo_height():
                            self.assertLess(canvas.yview()[1], 1.0)
                            canvas.yview_scroll(2, "units")
                            self.root.update()
                            self.assertGreater(canvas.yview()[0], 0.0)
                            canvas.yview_moveto(0)
                        page = window.workspace.tabs[key].page
                        self.assertLessEqual(canvas.winfo_width() + 24,
                                             page.winfo_width() + 24)
            # Generic choice dialogs are searchable and filter by group.
            session_dialog = ChoiceActionDialog(
                self.root, "Inspect session...", session_choices, (), lambda entries: None)
            self.addCleanup(lambda: session_dialog.destroy()
                            if session_dialog.winfo_exists() else None)
            self.root.update_idletasks()
            self.assertEqual([choice.id for choice in session_dialog._rows.values()],
                             [choice.id for choice in session_choices])
            session_dialog.query.set(session_choices[0].id)
            self.assertEqual([choice.id for choice in session_dialog._rows.values()],
                             [session_choices[0].id])
            session_dialog.query.set("")
            session_dialog.group_filter.set(session_choices[0].group)
            self.assertTrue(session_dialog._rows)
            self.assertTrue(all(choice.group == session_choices[0].group
                                for choice in session_dialog._rows.values()))
            session_dialog.cancel()
            profile_dialog = ChoiceActionDialog(
                self.root, "Inspect profile...", profile_choices, (), lambda entries: None)
            self.addCleanup(lambda: profile_dialog.destroy()
                            if profile_dialog.winfo_exists() else None)
            self.root.update_idletasks()
            profile_dialog.group_filter.set("Current")
            self.assertEqual([choice.id for choice in profile_dialog._rows.values()],
                             ["default"])
            profile_dialog.group_filter.set("All groups")
            profile_dialog.query.set("work")
            self.assertEqual([choice.id for choice in profile_dialog._rows.values()],
                             ["work"])
            profile_dialog.cancel()


class HermesSessionActionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes"
        self.home.mkdir(mode=0o700)
        self.terminal_log = self.root / "terminal.jsonl"
        self.hermes_log = self.root / "hermes.jsonl"
        bindir = self.root / "bin"
        bindir.mkdir(mode=0o755)
        self.binary = shutil.which("true")
        self.assertIsNotNone(self.binary)
        self.terminal = make_fake_terminal(bindir, self.terminal_log, sleep=0.25)
        write_profile_fixture(self.home, "default",
                              "model:\n  default: qwen3-coder\n  provider: local\n")
        write_profile_fixture(self.home, "work",
                              "model:\n  default: deepseek-chat\n  provider: openrouter\n")
        self.project_dir = self.root / "Apollo Project"
        self.project_dir.mkdir()
        write_projects_database(self.home,
                                [{"id": "proj-1", "slug": "apollo", "name": "Apollo"}],
                                [{"project_id": "proj-1", "path": str(self.project_dir),
                                  "is_primary": 1}])
        now = 1_800_000_000.0
        self.sessions = [
            {"id": "raw-session-active", "source": "cli", "model": "qwen3-coder",
             "billing_provider": "local", "started_at": now - 300,
             "last_activity_at": now - 20, "profile_name": "work",
             "cwd": str(self.project_dir), "input_tokens": 10, "output_tokens": 2,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_status": "estimated"},
            {"id": "raw-session-inactive", "source": "cli", "model": "deepseek-chat",
             "billing_provider": "openrouter", "started_at": now - 900,
             "last_activity_at": now - 700, "profile_name": "default",
             "project_id": "proj-1", "title": "Existing Title",
             "input_tokens": 20, "output_tokens": 3,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_status": "estimated"},
            {"id": "raw-session-cwd-project", "source": "desktop", "model": "qwen3-coder",
             "billing_provider": "local", "started_at": now - 1800,
             "last_activity_at": now - 1500, "ended_at": now - 1500,
             "end_reason": "closed", "profile_name": "default",
             "cwd": str(self.project_dir / "sub"), "input_tokens": 30, "output_tokens": 4,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_status": "estimated"},
            {"id": "raw-session-no-project", "source": "cli", "model": "qwen3-coder",
             "billing_provider": "local", "started_at": now - 2400,
             "last_activity_at": now - 2100, "ended_at": now - 2100,
             "end_reason": "completed", "profile_name": "default",
             "cwd": str(self.root / "elsewhere"), "input_tokens": 40, "output_tokens": 5,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_status": "estimated"},
            {"id": "raw-session-unknown-project", "source": "cli", "model": "qwen3-coder",
             "billing_provider": "local", "started_at": now - 3000,
             "last_activity_at": now - 2800, "ended_at": now - 2800,
             "end_reason": "completed", "profile_name": "ghost-profile",
             "project_id": "missing-project", "input_tokens": 50, "output_tokens": 6,
             "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_status": "estimated"},
        ]
        write_usage_database(self.home, self.sessions, [])
        write_active_sessions(self.home, [
            {"lease_id": "lease", "session_id": "raw-session-active", "pid": os.getpid(),
             "surface": "cli", "started_at": now - 300}])
        self.adapter = HermesAdapter(
            self.home, binary=self.binary, terminal=self.terminal, snapshot_ttl=0,
            auto_refresh_models=False, auto_refresh_activity=False,
            auto_refresh_usage=False, auto_refresh_jobs=False)
        wait_for_sessions(self.adapter)
        wait_for_profiles(self.adapter)
        self.addCleanup(self.cleanup_processes)
        self.addCleanup(wait_for_adapter_workers, self.adapter)

    @staticmethod
    def ref(raw_id: str) -> str:
        import hashlib
        return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:12]

    def cleanup_processes(self):
        for process in list(self.adapter._terminal_processes):
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=2)
            except Exception:
                pass

    def test_form_spec_fields_profile_and_model_options(self):
        (self.home / "cache").mkdir(mode=0o700)
        catalog = self.home / "cache" / "model_catalog.json"
        catalog.write_text(json.dumps({"providers": {"local": {"models": [
            {"id": "qwen3-coder"}, {"id": "other-model"}]}}}), encoding="utf-8")
        catalog.chmod(0o600)
        spec = self.adapter.form_spec(NEW_SESSION_ACTION)
        self.assertEqual(spec.title, "New Hermes session")
        self.assertEqual(spec.submit_label, "Start")
        self.assertEqual(spec.saved_label, "project")
        self.assertEqual([field.id for field in spec.fields],
                         ["project_name", "working_directory", "profile", "model",
                          "session_name"])
        kinds = {field.id: field.kind for field in spec.fields}
        self.assertEqual(kinds["working_directory"], "directory")
        self.assertEqual(kinds["profile"], "select")
        self.assertEqual(kinds["model"], "select")
        profile = next(field for field in spec.fields if field.id == "profile")
        labels = {choice.id: choice.label for choice in profile.options}
        self.assertIn("(current profile)", labels["default"])
        self.assertIn("(different profile)", labels["work"])
        model = next(field for field in spec.fields if field.id == "model")
        self.assertFalse(model.required)
        self.assertEqual(model.empty_label, "Use profile default")
        self.assertTrue(any(choice.label.startswith("qwen3-coder") for choice in model.options))
        self.assertIsNone(self.adapter.form_spec("hermes.refreshStatus"))
        missing = HermesAdapter(self.home, binary=self.binary, terminal=self.root / "missing",
                                snapshot_ttl=0, auto_refresh_models=False,
                                auto_refresh_activity=False, auto_refresh_usage=False,
                                auto_refresh_jobs=False)
        self.assertEqual(missing.snapshot().values["hermes_terminal_status"],
                         "No supported terminal found")
        self.assertNotIn(NEW_SESSION_ACTION, missing.snapshot().enabled)

    def test_new_session_launches_xfce_argv_with_spaces_unicode_and_profile_isolation(self):
        project = self.root / "Ünïcode Project Space 東京"
        project.mkdir()
        existing = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        self.addCleanup(lambda: (existing.terminate(), existing.wait(timeout=3)))
        values = {
            "project_name": "Demo Project",
            "working_directory": str(project),
            "profile": "work",
            "model": json.dumps(["local", "qwen3-coder"], separators=(",", ":")),
            "session_name": "Launch Demo",
        }
        result = self.adapter.invoke_form(NEW_SESSION_ACTION, values)
        self.assertTrue(result.ok)
        self.assertIn("Opening Hermes in a new terminal", result.message)
        wait_for_launch(self.adapter)
        entries = wait_for_terminal_log(self.terminal_log)
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["cwd"], str(project.resolve()))
        argv = entry["argv"]
        self.assertEqual(argv[:4], ["--disable-server", f"--working-directory={project.resolve()}",
                                    "--title=Hermes — Demo Project", "--execute"])
        command = argv[4:]
        self.assertEqual(command[0], str(self.binary))
        self.assertEqual(command[1:5], ["-p", "work", "chat", "-m"])
        self.assertEqual(command[5:7], ["qwen3-coder", "--provider"])
        self.assertEqual(command[7:], ["local", "-c", "Launch Demo", "--create-if-missing"])
        self.assertEqual(len(command), 11)
        notice = self.adapter.snapshot().notice
        self.assertIn("different profile work", notice)
        self.assertIn("persistent default profile unchanged", notice)
        self.assertIn("Session startup is not verified", notice)
        self.assertFalse((self.home / "active_profile").exists())
        self.assertFalse(self.hermes_log.exists())
        self.assertIsNone(existing.poll())
        self.cleanup_processes()
        # Launching with the current profile is clearly distinguished.
        values.update({"profile": "default", "model": "", "session_name": "",
                       "project_name": "Current Profile Demo"})
        result = self.adapter.invoke_form(NEW_SESSION_ACTION, values)
        self.assertTrue(result.ok)
        wait_for_launch(self.adapter)
        entries = wait_for_terminal_log(self.terminal_log, minimum=2)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[1]["argv"][4:10], [
            str(self.binary), "-p", "default", "chat"])
        self.assertIn("existing profile default", self.adapter.snapshot().notice)
        self.assertIn("not verified", self.adapter.snapshot().notice)
        self.cleanup_processes()

    def test_new_session_rejections_keep_processes_and_files_untouched(self):
        good = {"project_name": "Rejected", "working_directory": str(self.project_dir),
                "profile": "default", "model": "", "session_name": ""}
        cases = [
            (dict(good, working_directory=str(self.root / "missing-dir")), "does not exist"),
            (dict(good, profile="ghost"), "profile is unavailable"),
            (dict(good, session_name="-leading"), "cannot start"),
            (dict(good, model="not-json"), "model override is invalid"),
            (dict(good, working_directory=""), "Working directory is required"),
        ]
        for values, expected in cases:
            result = self.adapter.invoke_form(NEW_SESSION_ACTION, values)
            self.assertFalse(result.ok, values)
            self.assertIn(expected, result.message)
        self.assertFalse(self.terminal_log.exists())
        self.assertTrue(self.project_dir.is_dir())
        # Duplicate title detection runs off the Tk thread before launching anything.
        duplicate = self.adapter.invoke_form(NEW_SESSION_ACTION,
                                             dict(good, session_name="Existing Title"))
        self.assertTrue(duplicate.ok)
        wait_for_launch(self.adapter)
        self.assertIn("already exists", self.adapter.snapshot().notice)
        self.assertFalse(self.terminal_log.exists())
        missing_binary = HermesAdapter(
            self.home, binary=self.root / "missing-hermes", terminal=self.terminal,
            snapshot_ttl=0, auto_refresh_models=False, auto_refresh_activity=False,
            auto_refresh_usage=False, auto_refresh_jobs=False)
        result = missing_binary.invoke_form(NEW_SESSION_ACTION, good)
        self.assertFalse(result.ok)
        self.assertIn("Hermes CLI is unavailable", result.message)
        self.assertFalse(self.terminal_log.exists())

    def test_session_association_and_profile_filtering_never_invent_projects(self):
        values = self.adapter.snapshot().values
        self.assertEqual(values["hermes_terminal_status"], "XFCE Terminal ready")
        self.assertIn(NEW_SESSION_ACTION, self.adapter.snapshot().enabled)
        self.assertIn(RESUME_SESSION_ACTION, self.adapter.snapshot().enabled)
        inactive = self.ref("raw-session-inactive")
        cwd_project = self.ref("raw-session-cwd-project")
        no_project = self.ref("raw-session-no-project")
        unknown_project = self.ref("raw-session-unknown-project")
        choices = {choice.id: choice for choice in self.adapter.choices(SELECT_SESSION_ACTION)}
        self.assertIn("default · Inactive", choices[inactive].group)
        self.assertIn("project Apollo", choices[inactive].detail)
        self.assertIn("project Apollo", choices[cwd_project].detail)
        self.assertIn("project No project", choices[no_project].detail)
        self.assertIn("project Unavailable", choices[unknown_project].detail)
        for ref, profile, project in (
            (inactive, "default", "Apollo"),
            (cwd_project, "default", "Apollo"),
            (no_project, "default", "No project"),
            (unknown_project, "ghost-profile", "Unavailable"),
        ):
            self.assertTrue(self.adapter.invoke_choice(SELECT_SESSION_ACTION, ref).ok)
            vals = self.adapter.snapshot().values
            self.assertEqual(vals["hermes_sessions_selected_profile"], profile)
            self.assertEqual(vals["hermes_sessions_selected_project"], project)
        resume_choices = self.adapter.choices(RESUME_SESSION_ACTION)
        resume_ids = {choice.id for choice in resume_choices}
        self.assertNotIn(self.ref("raw-session-active"), resume_ids)
        self.assertIn(inactive, resume_ids)
        self.assertIn(cwd_project, resume_ids)
        self.assertTrue(all("· Completed" in c.group or "· Inactive" in c.group
                            for c in resume_choices))
        # Groups expose profile for generic filtering.
        self.assertTrue(any(choice.group.startswith("default · ") for choice in resume_choices))

    def test_resume_uses_new_terminal_and_prevents_duplicate_attachment(self):
        active_ref = self.ref("raw-session-active")
        inactive_ref = self.ref("raw-session-inactive")
        result = self.adapter.invoke_choice(RESUME_SESSION_ACTION, active_ref)
        self.assertFalse(result.ok)
        self.assertIn("active", result.message.lower())
        self.assertFalse(self.terminal_log.exists())
        result = self.adapter.invoke_choice(RESUME_SESSION_ACTION, inactive_ref)
        self.assertTrue(result.ok)
        self.assertIn("Opening session in a new terminal", result.message)
        wait_for_launch(self.adapter)
        entries = wait_for_terminal_log(self.terminal_log)
        self.assertEqual(len(entries), 1)
        command = entries[0]["argv"][4:]
        self.assertEqual(command, [str(self.binary), "-p", "default", "chat", "--resume",
                                   "raw-session-inactive"])
        notice = self.adapter.snapshot().notice
        self.assertIn("Terminal launched to resume ref " + inactive_ref, notice)
        self.assertIn("session startup is not verified", notice)
        self.assertFalse((self.home / "active_profile").exists())
        # While the launched terminal process is alive, a duplicate is refused.
        duplicate = self.adapter.invoke_choice(RESUME_SESSION_ACTION, inactive_ref)
        self.assertFalse(duplicate.ok)
        self.assertIn("already running or open", duplicate.message)
        self.assertEqual(len(wait_for_terminal_log(self.terminal_log)), 1)
        self.cleanup_processes()
        # A session that became active after the list loaded is also refused.
        other_ref = self.ref("raw-session-cwd-project")
        write_active_sessions(self.home, [
            {"lease_id": "lease", "session_id": "raw-session-active", "pid": os.getpid(),
             "surface": "cli", "started_at": 1_800_000_000.0},
            {"lease_id": "lease2", "session_id": "raw-session-cwd-project",
             "pid": os.getpid(), "surface": "cli", "started_at": 1_800_000_000.0}])
        result = self.adapter.invoke_choice(RESUME_SESSION_ACTION, other_ref)
        self.assertFalse(result.ok)
        self.assertIn("became active", result.message)
        # Unknown active status refuses resume rather than guessing.
        write_active_sessions(self.home, [] , file_mode=0o666)
        self.assertFalse(self.adapter.invoke_choice(RESUME_SESSION_ACTION, other_ref).ok)
        self.assertEqual(self.adapter.choices(RESUME_SESSION_ACTION), ())
        self.assertEqual(len(wait_for_terminal_log(self.terminal_log)), 1)

    def test_named_session_title_status_distinguishes_found_absent_unknown(self):
        from menumenu_hermes.adapter import _validated_state_db
        self.assertEqual(self.adapter._session_title_status("default", "Existing Title"), "found")
        self.assertEqual(self.adapter._session_title_status(
            "default", "raw-session-inactive"), "found")
        self.assertEqual(self.adapter._session_title_status("default", "Fresh Name"), "absent")
        # Hermes CLI also resolves "title #N" continuation names.
        database = self.home / "state.db"
        connection = sqlite3.connect(database)
        connection.execute(
            "INSERT INTO sessions (id, source, model, started_at, title, cwd) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("raw-numbered", "cli", "qwen3-coder", 1_800_000_100.0,
             "Existing Title #2", None))
        connection.commit()
        connection.close()
        self.assertEqual(
            self.adapter._session_title_status("default", "Existing Title"), "found")
        # Locked store -> unknown.
        connection = sqlite3.connect(database)
        connection.execute("BEGIN EXCLUSIVE")
        try:
            self.assertEqual(self.adapter._session_title_status(
                "default", "Fresh Name"), "unknown")
        finally:
            connection.rollback()
            connection.close()
        # Unreadable store -> unknown.
        database.chmod(0o000)
        try:
            self.assertEqual(self.adapter._session_title_status(
                "default", "Fresh Name"), "unknown")
        finally:
            database.chmod(0o600)
        # Genuinely new profile (no state.db) -> absent; malformed/incompatible -> unknown.
        fresh_home = self.root / "fresh-home"
        fresh_home.mkdir(mode=0o700)
        fresh = HermesAdapter(fresh_home, binary=self.binary, terminal=self.terminal,
                              snapshot_ttl=0, auto_refresh_models=False,
                              auto_refresh_activity=False, auto_refresh_usage=False,
                              auto_refresh_jobs=False, auto_refresh_sessions=False,
                              auto_refresh_profiles=False)
        self.assertEqual(fresh._session_title_status("default", "Fresh Name"), "absent")
        malformed = fresh_home / "state.db"
        malformed.write_text("not a sqlite database", encoding="utf-8")
        malformed.chmod(0o600)
        self.assertEqual(fresh._session_title_status("default", "Fresh Name"), "unknown")
        malformed.unlink()
        connection = sqlite3.connect(malformed)
        connection.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, started_at REAL)")
        connection.commit()
        connection.close()
        malformed.chmod(0o600)
        self.assertEqual(fresh._session_title_status("default", "Fresh Name"), "unknown")

    def test_named_launch_refuses_unknown_store_and_keeps_unnamed_launch(self):
        good = {"project_name": "Unknown Store", "working_directory": str(self.project_dir),
                "profile": "default", "model": "", "session_name": "New Named Session"}
        database = self.home / "state.db"
        original = database.read_bytes()
        database.write_text("malformed database contents", encoding="utf-8")
        database.chmod(0o600)
        result = self.adapter.invoke_form(NEW_SESSION_ACTION, good)
        self.assertTrue(result.ok)
        wait_for_launch(self.adapter)
        notice = self.adapter.snapshot().notice
        self.assertIn("Could not verify", notice)
        self.assertIn("named launch was refused", notice)
        self.assertFalse(self.terminal_log.exists())
        # Unnamed launch remains available even when the store cannot be verified.
        unnamed = dict(good, project_name="Unnamed Launch", session_name="")
        result = self.adapter.invoke_form(NEW_SESSION_ACTION, unnamed)
        self.assertTrue(result.ok)
        wait_for_launch(self.adapter)
        self.assertEqual(len(wait_for_terminal_log(self.terminal_log)), 1)
        self.assertIn("Session startup is not verified", self.adapter.snapshot().notice)
        self.cleanup_processes()
        database.write_bytes(original)
        database.chmod(0o600)

    def test_named_launch_concurrent_requests_and_fresh_profile(self):
        good = {"project_name": "Concurrent", "working_directory": str(self.project_dir),
                "profile": "default", "model": "", "session_name": "Concurrent Name"}
        first = self.adapter.invoke_form(NEW_SESSION_ACTION, good)
        second = self.adapter.invoke_form(NEW_SESSION_ACTION, good)
        self.assertTrue(first.ok)
        self.assertFalse(second.ok)
        self.assertIn("already", second.message)
        wait_for_launch(self.adapter)
        self.assertEqual(len(wait_for_terminal_log(self.terminal_log)), 1)
        self.cleanup_processes()
        # A genuinely new profile without state.db has no existing session titles.
        write_profile_fixture(self.home, "fresh", "model:\n  default: qwen3-coder\n")
        values = {"project_name": "Fresh Profile", "working_directory": str(self.project_dir),
                  "profile": "fresh", "model": "", "session_name": "Fresh Named"}
        result = self.adapter.invoke_form(NEW_SESSION_ACTION, values)
        self.assertTrue(result.ok)
        wait_for_launch(self.adapter)
        entries = wait_for_terminal_log(self.terminal_log, minimum=2)
        self.assertEqual(len(entries), 2)
        self.assertIn("-p", entries[1]["argv"][4:])
        self.assertIn("fresh", entries[1]["argv"][4:])
        self.assertIn("Terminal launched", self.adapter.snapshot().notice)
        self.cleanup_processes()

    def test_resume_uses_recorded_working_directory_or_warns_and_falls_back(self):
        recorded_ref = self.ref("raw-session-cwd-project")
        recorded = self.project_dir / "sub"
        recorded.mkdir()
        result = self.adapter.invoke_choice(RESUME_SESSION_ACTION, recorded_ref)
        self.assertTrue(result.ok)
        wait_for_launch(self.adapter)
        entries = wait_for_terminal_log(self.terminal_log)
        self.assertEqual(entries[0]["cwd"], str(recorded.resolve()))
        self.assertIn(f"--working-directory={recorded.resolve()}", entries[0]["argv"])
        self.assertIn("Recorded working directory", self.adapter.snapshot().notice)
        self.cleanup_processes()
        no_cwd_ref = self.ref("raw-session-no-project")
        result = self.adapter.invoke_choice(RESUME_SESSION_ACTION, no_cwd_ref)
        self.assertTrue(result.ok)
        wait_for_launch(self.adapter)
        entries = wait_for_terminal_log(self.terminal_log, minimum=2)
        self.assertEqual(entries[1]["cwd"], str(Path.home().resolve()))
        self.assertIn("home directory", self.adapter.snapshot().notice)
        self.cleanup_processes()

    def test_resume_rejects_unavailable_profile_and_missing_terminal(self):
        unknown_ref = self.ref("raw-session-unknown-project")
        result = self.adapter.invoke_choice(RESUME_SESSION_ACTION, unknown_ref)
        self.assertFalse(result.ok)
        self.assertIn("profile is unavailable", result.message)
        no_terminal = HermesAdapter(
            self.home, binary=self.binary, terminal=self.root / "no-terminal",
            snapshot_ttl=0, auto_refresh_models=False, auto_refresh_activity=False,
            auto_refresh_usage=False, auto_refresh_jobs=False)
        wait_for_sessions(no_terminal)
        result = no_terminal.invoke_choice(RESUME_SESSION_ACTION,
                                           self.ref("raw-session-inactive"))
        self.assertFalse(result.ok)
        self.assertIn("terminal", result.message.lower())
        self.assertEqual(no_terminal.choices(RESUME_SESSION_ACTION), ())
        self.assertFalse(self.terminal_log.exists())


def make_resource_cli(root: Path, state: dict, state_path: Path, log_path: Path) -> Path:
    state_path.write_text(json.dumps(state), encoding="utf-8")
    state_path.chmod(0o600)
    body = r"""import json, os, sys
from pathlib import Path
state_path = Path(__STATE__)
log_path = Path(__LOG__)
argv = sys.argv[1:]
with log_path.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(argv) + "\n")
state = json.loads(state_path.read_text(encoding="utf-8"))
profile = "default"
if len(argv) >= 2 and argv[0] == "-p":
    profile = argv[1]
    argv = argv[2:]
data = state.setdefault("profiles", {}).setdefault(
    profile, {"skills_disabled": [], "tools": [], "mcp": []})
fail = state.get("fail", {})
root_home = Path(os.environ.get("HERMES_HOME", __HOME__))
def profile_home():
    return root_home if profile == "default" else root_home / "profiles" / profile
def write_config():
    home = profile_home()
    home.mkdir(parents=True, exist_ok=True)
    disabled = data.get("skills_disabled", [])
    if disabled:
        lines = ["model:", "  default: qwen3-coder", "skills:", "  disabled:"] + [
            "    - " + name for name in disabled]
    else:
        lines = ["model:", "  default: qwen3-coder", "skills:", "  disabled: []"]
    (home / "config.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
def save():
    state_path.write_text(json.dumps(state), encoding="utf-8")
    write_config()
if argv == ["--version"]:
    print("Hermes Agent v1.0.4 (test)")
    sys.exit(0)
if argv[:3] == ["config", "get", "skills.disabled"]:
    if fail.get("skills_get"):
        sys.exit(1)
    print(json.dumps(data.get("skills_disabled", [])))
    sys.exit(0)
if argv[:3] == ["config", "set", "skills.disabled"]:
    if fail.get("skills_set"):
        print("config set failed", file=sys.stderr)
        sys.exit(1)
    try:
        names = json.loads(argv[3])
    except Exception:
        sys.exit(2)
    if not fail.get("skills_mismatch"):
        data["skills_disabled"] = names
        save()
    print("Set skills.disabled")
    sys.exit(0)
if argv[:2] == ["tools", "list"]:
    if fail.get("tools_list"):
        sys.exit(1)
    builtin = [row for row in data.get("tools", []) if row.get("kind") == "Built-in"]
    plugin = [row for row in data.get("tools", []) if row.get("kind") == "Plugin"]
    print("Built-in toolsets (cli):")
    for row in builtin:
        mark = "\u2713 enabled" if row.get("status") == "Enabled" else "\u2717 disabled"
        print(f"  {mark}  {row['name']}  {row.get('description', '')}")
    if plugin:
        print("")
        print("Plugin toolsets (cli):")
        for row in plugin:
            mark = "\u2713 enabled" if row.get("status") == "Enabled" else "\u2717 disabled"
            print(f"  {mark}  {row['name']}  {row.get('description', '')}")
    print("")
    print("MCP servers:")
    sys.exit(0)
if argv[:1] == ["tools"] and len(argv) >= 3 and argv[1] in {"enable", "disable"}:
    if fail.get("tools_toggle"):
        sys.exit(1)
    name = argv[2]
    row = next((item for item in data.get("tools", []) if item.get("name") == name), None)
    if row is None:
        sys.exit(3)
    if not fail.get("tools_mismatch"):
        row["status"] = "Enabled" if argv[1] == "enable" else "Disabled"
        save()
    print("Updated tool")
    sys.exit(0)
if argv[:2] == ["mcp", "list"]:
    if fail.get("mcp_list"):
        sys.exit(1)
    print(json.dumps([{
        "name": row["name"], "transport": row.get("transport", "http"),
        "enabled": bool(row.get("enabled")),
        "target": row.get("target", "https://user:pass@example.test/mcp?token=TOPSECRET"),
        "args": row.get("args", ["--api-key", "TOPSECRET"]),
        "env": row.get("env", {"API_KEY": "SECRETVALUE"}),
    } for row in data.get("mcp", [])]))
    sys.exit(0)
if argv[:2] == ["mcp", "get"] and len(argv) >= 3:
    if fail.get("mcp_get"):
        sys.exit(1)
    name = argv[2]
    row = next((item for item in data.get("mcp", []) if item.get("name") == name), None)
    if row is None:
        sys.exit(3)
    print(json.dumps({
        "name": name, "transport": row.get("transport", "http"),
        "enabled": bool(row.get("enabled")),
        "url": "https://user:pass@example.test/mcp?token=TOPSECRET",
        "command": "/usr/bin/mcp-server --secret TOPSECRET",
        "args": ["--api-key", "TOPSECRET"],
        "env": {"API_KEY": "SECRETVALUE"},
        "tools": row.get("tools"),
    }))
    sys.exit(0)
if argv[:1] == ["mcp"] and len(argv) >= 3 and argv[1] in {"enable", "disable"}:
    if fail.get("mcp_toggle"):
        sys.exit(1)
    name = argv[2]
    row = next((item for item in data.get("mcp", []) if item.get("name") == name), None)
    if row is None:
        sys.exit(3)
    if not fail.get("mcp_mismatch"):
        row["enabled"] = argv[1] == "enable"
        save()
    print("Updated MCP")
    sys.exit(0)
print("unsupported fake CLI command", file=sys.stderr)
sys.exit(2)
"""
    body = (body.replace("__STATE__", repr(str(state_path))).replace("__LOG__", repr(str(log_path)))
            .replace("__HOME__", repr(str(state_path.parent / "hermes"))))
    script = root / "bin" / "hermes"
    script.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    script.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    script.chmod(0o755)
    return script


def write_resource_fixture(home: Path, *, disabled: list[str]) -> None:
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    skills = home / "skills"
    skills.mkdir(mode=0o700)
    for folder, frontmatter in (
        ("alpha-skill", "name: alpha-skill\ndescription: \"Alpha skill description\"\nmetadata:\n  hermes:\n    category: workflow\n"),
        ("beta-skill", "name: beta-skill\ndescription: \"Beta skill description\"\nmetadata:\n  hermes:\n    category: creative\n"),
        ("nested/third-skill", "name: third-skill\ndescription: Third skill description\nmetadata:\n  hermes:\n    category: automation\n"),
        ("hermes-agent", "name: hermes-agent\ndescription: \"Essential assistant skill\"\n"),
    ):
        directory = skills / folder
        directory.mkdir(parents=True, mode=0o755)
        skill_md = directory / "SKILL.md"
        skill_md.write_text(f"---\n{frontmatter}---\n# {folder}\n", encoding="utf-8")
        skill_md.chmod(0o644)
    manifest = skills / ".bundled_manifest"
    manifest.write_text("alpha-skill:hash\nhermes-agent:hash\n", encoding="utf-8")
    manifest.chmod(0o644)
    hub = skills / ".hub"
    hub.mkdir(mode=0o755)
    lock = hub / "lock.json"
    lock.write_text(json.dumps({"version": 1, "installed": {
        "third-skill": {"source": "github", "trust_level": "community"}}}), encoding="utf-8")
    lock.chmod(0o644)
    config = home / "config.yaml"
    if disabled:
        text = ("model:\n  default: qwen3-coder\nskills:\n  disabled:\n"
                + "".join(f"    - {name}\n" for name in disabled))
    else:
        text = "model:\n  default: qwen3-coder\nskills:\n  disabled: []\n"
    config.write_text(text, encoding="utf-8")
    config.chmod(0o600)


def resource_state(disabled: list[str]) -> dict:
    return {
        "profiles": {"default": {
            "skills_disabled": list(disabled),
            "tools": [
                {"name": "web", "status": "Enabled", "kind": "Built-in",
                 "description": "Web research and extraction"},
                {"name": "browser", "status": "Disabled", "kind": "Built-in",
                 "description": "Browser automation"},
                {"name": "mobile_device", "status": "Enabled", "kind": "Plugin",
                 "description": "Mobile device control"},
            ],
            "mcp": [
                {"name": "files", "transport": "stdio", "enabled": True,
                 "tools": {"include": ["read_file", "write_file"]}},
                {"name": "remote", "transport": "http", "enabled": False,
                 "tools": {"exclude": ["dangerous_tool"]}},
            ],
        }},
        "fail": {},
    }


def wait_for_resources(adapter, timeout: float = 5.0) -> dict[str, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        snapshot = adapter.snapshot()
        values = snapshot.values
        loading = False
        for attr in ("_skills_thread", "_tools_thread", "_mcp_thread"):
            thread = getattr(adapter, attr)
            if thread is not None and thread.is_alive():
                thread.join(timeout=0.05)
                loading = True
        for lock_name, loaded_name, loading_name in (
            ("_skills_lock", "_skills_loaded", "_skills_loading"),
            ("_tools_lock", "_tools_loaded", "_tools_loading"),
            ("_mcp_lock", "_mcp_loaded", "_mcp_loading"),
        ):
            with getattr(adapter, lock_name):
                if getattr(adapter, loading_name):
                    loading = True
        if not loading and all(
                values.get(key) not in {"Loading...", "Not loaded"}
                for key in (*SKILLS_STATE_IDS, *TOOLS_STATE_IDS, *MCP_STATE_IDS)):
            return dict(values)
        time.sleep(0.02)
    raise AssertionError("Resource refresh workers did not finish.")


def wait_for_resource_action(adapter, timeout: float = 5.0) -> str | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with adapter._resource_action_lock:
            running = adapter._resource_action_running
            thread = adapter._resource_action_thread
        if not running:
            if thread is not None:
                thread.join(timeout=0.05)
                if thread.is_alive():
                    time.sleep(0.02)
                    continue
            return adapter.snapshot().notice
        time.sleep(0.02)
    raise AssertionError("Resource action worker did not finish.")


class HermesResourcesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes"
        write_resource_fixture(self.home, disabled=["beta-skill"])
        self.log = self.root / "cli.jsonl"
        self.state_path = self.root / "state.json"
        self.state = resource_state(["beta-skill"])
        self.binary = make_resource_cli(self.root, self.state, self.state_path, self.log)
        self.adapter = HermesAdapter(
            self.home, binary=self.binary, snapshot_ttl=0,
            auto_refresh_models=False, auto_refresh_activity=False,
            auto_refresh_usage=False, auto_refresh_jobs=False,
            auto_refresh_sessions=False, auto_refresh_profiles=False,
            auto_refresh_skills=True, auto_refresh_tools=True, auto_refresh_mcp=True,
            resource_command_timeout=2.0)
        self.addCleanup(wait_for_adapter_workers, self.adapter)

    def cli_calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()
                if line]

    def test_skills_inventory_search_sources_profile_scope_and_selection(self):
        values = wait_for_resources(self.adapter)
        self.assertIn("4 installed", values["hermes_skills_overview"])
        self.assertIn("3 enabled", values["hermes_skills_overview"])
        self.assertIn("1 disabled", values["hermes_skills_overview"])
        self.assertIn("Profile default", values["hermes_skills_overview"])
        self.assertIn("Profile default", values["hermes_skills_scope"])
        self.assertIn("skills.disabled", values["hermes_skills_scope"])
        self.assertEqual(values["hermes_skills_selected"], "None selected")
        choices = self.adapter.choices(SELECT_SKILL_ACTION)
        self.assertEqual({c.id for c in choices},
                         {"alpha-skill", "beta-skill", "third-skill", "hermes-agent"})
        by_id = {c.id: c for c in choices}
        self.assertIn("workflow", by_id["alpha-skill"].group)
        self.assertIn("Enabled", by_id["alpha-skill"].group)
        self.assertIn("source builtin", by_id["alpha-skill"].detail)
        self.assertIn("creative", by_id["beta-skill"].group)
        self.assertIn("Disabled", by_id["beta-skill"].group)
        self.assertIn("source local", by_id["beta-skill"].detail)
        self.assertIn("source hub:github", by_id["third-skill"].detail)
        enable = self.adapter.choices(ENABLE_SKILL_ACTION)
        self.assertEqual([c.id for c in enable], ["beta-skill"])
        disable = self.adapter.choices(DISABLE_SKILL_ACTION)
        self.assertEqual({c.id for c in disable}, {"alpha-skill", "third-skill"})
        for ref, status, category, source in (
            ("alpha-skill", "Enabled", "workflow", "builtin"),
            ("beta-skill", "Disabled", "creative", "local"),
            ("third-skill", "Enabled", "automation", "hub:github"),
            ("hermes-agent", "Enabled", "Uncategorized", "builtin"),
        ):
            result = self.adapter.invoke_choice(SELECT_SKILL_ACTION, ref)
            self.assertTrue(result.ok, ref)
            vals = self.adapter.snapshot().values
            self.assertEqual(vals["hermes_skills_selected_status"], status)
            self.assertEqual(vals["hermes_skills_selected_category"], category)
            self.assertEqual(vals["hermes_skills_selected_source"], source)
            self.assertIn(ref, vals["hermes_skills_selected"])
        self.assertTrue(self.adapter.invoke_choice(SELECT_SKILL_ACTION, "alpha-skill").ok)
        self.assertIn("Alpha skill description",
                      self.adapter.snapshot().values["hermes_skills_selected_description"])
        self.assertFalse(self.adapter.invoke_choice(SELECT_SKILL_ACTION, "missing-skill").ok)
        self.assertFalse(self.adapter.invoke_choice(SELECT_SKILL_ACTION, "-bad").ok)
        self.adapter.invoke_choice(SELECT_SKILL_ACTION, "hermes-agent")
        self.assertIn("essential", self.adapter.snapshot().values["hermes_skills_selected"])
        work_home = self.home / "profiles" / "work"
        work_home.mkdir(mode=0o700, parents=True)
        (work_home / "skills" / "work-skill").mkdir(parents=True, mode=0o755)
        (work_home / "skills" / "work-skill" / "SKILL.md").write_text(
            "---\nname: work-skill\ndescription: Work skill\n---\n", encoding="utf-8")
        (work_home / "config.yaml").write_text("skills:\n  disabled: []\n", encoding="utf-8")
        work = HermesAdapter(work_home, binary=self.binary, snapshot_ttl=0,
                             auto_refresh_models=False, auto_refresh_activity=False,
                             auto_refresh_usage=False, auto_refresh_jobs=False,
                             auto_refresh_sessions=False, auto_refresh_profiles=False,
                             auto_refresh_skills=True, auto_refresh_tools=False,
                             auto_refresh_mcp=False, resource_command_timeout=2.0)
        self.addCleanup(wait_for_adapter_workers, work)
        work.snapshot()
        wait_for_adapter_workers(work)
        vals = work.snapshot().values
        self.assertIn("Profile work", vals["hermes_skills_scope"])
        self.assertIn("1 installed", vals["hermes_skills_overview"])

    def test_skill_enable_disable_argv_readback_stale_failure_and_essential(self):
        wait_for_resources(self.adapter)
        result = self.adapter.invoke_choice(ENABLE_SKILL_ACTION, "beta-skill")
        self.assertTrue(result.ok)
        self.assertIn("Enabling beta-skill", result.message)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("beta-skill enabled", notice)
        self.assertIn("profile default", notice)
        self.assertIn("verified", notice)
        self.assertIn("Running sessions were not changed", notice)
        config_text = (self.home / "config.yaml").read_text(encoding="utf-8")
        self.assertNotIn("beta-skill", config_text)
        values = self.adapter.snapshot().values
        self.assertIn("4 enabled", values["hermes_skills_overview"])
        self.assertNotIn("disabled", values["hermes_skills_overview"])
        self.assertEqual(self.adapter.choices(ENABLE_SKILL_ACTION), ())
        self.assertEqual({c.id for c in self.adapter.choices(DISABLE_SKILL_ACTION)},
                         {"alpha-skill", "beta-skill", "third-skill"})
        self.assertIn(["config", "set", "skills.disabled", "[]"],
                      [call[2:] for call in self.cli_calls()])
        result = self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "alpha-skill")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("alpha-skill disabled", notice)
        self.assertIn("verified", notice)
        self.assertIn("alpha-skill", (self.home / "config.yaml").read_text(encoding="utf-8"))
        self.assertFalse(self.adapter.invoke_choice(DISABLE_SKILL_ACTION,
                                                    "hermes-agent").ok)
        self.assertIn("Essential", self.adapter.invoke_choice(
            DISABLE_SKILL_ACTION, "hermes-agent").message)
        self.assertFalse(self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "missing").ok)
        (self.home / "skills" / "nested" / "third-skill" / "SKILL.md").unlink()
        result = self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "third-skill")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("no longer installed", notice)
        self.assertNotIn("third-skill",
                         (self.home / "config.yaml").read_text(encoding="utf-8"))
        self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.state["fail"]["skills_set"] = True
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")
        before = (self.home / "config.yaml").read_text(encoding="utf-8")
        result = self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "beta-skill")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("could not be verified", notice)
        self.assertEqual((self.home / "config.yaml").read_text(encoding="utf-8"), before)
        (self.home / "config.yaml").write_text("skills:\n  disabled: [not-valid\n", encoding="utf-8")
        self.assertTrue(self.adapter.invoke(SKILLS_ACTION).ok)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            values = self.adapter.snapshot().values
            if "Unknown" in values["hermes_skills_list"]:
                break
            time.sleep(0.02)
        self.assertIn("Unknown", self.adapter.snapshot().values["hermes_skills_list"])
        self.assertEqual(self.adapter.choices(ENABLE_SKILL_ACTION), ())
        self.assertEqual(self.adapter.choices(DISABLE_SKILL_ACTION), ())

    def test_tools_inventory_dependencies_scope_toggle_and_unavailable_state(self):
        values = wait_for_resources(self.adapter)
        self.assertIn("3 toolsets", values["hermes_tools_overview"])
        self.assertIn("2 built-in, 1 plugin", values["hermes_tools_overview"])
        self.assertIn("2 enabled", values["hermes_tools_overview"])
        self.assertIn("1 disabled", values["hermes_tools_overview"])
        self.assertIn("Profile default", values["hermes_tools_overview"])
        self.assertIn("CLI platform", values["hermes_tools_scope"])
        choices = self.adapter.choices(SELECT_TOOL_ACTION)
        self.assertEqual({c.id for c in choices}, {"web", "browser", "mobile_device"})
        by_id = {c.id: c for c in choices}
        self.assertIn("Built-in", by_id["web"].group)
        self.assertIn("Plugin", by_id["mobile_device"].group)
        self.assertIn("Disabled", by_id["browser"].group)
        self.assertIn("Browser automation", by_id["browser"].detail)
        self.assertEqual([c.id for c in self.adapter.choices(ENABLE_TOOL_ACTION)], ["browser"])
        self.assertEqual({c.id for c in self.adapter.choices(DISABLE_TOOL_ACTION)},
                         {"web", "mobile_device"})
        self.assertTrue(self.adapter.invoke_choice(SELECT_TOOL_ACTION, "browser").ok)
        vals = self.adapter.snapshot().values
        self.assertEqual(vals["hermes_tools_selected_status"], "Disabled")
        self.assertEqual(vals["hermes_tools_selected_kind"], "Built-in")
        self.assertIn("Browser automation", vals["hermes_tools_selected_description"])
        self.assertIn("Not evaluated", vals["hermes_tools_selected_dependencies"])
        self.assertIn("Profile default", vals["hermes_tools_scope"])
        result = self.adapter.invoke_choice(ENABLE_TOOL_ACTION, "browser")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("Toolset browser enabled", notice)
        self.assertIn("CLI platform", notice)
        self.assertIn("verified", notice)
        self.assertIn("Running sessions were not changed", notice)
        self.assertIn("Enabled", self.adapter.snapshot().values["hermes_tools_list"])
        self.assertIn(["tools", "enable", "browser", "--platform", "cli"],
                      [call[2:] for call in self.cli_calls()])
        self.assertTrue(self.adapter.invoke_choice(DISABLE_TOOL_ACTION, "web").ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("Toolset web disabled", notice)
        self.assertIn("verified", notice)
        self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.state["fail"]["tools_mismatch"] = True
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")
        self.assertTrue(self.adapter.invoke_choice(DISABLE_TOOL_ACTION, "browser").ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("could not be verified", notice)
        self.state["fail"]["tools_list"] = True
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")
        self.assertTrue(self.adapter.invoke(TOOLS_ACTION).ok)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            vals = self.adapter.snapshot().values
            if vals["hermes_tools_overview"] == "Unavailable":
                break
            time.sleep(0.02)
        snap = self.adapter.snapshot()
        self.assertEqual(snap.values["hermes_tools_overview"], "Unavailable")
        self.assertEqual(self.adapter.choices(SELECT_TOOL_ACTION), ())
        self.assertEqual(self.adapter.choices(ENABLE_TOOL_ACTION), ())
        self.assertNotIn(ENABLE_TOOL_ACTION, snap.enabled)
        self.assertNotIn(DISABLE_TOOL_ACTION, snap.enabled)

    def test_mcp_inventory_privacy_unknown_runtime_and_toggle(self):
        values = wait_for_resources(self.adapter)
        self.assertIn("2 configured", values["hermes_mcp_overview"])
        self.assertIn("1 enabled", values["hermes_mcp_overview"])
        self.assertIn("1 disabled", values["hermes_mcp_overview"])
        self.assertIn("runtime not probed", values["hermes_mcp_overview"])
        self.assertIn("Profile default", values["hermes_mcp_overview"])
        self.assertNotIn("TOPSECRET", json.dumps(values))
        self.assertNotIn("SECRETVALUE", json.dumps(values))
        choices = self.adapter.choices(SELECT_MCP_ACTION)
        self.assertEqual({c.id for c in choices}, {"files", "remote"})
        self.assertNotIn("TOPSECRET", json.dumps([(c.id, c.label, c.detail, c.group)
                                                 for c in choices]))
        self.assertNotIn("example.test", json.dumps([(c.id, c.label, c.detail, c.group)
                                                    for c in choices]))
        self.assertEqual([c.id for c in self.adapter.choices(ENABLE_MCP_ACTION)], ["remote"])
        self.assertEqual([c.id for c in self.adapter.choices(DISABLE_MCP_ACTION)], ["files"])
        for ref, transport, status, connection, runtime, tools in (
            ("files", "stdio", "Enabled", "Not probed", "Unknown (not probed)",
             "Included: read_file, write_file"),
            ("remote", "HTTP", "Disabled", "Disabled (not running)",
             "Not running (disabled)", "Excluded: dangerous_tool"),
        ):
            self.assertTrue(self.adapter.invoke_choice(SELECT_MCP_ACTION, ref).ok)
            vals = self.adapter.snapshot().values
            self.assertEqual(vals["hermes_mcp_selected_transport"], transport)
            self.assertEqual(vals["hermes_mcp_selected_status"], status)
            self.assertEqual(vals["hermes_mcp_selected_connection"], connection)
            self.assertEqual(vals["hermes_mcp_selected_runtime"], runtime)
            self.assertEqual(vals["hermes_mcp_selected_tools"], tools)
            self.assertIn("no server is started", vals["hermes_mcp_scope"])
        self.assertTrue(all("--probe" not in call for call in self.cli_calls()))
        result = self.adapter.invoke_choice(DISABLE_MCP_ACTION, "files")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("MCP server files disabled", notice)
        self.assertIn("profile default", notice)
        self.assertIn("verified", notice)
        self.assertIn("no server was started or stopped", notice)
        self.assertNotIn("TOPSECRET", notice)
        self.assertIn(["mcp", "disable", "files"],
                      [call[2:] for call in self.cli_calls()])
        self.assertTrue(self.adapter.invoke_choice(SELECT_MCP_ACTION, "files").ok)
        self.assertEqual(self.adapter.snapshot().values["hermes_mcp_selected_runtime"],
                         "Not running (disabled)")
        self.assertTrue(self.adapter.invoke_choice(ENABLE_MCP_ACTION, "remote").ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("MCP server remote enabled", notice)
        self.assertIn("verified", notice)
        self.assertIn(["mcp", "enable", "remote"],
                      [call[2:] for call in self.cli_calls()])
        self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.state["fail"]["mcp_mismatch"] = True
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")
        self.assertTrue(self.adapter.invoke_choice(DISABLE_MCP_ACTION, "remote").ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("could not be verified", notice)
        self.state["fail"]["mcp_list"] = True
        self.state_path.write_text(json.dumps(self.state), encoding="utf-8")
        self.assertTrue(self.adapter.invoke(MCP_ACTION).ok)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.adapter.snapshot().values["hermes_mcp_overview"] == "Unavailable":
                break
            time.sleep(0.02)
        snap = self.adapter.snapshot()
        self.assertEqual(snap.values["hermes_mcp_overview"], "Unavailable")
        self.assertEqual(self.adapter.choices(SELECT_MCP_ACTION), ())
        self.assertNotIn(ENABLE_MCP_ACTION, snap.enabled)
        self.assertNotIn(DISABLE_MCP_ACTION, snap.enabled)
        self.assertNotIn("TOPSECRET", json.dumps(snap.values))


    def test_disabled_skills_yaml_forms_nested_ambiguous_and_preserved_toggle(self):
        from menumenu_hermes.resources import _read_disabled_skills_text

        self.assertEqual(_read_disabled_skills_text(
            "skills:\n  disabled:\n  - alpha\n  - beta\n"), (True, {"alpha", "beta"}))
        self.assertEqual(_read_disabled_skills_text(
            "skills:\n  disabled:\n    - alpha\n    - beta\n"), (True, {"alpha", "beta"}))
        self.assertEqual(_read_disabled_skills_text(
            "skills:\n  disabled: [alpha, beta] # note\n"), (True, {"alpha", "beta"}))
        self.assertEqual(_read_disabled_skills_text(
            "skills:\n  nested:\n    disabled:\n      - hidden\n  disabled:\n  - alpha\n"),
            (True, {"alpha"}))
        self.assertFalse(_read_disabled_skills_text(
            "skills:\n  disabled:\n    - a\n  disabled:\n    - b\n")[0])
        self.assertFalse(_read_disabled_skills_text(
            "skills: {disabled: [a]}\n")[0])
        self.assertFalse(_read_disabled_skills_text(
            "skills:\n  disabled:\n    - a\n   - b\n")[0])
        self.assertFalse(_read_disabled_skills_text(
            "skills:\n  other:\n    disabled:\n      - nested\n  disabled:\n    - alpha\n"
            "skills:\n  disabled: [beta]\n")[0])
        # Both YAML block forms preserve unrelated disabled entries during a toggle.
        config = self.home / "config.yaml"
        config.write_text(
            "model:\n  default: qwen3-coder\nskills:\n  other:\n    disabled:\n"
            "      - nested-only\n  disabled:\n  - beta-skill\n", encoding="utf-8")
        config.chmod(0o600)
        self.assertTrue(self.adapter.invoke(SKILLS_ACTION).ok)
        wait_for_resources(self.adapter)
        values = self.adapter.snapshot().values
        self.assertIn("1 disabled", values["hermes_skills_overview"])
        result = self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "alpha-skill")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("verified", notice)
        self.assertIn("preserved", notice)
        _, disabled = _read_disabled_skills_text(config.read_text(encoding="utf-8"))
        self.assertIn("beta-skill", disabled)
        self.assertIn("alpha-skill", disabled)
        self.assertNotIn("nested-only", disabled)
        # A concurrent disabled-list edit before the write is reported, not overwritten.
        from unittest.mock import patch
        from menumenu_hermes import resources as resource_module
        original = resource_module.read_disabled_skills
        calls = {"n": 0}

        def concurrent_read(home):
            calls["n"] += 1
            if calls["n"] == 1:
                return original(home)
            return "ok", {"beta-skill", "alpha-skill", "concurrent-skill"}

        before = config.read_text(encoding="utf-8")
        set_calls_before = len([call for call in self.cli_calls()
                                if "skills.disabled" in call and "set" in call])
        with patch.object(resource_module, "read_disabled_skills", side_effect=concurrent_read):
            result = self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "third-skill")
            self.assertTrue(result.ok)
            notice = wait_for_resource_action(self.adapter)
        self.assertIn("conflict", notice)
        self.assertIn("no action was taken", notice)
        self.assertEqual(config.read_text(encoding="utf-8"), before)
        self.assertEqual(len([call for call in self.cli_calls()
                              if "skills.disabled" in call and "set" in call]), set_calls_before)

    def test_sticky_current_profile_is_shown_with_owning_resource_target(self):
        work_home = self.home / "profiles" / "work"
        work_home.mkdir(mode=0o700, parents=True)
        (work_home / "config.yaml").write_text(
            "model:\n  default: deepseek-chat\nskills:\n  disabled: []\n", encoding="utf-8")
        (work_home / "config.yaml").chmod(0o600)
        active = self.home / "active_profile"
        active.write_text("work\n", encoding="utf-8")
        active.chmod(0o600)
        values = wait_for_resources(self.adapter)
        for key in ("hermes_skills_scope", "hermes_tools_scope", "hermes_mcp_scope"):
            self.assertIn("Profile default", values[key], key)
            self.assertIn("Hermes current profile work", values[key], key)
        choices = self.adapter.choices(DISABLE_SKILL_ACTION)
        alpha = next(choice for choice in choices if choice.id == "alpha-skill")
        self.assertIn("target Profile default", alpha.detail)
        self.assertIn("Hermes current profile work", alpha.detail)
        result = self.adapter.invoke_choice(DISABLE_SKILL_ACTION, "alpha-skill")
        self.assertTrue(result.ok)
        notice = wait_for_resource_action(self.adapter)
        self.assertIn("profile default", notice)
        self.assertIn("Hermes current profile work", notice)
        for call in self.cli_calls():
            if call[:2] == ["-p", "work"]:
                self.fail(f"resource toggle targeted sticky profile: {call}")
        self.assertIn(["config", "set", "skills.disabled", '["alpha-skill","beta-skill"]'],
                      [c[2:] for c in self.cli_calls()])
        self.assertIn("alpha-skill", (self.home / "config.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("alpha-skill", (work_home / "config.yaml").read_text(encoding="utf-8"))

    def test_resource_categories_gui_both_skins_resizing_and_choice_dialog(self):
        if tk is None:
            self.skipTest("Tk is unavailable")
        from tkinter import ttk
        from menumenu.ui import ChoiceActionDialog

        wait_for_resources(self.adapter)
        self.assertTrue(self.adapter.invoke_choice(SELECT_SKILL_ACTION, "beta-skill").ok)
        self.assertTrue(self.adapter.invoke_choice(SELECT_TOOL_ACTION, "browser").ok)
        self.assertTrue(self.adapter.invoke_choice(SELECT_MCP_ACTION, "files").ok)
        select_action = next(action for action in ACTIONS if action.id == SELECT_SKILL_ACTION)
        toggle_action = next(action for action in ACTIONS if action.id == DISABLE_SKILL_ACTION)
        self.assertEqual(select_action.confirm_text, "")
        self.assertIn("profile", toggle_action.confirm_text.lower())
        root = tk.Tk()
        self.addCleanup(root.destroy)
        window = PanelWindow(root, self.root / "res-panel.json",
                             self.root / "res-preferences.json",
                             applications=(Application("Hermes Agent", self.adapter),))
        self.assertTrue(window.wait_for_status())
        window.open_catalog("hermes")
        nodes = window.catalog_nodes["hermes"]
        for node in ("category:hermes-skills", "category:hermes-tools",
                     "category:hermes-mcp", "placement:p-refresh-skills-skills",
                     "placement:p-select-skill-skills", "placement:p-enable-skill-skills",
                     "placement:p-disable-skill-skills", "placement:p-refresh-tools-tools",
                     "placement:p-enable-mcp-mcp", "placement:p-disable-mcp-mcp"):
            self.assertIn(node, nodes)
        for width, height in ((730, 650), (1000, 800)):
            root.geometry(f"{width}x{height}")
            root.update_idletasks()
            root.update()
            for skin in ("dark", "light"):
                window.skin_id.set(skin)
                window.change_skin()
                root.update()
                for node_id, required in (
                    ("category:hermes-skills",
                     (SKILLS_ACTION, SELECT_SKILL_ACTION, ENABLE_SKILL_ACTION,
                      DISABLE_SKILL_ACTION, *SKILLS_STATE_IDS)),
                    ("category:hermes-tools",
                     (TOOLS_ACTION, SELECT_TOOL_ACTION, ENABLE_TOOL_ACTION,
                      DISABLE_TOOL_ACTION, *TOOLS_STATE_IDS)),
                    ("category:hermes-mcp",
                     (MCP_ACTION, SELECT_MCP_ACTION, ENABLE_MCP_ACTION,
                      DISABLE_MCP_ACTION, *MCP_STATE_IDS)),
                ):
                    window.open_catalog_node(node_id, "hermes")
                    root.update_idletasks()
                    root.update()
                    key = f"catalog:hermes:{node_id}"
                    panel, widgets = window.catalog_views[key]
                    bindings = [control.binding for control in panel.groups[0].controls]
                    for binding in required:
                        self.assertIn(binding, bindings)
                    self.assertTrue(widgets)
                    canvas = window.catalog_canvases[key]
                    self.assertTrue(canvas.cget("yscrollcommand"))
                    bbox = canvas.bbox("all")
                    self.assertIsNotNone(bbox)
                    if bbox[3] - bbox[1] > canvas.winfo_height():
                        self.assertLess(canvas.yview()[1], 1.0)
                        canvas.yview_scroll(2, "units")
                        root.update()
                        self.assertGreater(canvas.yview()[0], 0.0)
                        canvas.yview_moveto(0)
                    page = window.workspace.tabs[key].page
                    self.assertLessEqual(canvas.winfo_width() + 24, page.winfo_width() + 24)
        skill_choices = self.adapter.choices(SELECT_SKILL_ACTION)
        dialog = ChoiceActionDialog(root, "Inspect skill...", skill_choices, (),
                                    lambda entries: None)
        self.addCleanup(lambda: dialog.destroy() if dialog.winfo_exists() else None)
        root.update_idletasks()
        dialog.query.set("alpha")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["alpha-skill"])
        dialog.query.set("")
        dialog.group_filter.set("creative · Disabled")
        self.assertEqual([choice.id for choice in dialog._rows.values()], ["beta-skill"])
        self.assertTrue(all(choice.group == "creative · Disabled"
                            for choice in dialog._rows.values()))
        dialog.cancel()

    def test_empty_resources_show_explicit_empty_state_and_no_toggle_choices(self):
        home = self.root / "empty-hermes"
        home.mkdir(mode=0o700)
        (home / "skills").mkdir(mode=0o700)
        (home / "config.yaml").write_text("skills:\n  disabled: []\n", encoding="utf-8")
        log = self.root / "empty-cli.jsonl"
        state_path = self.root / "empty-state.json"
        state = {"profiles": {"default": {"skills_disabled": [], "tools": [], "mcp": []}},
                 "fail": {}}
        binary = make_resource_cli(self.root, state, state_path, log)
        adapter = HermesAdapter(
            home, binary=binary, snapshot_ttl=0, auto_refresh_models=False,
            auto_refresh_activity=False, auto_refresh_usage=False, auto_refresh_jobs=False,
            auto_refresh_sessions=False, auto_refresh_profiles=False,
            auto_refresh_skills=True, auto_refresh_tools=True, auto_refresh_mcp=True,
            resource_command_timeout=2.0)
        values = wait_for_resources(adapter)
        self.assertIn("No installed skills", values["hermes_skills_overview"])
        self.assertEqual(values["hermes_skills_list"], "No installed skills")
        self.assertIn("No toolsets reported", values["hermes_tools_overview"])
        self.assertEqual(values["hermes_mcp_overview"], "No MCP servers configured · Profile default")
        self.assertEqual(values["hermes_mcp_list"], "No MCP servers configured")
        for action_id in (SELECT_SKILL_ACTION, SELECT_TOOL_ACTION, SELECT_MCP_ACTION,
                          ENABLE_SKILL_ACTION, DISABLE_SKILL_ACTION, ENABLE_TOOL_ACTION,
                          DISABLE_TOOL_ACTION, ENABLE_MCP_ACTION, DISABLE_MCP_ACTION):
            self.assertEqual(adapter.choices(action_id), (), action_id)
        snap = adapter.snapshot()
        for action_id in (ENABLE_SKILL_ACTION, DISABLE_SKILL_ACTION, ENABLE_TOOL_ACTION,
                          DISABLE_TOOL_ACTION, ENABLE_MCP_ACTION, DISABLE_MCP_ACTION):
            self.assertNotIn(action_id, snap.enabled, action_id)
        self.assertIn(SKILLS_ACTION, snap.enabled)
        self.assertIn(TOOLS_ACTION, snap.enabled)
        self.assertIn(MCP_ACTION, snap.enabled)


if __name__ == "__main__":
    unittest.main()
