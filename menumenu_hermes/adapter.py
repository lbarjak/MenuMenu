"""Hermes Agent adapter. Read-only control-socket discovery and allowlisted CLI probes.

The adapter never starts the gateway, never mints session tickets and never uses
WebSocket RPC. The gateway socket contributes only the read-only ``identify`` and
``status`` verbs; the CLI contributes only the fixed ``--version`` probe listed in
``commands.json``.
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
import time

from menumenu.adapter import Action, Catalog, Result, Snapshot, StateField
from menumenu_hermes.taxonomy import HERMES_TAXONOMY

ADAPTER_ID = "hermes"
CONTROL_PROTOCOL = 1
MAX_SOCKET_RESPONSE = 65536
MAX_POINTER_BYTES = 1024
SOCKET_TIMEOUT = 0.3
COMMAND_TIMEOUT = 2.0
MAX_COMMAND_OUTPUT = 65536
SNAPSHOT_TTL = 1.0
VERSION_CACHE_SECONDS = 300.0
MAX_MESSAGE = 160

CONTROL_ACTION = "hermes.refreshStatus"
VERSION_ACTION = "hermes.checkVersion"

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
    for item in items:
        action_id = item["id"]
        if action_id in argv_by_id:
            raise ValueError("Duplicate Hermes action id in commands.json.")
        transport = item.get("transport")
        argv = item.get("argv", [])
        if not isinstance(argv, list) or not all(isinstance(arg, str) and arg for arg in argv):
            raise ValueError(f"Invalid fixed argv for Hermes action {action_id}.")
        if transport == "cli":
            if not argv:
                raise ValueError(f"CLI action {action_id} needs a fixed argv.")
            argv_by_id[action_id] = tuple(argv)
        elif transport == "control":
            if argv:
                raise ValueError(f"Control action {action_id} cannot carry argv.")
            argv_by_id[action_id] = None
        else:
            raise ValueError(f"Unknown transport for Hermes action {action_id}.")
        actions.append(Action(action_id, item["label"], category=tuple(item["category"]),
                              note=item.get("note", ""),
                              related_actions=tuple(item.get("related_actions", ()))))
    if (argv_by_id.get(VERSION_ACTION) != ("--version",)
            or argv_by_id.get(CONTROL_ACTION) is not None
            or set(argv_by_id) != {CONTROL_ACTION, VERSION_ACTION}):
        raise ValueError("Hermes command manifest does not match the allowlisted adapter actions.")
    return tuple(actions), argv_by_id


ACTIONS, ACTION_ARGV = _load_manifest()
ACTION_IDS = frozenset(ACTION_ARGV)
STATE_FIELDS = (
    StateField("hermes_version", "Hermes version"),
    StateField("hermes_profile", "Profile"),
    StateField("hermes_gateway", "Gateway status"),
    StateField("hermes_active_agents", "Active agents"),
)


class HermesAdapter:
    """Expose read-only Hermes state and allowlisted CLI probes to MenuMenu."""

    def __init__(self, hermes_home: Path | None = None, binary: str | Path | None = None, *,
                 snapshot_ttl: float = SNAPSHOT_TTL, version_ttl: float = VERSION_CACHE_SECONDS,
                 socket_timeout: float = SOCKET_TIMEOUT, command_timeout: float = COMMAND_TIMEOUT,
                 output_limit: int = MAX_COMMAND_OUTPUT):
        self.hermes_home = Path(hermes_home) if hermes_home is not None else None
        self.binary = str(binary) if binary is not None else None
        self.snapshot_ttl = max(0.0, float(snapshot_ttl))
        self.version_ttl = max(0.0, float(version_ttl))
        self.socket_timeout = max(0.01, float(socket_timeout))
        self.command_timeout = max(0.01, float(command_timeout))
        self.output_limit = max(1, int(output_limit))
        self._cached = Snapshot(False, frozenset(), {})
        self._checked = float("-inf")
        self._gateway_info = None
        self._version = None
        self._version_binary = None
        self._version_checked = float("-inf")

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

    def _send_control(self, endpoint: Path, verb: str) -> dict | None:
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
        return self._validated_response(response)

    @staticmethod
    def _validated_response(response) -> dict | None:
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
        if type(result.get("protocol")) is not int or result["protocol"] != CONTROL_PROTOCOL:
            return None
        return result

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

    # ── allowlisted CLI probe ────────────────────────────────────────────

    def _run_version_check(self, binary: str) -> str | None:
        try:
            code, stdout = self._run_bounded([binary, *ACTION_ARGV[VERSION_ACTION]],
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

    def _run_bounded(self, argv: list[str], timeout: float, limit: int) -> tuple[int, bytes]:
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
            return process.returncode, stdout
        stdout_pipe, stderr_pipe = process.stdout, process.stderr
        if stdout_pipe is None or stderr_pipe is None:  # PIPE guarantees both; satisfies type checkers.
            process.kill()
            process.wait()
            raise OSError("Hermes CLI pipes are unavailable.")
        selector = selectors.DefaultSelector()
        output = bytearray()
        try:
            for stream in (stdout_pipe, stderr_pipe):
                os.set_blocking(stream.fileno(), False)
                selector.register(stream, selectors.EVENT_READ, stream is process.stdout)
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
                    if key.data:
                        output.extend(chunk)
            remaining = max(0.01, deadline - time.monotonic())
            try:
                code = process.wait(timeout=remaining)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError("Hermes CLI timed out.") from exc
            return code, bytes(output)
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

    # ── adapter contract ─────────────────────────────────────────────────

    def _discover(self, now: float) -> Snapshot:
        binary = self._resolve_binary()
        gateway = self._query_gateway()
        self._gateway_info = gateway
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
            }
            enabled = {CONTROL_ACTION}
            if binary:
                enabled.add(VERSION_ACTION)
            return Snapshot(True, frozenset(enabled), values,
                            f"Connected — gateway {gateway['label'].lower()}")
        if binary:
            version = self._cli_version(now, binary)
            values = {
                "hermes_version": version or "Unavailable",
                "hermes_profile": "Unavailable",
                "hermes_gateway": "Stopped",
                "hermes_active_agents": "Unavailable",
            }
            return Snapshot(True, frozenset({CONTROL_ACTION, VERSION_ACTION}), values,
                            "Hermes CLI available — gateway offline")
        return Snapshot(False, frozenset(), {}, None)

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
        version = self._run_version_check(binary)
        self._remember_version(version, binary, time.monotonic())
        self._checked = float("-inf")
        if version is None:
            return Result(False, "Hermes version check failed.")
        return Result(True, _message(f"Hermes {version}"))
