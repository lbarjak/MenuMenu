"""VS Code adapter. The bridge accepts only the commands in its own catalog."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import stat
import threading
import time

from menumenu.adapter import Action, Catalog, Result, Snapshot
from menumenu_vscode.taxonomy import VSCODE_TAXONOMY

VERSION = 1
MAX_RESPONSE = 65536
COMMANDS = tuple(Action(item["id"], item["label"], category=tuple(item["category"]),
                        note=item.get("note", ""), related_actions=tuple(item.get("related_actions", ())))
                 for item in json.loads((Path(__file__).parent / "extension" / "commands.json").read_text()))
COMMAND_IDS = frozenset(action.id for action in COMMANDS)


def private_path(path: Path, kind) -> bool:
    try:
        info = path.lstat()
        return kind(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077
    except OSError:
        return False


class VSCodeAdapter:
    """Discover a local lifecycle listener; never guess between windows."""

    def __init__(self, runtime_dir: Path | None = None):
        configured = os.environ.get("XDG_RUNTIME_DIR")
        self.directory = runtime_dir if runtime_dir is not None else Path(configured) if configured else None
        self._cached = Snapshot(False, frozenset(), {})
        self._checked = float("-inf")
        self._endpoint = None
        self._lock = threading.RLock()

    def catalog(self) -> Catalog:
        return Catalog("vscode", COMMANDS, (), taxonomy=VSCODE_TAXONOMY)

    def _request(self, endpoint: Path, payload: dict, timeout: float) -> dict:
        # Limit total elapsed time, not just each individual socket read.
        deadline = time.monotonic() + timeout
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(endpoint))
            client.sendall(json.dumps({"version": VERSION, **payload}).encode() + b"\n")
            data = bytearray()
            while b"\n" not in data:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Bridge response timed out.")
                client.settimeout(remaining)
                chunk = client.recv(4096)
                if not chunk or len(data) + len(chunk) > MAX_RESPONSE:
                    raise ValueError("Incomplete or oversized bridge response.")
                data.extend(chunk)
        line, _, _ = data.partition(b"\n")
        response = json.loads(line)
        if (not isinstance(response, dict) or type(response.get("version")) is not int
                or response["version"] != VERSION or type(response.get("ok")) is not bool):
            raise ValueError("Unsupported bridge response.")
        return response

    @staticmethod
    def _target_identity(endpoint: Path) -> str:
        """Stable identity for one concrete bridge endpoint/window."""
        try:
            info = endpoint.lstat()
        except OSError:
            return str(endpoint)
        return f"{endpoint}|{info.st_dev}:{info.st_ino}:{info.st_ctime_ns}"

    def _endpoints(self):
        if self.directory is None or not private_path(self.directory, stat.S_ISDIR):
            return
        for directory in sorted(self.directory.glob("menumenu-vscode-*")):
            endpoint = directory / "bridge.sock"
            if private_path(directory, stat.S_ISDIR) and private_path(endpoint, stat.S_ISSOCK):
                yield endpoint

    def _discover(self):
        available = []
        # Do not block the UI probing an unbounded number of stale sockets.
        endpoints = list(self._endpoints())
        if len(endpoints) > 8:
            return None, Snapshot(False, frozenset(), {})
        for endpoint in endpoints:
            try:
                response = self._request(endpoint, {"op": "status"}, 0.12)
                enabled = response.get("enabled")
                if response["ok"] and isinstance(enabled, list) and all(isinstance(i, str) for i in enabled):
                    bridge_state = response.get("bridge_state")
                    label = {
                        "ready": "Bridge ready — start required",
                        "reloading": "Reloading VS Code...",
                    }.get(bridge_state) if isinstance(bridge_state, str) else None
                    if bridge_state == "active" and response.get("preparing_providers") is True:
                        label = "Connected — preparing SSH providers..."
                    if "bridge_state" not in response:
                        # A version-1 legacy bridge can execute its original
                        # commands but cannot reload or start itself remotely.
                        label = "Connected — older bridge; reload the VS Code window manually"
                    available.append((endpoint, Snapshot(
                        True, COMMAND_IDS.intersection(enabled), {}, label,
                        target_identity=self._target_identity(endpoint))))
            except (OSError, ValueError):
                continue
        if len(available) == 1:
            return available[0]
        return None, Snapshot(False, frozenset(), {})

    def snapshot(self) -> Snapshot:
        with self._lock:
            if time.monotonic() - self._checked >= 0.5:
                self._endpoint, self._cached = self._discover()
                self._checked = time.monotonic()
            return self._cached

    def invoke_bound(self, action_id: str, snapshot: Snapshot) -> Result:
        """Execute only if the freshly discovered target is the authorized one."""
        if action_id not in COMMAND_IDS:
            return Result(False, "Unknown VS Code action.")
        if not snapshot.connected or not snapshot.target_identity:
            return Result(False, "VS Code bridge unavailable or changed. Refresh and try again.")
        with self._lock:
            endpoint, state = self._discover()
            target_identity = self._target_identity(endpoint) if endpoint is not None else None
            if (endpoint is None or target_identity != snapshot.target_identity
                    or action_id not in snapshot.enabled or action_id not in state.enabled):
                self._checked = float("-inf")
                return Result(False, "VS Code bridge unavailable or changed. Refresh and try again.")
            try:
                reply = self._request(endpoint, {"op": "invoke", "id": action_id}, 1.5)
                message = reply.get("message")
                if not isinstance(message, str):
                    raise ValueError("Invalid bridge response.")
                return Result(reply["ok"], message)
            except (OSError, ValueError):
                return Result(False, "No command acknowledgement. Check VS Code before trying again.")
            finally:
                self._checked = float("-inf")

    def invoke(self, action_id: str) -> Result:
        with self._lock:
            snapshot = self._cached
        return self.invoke_bound(action_id, snapshot)
