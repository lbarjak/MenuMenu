"""Hermes Agent adapter. Read-only local discovery, CLI probes and model configuration.

The adapter never starts the gateway, never mints session tickets and never uses
WebSocket RPC or gateway mutations. The gateway socket contributes only the
read-only ``identify``, ``status`` and ``active-work`` verbs; the CLI contributes
only the fixed probes declared in ``commands.json`` and ``MODEL_PROBES``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import selectors
import shutil
import socket
import stat
import subprocess
import threading
import time

from menumenu.adapter import Action, Catalog, Result, Snapshot, StateField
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
VERSION_CACHE_SECONDS = 300.0
MODEL_CACHE_SECONDS = 300.0
MAX_MESSAGE = 160
MAX_MODEL_TEXT = 80
MAX_FALLBACK_TEXT = 80

CONTROL_ACTION = "hermes.refreshStatus"
VERSION_ACTION = "hermes.checkVersion"
MODELS_ACTION = "hermes.refreshModels"

MODEL_STATE_IDS = (
    "hermes_default_model",
    "hermes_provider",
    "hermes_reasoning",
    "hermes_fallbacks",
)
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


def private_path(path: Path, kind) -> bool:
    """True for a path owned by this user with no group or other permissions."""
    try:
        info = path.lstat()
        return kind(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
    except OSError:
        return False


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
        if transport == "cli":
            if not argv:
                raise ValueError(f"CLI action {action_id} needs a fixed argv.")
            argv_by_id[action_id] = tuple(argv)
        elif transport in {"control", "model_config"}:
            if argv:
                raise ValueError(f"{transport} action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        else:
            raise ValueError(f"Unknown transport for Hermes action {action_id}.")
        transport_by_id[action_id] = transport
        actions.append(Action(action_id, item["label"], category=tuple(item["category"]),
                              note=item.get("note", ""),
                              related_actions=tuple(item.get("related_actions", ())),
                              related_state_fields=tuple(related_state)))
    if (argv_by_id.get(VERSION_ACTION) != ("--version",)
            or argv_by_id.get(CONTROL_ACTION) is not None
            or argv_by_id.get(MODELS_ACTION) is not None
            or transport_by_id.get(CONTROL_ACTION) != "control"
            or transport_by_id.get(MODELS_ACTION) != "model_config"
            or set(argv_by_id) != {CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION}):
        raise ValueError("Hermes command manifest does not match the allowlisted adapter actions.")
    return tuple(actions), argv_by_id, transport_by_id


ACTIONS, ACTION_ARGV, ACTION_TRANSPORT = _load_manifest()
ACTION_IDS = frozenset(ACTION_ARGV)
STATE_FIELDS = (
    StateField("hermes_version", "Hermes version"),
    StateField("hermes_profile", "Profile"),
    StateField("hermes_gateway", "Gateway status"),
    StateField("hermes_active_agents", "Active agents"),
    StateField("hermes_session_model", "Live session model"),
    StateField("hermes_default_model", "Default model (config)"),
    StateField("hermes_provider", "Provider (config)"),
    StateField("hermes_reasoning", "Reasoning (config)"),
    StateField("hermes_fallbacks", "Fallbacks (config)"),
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


class HermesAdapter:
    """Expose read-only Hermes state, allowlisted CLI probes and model configuration."""

    def __init__(self, hermes_home: Path | None = None, binary: str | Path | None = None, *,
                 snapshot_ttl: float = SNAPSHOT_TTL, version_ttl: float = VERSION_CACHE_SECONDS,
                 socket_timeout: float = SOCKET_TIMEOUT, command_timeout: float = COMMAND_TIMEOUT,
                 output_limit: int = MAX_COMMAND_OUTPUT, model_ttl: float = MODEL_CACHE_SECONDS,
                 model_command_timeout: float = MODEL_COMMAND_TIMEOUT,
                 auto_refresh_models: bool = True):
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
        self._cached = Snapshot(False, frozenset(), {})
        self._checked = float("-inf")
        self._gateway_info = None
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
                      require_result_protocol: bool = True) -> dict | None:
        payload = json.dumps({"protocol": CONTROL_PROTOCOL, "id": 1, "verb": verb},
                             separators=(",", ":")).encode("utf-8") + b"\n"
        deadline = time.monotonic() + self.socket_timeout
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self.socket_timeout)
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
            return None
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
            "session_model": "Unavailable",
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
        active_work = self._send_control(endpoint, "active-work", require_result_protocol=False)
        info["session_model"] = self._live_session_model(active_work)
        info["state"] = info["state"] or "running"
        label = _GATEWAY_LABELS.get(info["state"].lower())
        if label is None:
            label = info["state"][:1].upper() + info["state"][1:]
        info["label"] = label
        return info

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
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, shell=False, close_fds=True)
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
            if self._model_loading:
                return
            if (self._model_binary == binary and self._model_loaded
                    and now - self._model_checked < self.model_ttl):
                return
        self._start_model_refresh(binary)

    def _model_worker(self, binary: str) -> None:
        results = {}
        results_lock = threading.Lock()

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

    # ── adapter contract ─────────────────────────────────────────────────

    def _discover(self, now: float) -> Snapshot:
        binary = self._resolve_binary()
        gateway = self._query_gateway()
        self._gateway_info = gateway
        if self.auto_refresh_models and binary is not None:
            self._maybe_start_model_refresh(now, binary)
        model_values = self._model_display_values(binary)
        if gateway is not None:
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
                "hermes_session_model": gateway["session_model"],
                **model_values,
            }
            enabled = {CONTROL_ACTION}
            if binary:
                enabled.update((VERSION_ACTION, MODELS_ACTION))
            return Snapshot(True, frozenset(enabled), values,
                            f"Connected — gateway {gateway['label'].lower()}",
                            notice=self._notice)
        if binary:
            version = self._cli_version(now, binary)
            values = {
                "hermes_version": version or "Unavailable",
                "hermes_profile": "Unavailable",
                "hermes_gateway": "Stopped",
                "hermes_active_agents": "Unavailable",
                "hermes_session_model": "Unavailable",
                **model_values,
            }
            return Snapshot(True, frozenset({CONTROL_ACTION, VERSION_ACTION, MODELS_ACTION}), values,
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
