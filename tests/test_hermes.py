"""Hermes adapter tests with a fake CLI executable and a fake gateway control socket."""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest

from menumenu.adapter import Application
from menumenu.model import Control, Group, Panel
from menumenu.runtime import Runtime
from menumenu.taxonomy import default_taxonomy
from menumenu_hermes.adapter import (ACTIONS, ACTION_ARGV, ACTION_IDS, CONTROL_ACTION,
                                     SNAPSHOT_TTL, STATE_FIELDS, VERSION_ACTION,
                                     HermesAdapter)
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
            result = IDENTIFY if verb == "identify" else STATUS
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


class HermesCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "hermes-home"
        self.home.mkdir(mode=0o700)
        self.missing_binary = self.root / "missing" / "hermes"

    def test_catalog_and_taxonomy_stay_available_without_hermes(self):
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
        catalog = adapter.catalog()
        self.assertEqual(catalog.adapter_id, "hermes")
        self.assertEqual(len(ACTIONS), 2)
        self.assertEqual({action.id for action in catalog.actions},
                         {CONTROL_ACTION, VERSION_ACTION})
        self.assertTrue(all(action.category for action in catalog.actions))
        self.assertEqual([field.id for field in catalog.state_fields],
                         ["hermes_version", "hermes_profile", "hermes_gateway",
                          "hermes_active_agents"])
        taxonomy = default_taxonomy(catalog)
        self.assertEqual(len(taxonomy.categories), 3)
        self.assertEqual(len(taxonomy.placements), 4)
        self.assertEqual({p.action_id for p in taxonomy.placements}, set(ACTION_IDS))
        for action_id in ACTION_IDS:
            self.assertEqual(len(taxonomy.placements_for(action_id)), 2)
        self.assertEqual(taxonomy.path("hermes-gateway"), ("Gateway",))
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
        self.assertEqual(ACTION_ARGV, {CONTROL_ACTION: None, VERSION_ACTION: ("--version",)})
        self.assertEqual(SNAPSHOT_TTL, 1.0)
        self.assertEqual(len(STATE_FIELDS), 4)

    def test_runtime_binding_disables_unknown_and_disconnected_actions(self):
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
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
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0)
        snapshot = adapter.snapshot()
        self.assertTrue(snapshot.connected)
        self.assertEqual(snapshot.enabled, frozenset({VERSION_ACTION, CONTROL_ACTION}))
        self.assertEqual(snapshot.connection_label, "Hermes CLI available — gateway offline")
        self.assertEqual(snapshot.values, {
            "hermes_version": "9.9.9", "hermes_profile": "Unavailable",
            "hermes_gateway": "Stopped", "hermes_active_agents": "Unavailable",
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
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, version_ttl=300)
        first = adapter.snapshot()
        second = adapter.snapshot()
        self.assertEqual(first.values["hermes_version"], "9.9.1")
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
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0, version_ttl=300)
        self.assertEqual(adapter.snapshot().values["hermes_version"], "Unavailable")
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
                                command_timeout=0.25)
        started = time.monotonic()
        snapshot = adapter.snapshot()
        elapsed = time.monotonic() - started
        self.assertTrue(snapshot.connected)
        self.assertEqual(snapshot.values["hermes_version"], "Unavailable")
        self.assertLess(elapsed, 1.5)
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
                                command_timeout=1.0, output_limit=1024)
        snapshot = adapter.snapshot()
        self.assertTrue(snapshot.connected)
        self.assertEqual(snapshot.values["hermes_version"], "Unavailable")
        result = adapter.invoke(VERSION_ACTION)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, "Hermes version check failed.")

    def test_binary_disappearing_disables_cli_action(self):
        binary = self.fake_version()
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0)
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
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.enabled, frozenset({CONTROL_ACTION}))
            self.assertEqual(snapshot.connection_label, "Connected — gateway running")
            self.assertEqual(snapshot.values, {
                "hermes_version": "1.2.3", "hermes_profile": "test",
                "hermes_gateway": "Running", "hermes_active_agents": "2",
            })
            self.assertEqual(gateway.verbs, ["identify", "status"])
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
            adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=0)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.enabled, frozenset({CONTROL_ACTION, VERSION_ACTION}))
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
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
            snapshot = adapter.snapshot()
            self.assertEqual(snapshot.values["hermes_gateway"], "Draining")
            self.assertEqual(snapshot.values["hermes_active_agents"], "0")
            self.assertEqual(snapshot.connection_label, "Connected — gateway draining")
            self.assertEqual(adapter.invoke(CONTROL_ACTION).message, "Gateway draining — profile test.")
            self.assertEqual(gateway.verbs[:2], ["identify", "status"])
        with FakeGateway(self.home, {"status": b"bad\n"}) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.values["hermes_gateway"], "Running")
            self.assertEqual(snapshot.values["hermes_active_agents"], "Unavailable")
            self.assertEqual(gateway.verbs, ["identify", "status"])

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
                    adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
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
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.values["hermes_active_agents"], "Unavailable")
            self.assertEqual(snapshot.values["hermes_version"], "1.2.3")

    def test_untrusted_socket_and_home_permissions_are_ignored(self):
        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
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
        adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
        self.assertFalse(adapter.snapshot().connected)

    def test_private_pointer_file_fallback(self):
        runtime_dir = self.home / "run"
        runtime_dir.mkdir(mode=0o700)
        runtime_dir.chmod(0o700)
        with FakeGateway(runtime_dir) as gateway:
            pointer = self.home / "gateway.sock.path"
            pointer.write_text(str(gateway.path) + "\n", encoding="utf-8")
            pointer.chmod(0o600)
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=0)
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
            adapter = HermesAdapter(self.home, binary=self.missing_binary, snapshot_ttl=5)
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
        adapter = HermesAdapter(self.home, binary=binary, snapshot_ttl=5)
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
                                socket_timeout=0.2)
        started = time.monotonic()
        snapshot = adapter.snapshot()
        elapsed = time.monotonic() - started
        self.assertFalse(snapshot.connected)
        self.assertLess(elapsed, 1.5)
        for connection in accepted:
            connection.close()


@unittest.skipIf(tk is None, "Tkinter is unavailable")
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

    def test_catalog_indicators_and_personal_panel_reuse(self):
        from menumenu.storage import save_panel

        with FakeGateway(self.home) as gateway:
            adapter = HermesAdapter(self.home, binary=self.dir / "missing" / "hermes",
                                    snapshot_ttl=0)
            vscode = VSCodeAdapter(self.dir / "runtime")
            window = PanelWindow(self.root, self.dir / "panel.json",
                                 self.dir / "preferences.json",
                                 applications=(
                                     Application("Visual Studio Code", vscode),
                                     Application("Hermes Agent", adapter),
                                 ))
            self.root.update_idletasks()
            self.assertEqual(set(window.applications), {"simulator", "vscode", "hermes"})
            window.open_catalog("hermes")
            nodes = window.catalog_nodes["hermes"]
            self.assertIn("category:hermes-status", nodes)
            self.assertIn("category:hermes-gateway", nodes)
            self.assertIn("placement:p-check-version-status", nodes)
            self.assertEqual([control.binding for control in nodes["indicators"][1]],
                             ["hermes_version", "hermes_profile", "hermes_gateway",
                              "hermes_active_agents"])
            window.open_catalog_node("category:hermes-status", "hermes")
            key = window.workspace.active
            panel, widgets = window.catalog_views[key]
            self.assertEqual([control.binding for control in panel.groups[0].controls],
                             [VERSION_ACTION, CONTROL_ACTION])
            window.refresh()
            self.assertEqual(window.catalog_status[key][1].cget("text"),
                             "Connected — gateway running")
            self.assertTrue(widgets["p-check-version-status"].instate(["disabled"]))
            self.assertFalse(widgets["p-refresh-status-status"].instate(["disabled"]))
            getattr(widgets["p-refresh-status-status"], "invoke")()
            self.assertEqual(window.status.get(), "Gateway running — profile test.")
            self.assertTrue(any(verb == "status" for verb in gateway.verbs))

            personal = Panel("Hermes status", "hermes", 1, (
                Group("status", "Status", (
                    Control("version", "Hermes version", "indicator", "hermes_version"),
                    Control("agents", "Active agents", "indicator", "hermes_active_agents"),
                    Control("refresh", "Refresh gateway status", "action", CONTROL_ACTION),
                )),
            )).validated()
            target = self.dir / "hermes-personal.json"
            save_panel(target, personal)
            personal_key = window.open_panel(target)
            window.refresh()
            view = window.personal_views[personal_key]
            self.assertEqual(view.widgets["version"].cget("text"), "1.2.3")
            self.assertEqual(view.widgets["agents"].cget("text"), "2")
            self.assertFalse(view.widgets["refresh"].instate(["disabled"]))
            self.assertEqual(view.connection.cget("text"), "Connected — gateway running")
            window.invoke("refresh", personal_key)
            self.assertEqual(window.status.get(), "Gateway running — profile test.")


if __name__ == "__main__":
    unittest.main()
