"""Exercise the actual Python/Node bridge with a stand-in for the VS Code API."""

from pathlib import Path
import select
import errno
import os
import socket
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from menumenu.adapter import Action
from menumenu_vscode.adapter import VSCodeAdapter, COMMANDS

EXPLORER = "workbench.view.explorer"
SETTINGS = "workbench.action.openSettings"
TOGGLE_PANEL = "workbench.action.togglePanel"
START_BRIDGE = "menumenu.startBridge"
SSH_LOG = "opensshremotes.showLog"
SSH_CONNECT = "opensshremotes.openEmptyWindow"
SSH_EXCLUDED = frozenset({
    "opensshremotes.cleanDevBox", "opensshremotes.cleanRemoteServer",
    "opensshremotes.cleanCurrentRemoteServer", "opensshremotes.cleanLocalServer",
    "opensshremotes.clearAllSessionHints",
})
RELOAD_WINDOW = "workbench.action.reloadWindow"
BRIDGE = Path(__file__).resolve().parents[1] / "menumenu_vscode" / "extension" / "bridge.js"
MOCK_HOST = r"""
const {startBridge, createSession} = require(process.argv[1]);
const enabled = ["workbench.view.explorer", "workbench.action.openSettings", "workbench.action.togglePanel", "workbench.action.reloadWindow", "opensshremotes.showLog", "opensshremotes.cleanDevBox", "not.allowed"];
(async () => {
    const bridge = await startBridge({
        getCommands: async () => enabled,
        executeCommand: async id => {
            if (id === "workbench.action.openSettings") throw Error("fixture");
            console.log(id);
        }
    }, process.argv[2], createSession(process.argv[3] === "active"));
    console.log("ready");
    process.stdin.resume();
    process.stdin.on("end", () => bridge.close());
})().catch(error => { console.error(error); process.exit(1); });
"""


class CatalogTests(unittest.TestCase):
    def test_catalog_stays_available_without_bridge(self):
        with tempfile.TemporaryDirectory() as directory:
            adapter = VSCodeAdapter(Path(directory))
            self.assertEqual(adapter.catalog().adapter_id, "vscode")
            self.assertEqual(len(COMMANDS), 31)
            self.assertEqual(len({a.id for a in COMMANDS}), 31)
            self.assertTrue(all(isinstance(a, Action) and a.category for a in COMMANDS))
            self.assertFalse(adapter.snapshot().connected)
            self.assertFalse(adapter.invoke(EXPLORER).ok)

    def test_workaround_and_reload_notes(self):
        notes = {a.id: a.note for a in COMMANDS if a.note}
        self.assertEqual(set(notes), {"workbench.action.terminal.toggleTerminal", RELOAD_WINDOW})
        self.assertIn("Ctrl+J", notes["workbench.action.terminal.toggleTerminal"])
        self.assertIn("Start Bridge", notes[RELOAD_WINDOW])

    def test_terminal_toggle_note_explains_focus_and_keyboard_shortcuts_modal(self):
        note = next(a.note for a in COMMANDS if a.id == "workbench.action.terminal.toggleTerminal")
        self.assertIn("visible but unfocused", note)
        self.assertIn("focused first", note)
        self.assertIn("invoke again", note)
        self.assertIn("Keyboard Shortcuts", note)
        self.assertIn("cover the panel until closed", note)

    def test_terminal_toggle_has_panel_toggle_as_related_action(self):
        terminal, panel = [a for a in COMMANDS if a.category == ("Command Palette (Ctrl+Shift+P)", "Terminal")]
        self.assertEqual(terminal.id, "workbench.action.terminal.toggleTerminal")
        self.assertEqual(panel.id, TOGGLE_PANEL)
        self.assertEqual(terminal.related_actions, (panel.id,))
        self.assertEqual(panel.label, "Toggle Panel (Ctrl+J)")

    def test_native_commands_are_separate_from_menumenu_commands(self):
        for action in COMMANDS:
            root = action.category[0]
            expected = ("MenuMenu" if action.id.startswith("menumenu.")
                        else "Networking" if action.id.startswith(("opensshremotes.", "remote-explorer."))
                        else "Command Palette (Ctrl+Shift+P)")
            self.assertEqual(root, expected)
        reload = next(action for action in COMMANDS if action.id == RELOAD_WINDOW)
        self.assertEqual(reload.category, ("Command Palette (Ctrl+Shift+P)", "Developer"))
        self.assertEqual(reload.related_actions, (START_BRIDGE,))

    def test_ssh_allowlist_matches_curated_installed_manifest_ids(self):
        expected = {
            "opensshremotes.openWebUI",
            "opensshremotes.openEmptyWindow",
            "opensshremotes.openEmptyWindowOnCurrentHost",
            "opensshremotes.openEmptyWindowInCurrentWindow",
            "opensshremotes.openConfigFile",
            "opensshremotes.addNewSshHost",
            "opensshremotes.getHelp",
            "opensshremotes.getStarted",
            "opensshremotes.reportIssue",
            "opensshremotes.settings",
            "opensshremotes.provideFeedback",
            "opensshremotes.showLog",
            "remote-explorer.configureSsh",
        }
        ids = {action.id for action in COMMANDS}
        self.assertEqual({a.id for a in COMMANDS if a.category[:2] == ("Networking", "SSH")}, expected)
        self.assertFalse(ids & SSH_EXCLUDED)

    def test_legacy_bridge_reports_manual_reload(self):
        adapter = VSCodeAdapter()
        with patch.object(adapter, "_endpoints", return_value=[Path("/old/bridge.sock")]), \
             patch.object(adapter, "_request", return_value={
                 "version": 1, "ok": True, "enabled": [EXPLORER]
             }):
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.enabled, frozenset({EXPLORER}))
            self.assertEqual(snapshot.connection_label,
                             "Connected — older bridge; reload the VS Code window manually")

    def test_provider_preparation_status_does_not_enable_unregistered_commands(self):
        adapter = VSCodeAdapter()
        with patch.object(adapter, "_endpoints", return_value=[Path("/bridge.sock")]), \
             patch.object(adapter, "_request", return_value={
                 "version": 1, "ok": True, "enabled": [EXPLORER],
                 "bridge_state": "active", "preparing_providers": True,
             }):
            snapshot = adapter.snapshot()
            self.assertTrue(snapshot.connected)
            self.assertEqual(snapshot.enabled, frozenset({EXPLORER}))
            self.assertEqual(snapshot.connection_label, "Connected — preparing SSH providers...")

    def test_untrusted_socket_directory_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            path.chmod(0o755)
            self.assertFalse(VSCodeAdapter(path).snapshot().connected)


@unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.adapter = VSCodeAdapter(self.directory)
        # The hosted development sandbox may prohibit socket listeners.
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.bind(str(self.directory / "probe.sock"))
        except OSError as exc:
            if exc.errno in (errno.EPERM, errno.EACCES) and os.environ.get("MENUMENU_REQUIRE_IPC") != "1":
                self.skipTest(f"Unix socket binding is restricted: {exc}")
            raise

    def start(self, active=True):
        host = subprocess.Popen(["node", "-e", MOCK_HOST, str(BRIDGE), str(self.directory),
                                 "active" if active else "ready"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(self.stop, host)
        line = self.read(host)
        if line != "ready" and host.poll() is not None:
            error = host.stderr.read().decode()
            if "listen EPERM" in error and os.environ.get("MENUMENU_REQUIRE_IPC") != "1":
                self.skipTest("Node socket listener is restricted.")
            self.fail(error or "Bridge did not start")
        self.assertEqual(line, "ready")
        return host

    def read(self, host):
        self.assertTrue(select.select([host.stdout], [], [], 5)[0], "Host response timed out")
        return host.stdout.readline().decode().strip()

    def stop(self, host):
        if host.poll() is None:
            host.stdin.close()
            try:
                host.wait(timeout=5)
            except subprocess.TimeoutExpired:
                host.kill()
                host.wait()
        for stream in (host.stdin, host.stdout, host.stderr):
            if not stream.closed:
                stream.close()

    def test_real_transport_and_allowlist(self):
        host = self.start()
        state = self.adapter.snapshot()
        self.assertTrue(state.connected)
        self.assertEqual(state.enabled, frozenset({EXPLORER, SETTINGS, TOGGLE_PANEL, RELOAD_WINDOW, SSH_LOG}))
        self.assertFalse(self.adapter.invoke("not.allowed").ok)
        self.assertFalse(self.adapter.invoke(SSH_CONNECT).ok)  # Not registered by mock host.
        self.adapter.snapshot()
        self.assertTrue(self.adapter.invoke(SSH_LOG).ok)
        self.assertEqual(self.read(host), SSH_LOG)
        self.adapter.snapshot()
        self.assertTrue(self.adapter.invoke(EXPLORER).ok)
        self.assertEqual(self.read(host), EXPLORER)
        self.adapter.snapshot()
        self.assertTrue(self.adapter.invoke(TOGGLE_PANEL).ok)
        self.assertEqual(self.read(host), TOGGLE_PANEL)
        self.adapter.snapshot()
        self.assertFalse(self.adapter.invoke(SETTINGS).ok)
        endpoint = self.adapter._endpoint
        reply = self.adapter._request(endpoint, {"op": "invoke", "id": "not.allowed"}, 1)
        self.assertFalse(reply["ok"])
        for excluded in SSH_EXCLUDED:
            self.assertFalse(self.adapter._request(endpoint, {"op": "invoke", "id": excluded}, 1)["ok"])
        self.assertFalse(self.adapter._request(endpoint, {"op": "invoke", "id": SSH_CONNECT}, 1)["ok"])
        self.assertFalse(self.adapter._request(endpoint, {"op": "invoke", "id": SSH_LOG, "args": []}, 1)["ok"])
        reply = self.adapter._request(endpoint, {"op": "invoke", "id": EXPLORER, "args": []}, 1)
        self.assertFalse(reply["ok"])
        self.stop(host)
        self.assertFalse(self.adapter.snapshot().connected)

    def test_lifecycle_controls_start_and_reload_without_native_input(self):
        host = self.start(active=False)
        state = self.adapter.snapshot()
        self.assertTrue(state.connected)
        self.assertEqual(state.connection_label, "Bridge ready — start required")
        self.assertEqual(state.enabled, frozenset({START_BRIDGE}))
        self.assertFalse(self.adapter.invoke(EXPLORER).ok)
        self.adapter.snapshot()
        self.assertTrue(self.adapter.invoke(START_BRIDGE).ok)
        state = self.adapter.snapshot()
        self.assertIn(RELOAD_WINDOW, state.enabled)
        self.assertNotIn(START_BRIDGE, state.enabled)
        result = self.adapter.invoke(RELOAD_WINDOW)
        self.assertTrue(result.ok)
        self.assertIn("Reload requested", result.message)
        self.assertEqual(self.read(host), RELOAD_WINDOW)
        self.stop(host)
        # A freshly launched host advertises start only.
        self.start(active=False)
        self.assertTrue(self.adapter.snapshot().connected)
        self.assertEqual(self.adapter.snapshot().enabled, frozenset({START_BRIDGE}))

    def test_ambiguous_windows_are_not_selected(self):
        self.start()
        self.assertTrue(self.adapter.snapshot().connected)
        self.start()
        self.assertFalse(self.adapter.invoke(EXPLORER).ok)
        self.assertFalse(self.adapter.snapshot().connected)

    def test_changed_window_rejected_until_redetected(self):
        first = self.start()
        self.assertTrue(self.adapter.snapshot().connected)
        self.stop(first)
        second = self.start()
        self.assertFalse(self.adapter.invoke(EXPLORER).ok)
        self.assertTrue(self.adapter.snapshot().connected)
        self.assertTrue(self.adapter.invoke(EXPLORER).ok)
        self.assertEqual(self.read(second), EXPLORER)

@unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
class RequestTests(unittest.TestCase):
    def test_ssh_handler_registration_allowlist_and_lifecycle(self):
        script = r"""
const assert = require("node:assert/strict");
const {handleRequest, createSession} = require(process.argv[1]);
const log = "opensshremotes.showLog";
const connect = "opensshremotes.openEmptyWindow";
const excluded = ["opensshremotes.cleanDevBox", "opensshremotes.cleanRemoteServer",
    "opensshremotes.cleanCurrentRemoteServer", "opensshremotes.cleanLocalServer",
    "opensshremotes.clearAllSessionHints"];
let registered = [log, ...excluded];
const calls = [];
const session = createSession();
const api = {getCommands: async () => registered,
             executeCommand: async id => { calls.push(id); }};
const req = payload => handleRequest(api, {version: 1, ...payload}, session);
(async () => {
    assert.equal((await req({op: "invoke", id: log})).ok, false);
    await req({op: "invoke", id: "menumenu.startBridge"});
    assert.deepEqual((await req({op: "status"})).enabled, [log]);
    assert.equal((await req({op: "invoke", id: connect})).ok, false);
    for (const id of excluded) assert.equal((await req({op: "invoke", id})).ok, false);
    assert.equal((await req({op: "invoke", id: log, args: []})).ok, false);
    assert.equal((await req({op: "invoke", id: log})).ok, true);
    assert.deepEqual(calls, [log]);
    registered = excluded;
    assert.deepEqual((await req({op: "status"})).enabled, []);
    assert.equal((await req({op: "invoke", id: log})).ok, false);
    assert.deepEqual(calls, [log]);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", script, str(BRIDGE)], capture_output=True,
                                text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_known_provider_preparation_is_explicit_nonblocking_and_idempotent(self):
        script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const {handleRequest, createSession, startSession} = require(process.argv[1]);
const {prepareSSHProviders} = require(path.join(path.dirname(process.argv[1]), "providers.js"));
const ssh = "ms-vscode-remote.remote-ssh";
const explorer = "ms-vscode.remote-explorer";
const log = "opensshremotes.showLog";
const builtin = "workbench.view.explorer";
let release;
let active = false;
let attempts = 0;
const lookedUp = [];
const errors = [];
const invoked = [];
const api = {
    getCommands: async () => active ? [builtin, log] : [builtin],
    executeCommand: async id => invoked.push(id)
};
const extensions = {
    getExtension(id) {
        lookedUp.push(id);
        if (id === ssh) return {
            get isActive() { return active; },
            activate: () => { attempts++; return new Promise(resolve => {
                release = () => { active = true; resolve(); };
            }); }
        };
        if (id === explorer) return {isActive: false, activate: async () => { throw Error("fixture"); }};
        throw Error("Unexpected extension lookup");
    }
};
const session = createSession(false, () => prepareSSHProviders(extensions, (id, err) => errors.push(id)));
const req = payload => handleRequest(api, {version: 1, ...payload}, session);
(async () => {
    assert.deepEqual((await req({op: "status"})).enabled, ["menumenu.startBridge"]);
    assert.deepEqual(lookedUp, []);
    assert.equal((await req({op: "invoke", id: "menumenu.startBridge"})).ok, true);
    assert.deepEqual(lookedUp, [ssh, explorer]);
    assert.equal(attempts, 1);
    let status = await req({op: "status"});
    assert.equal(status.preparing_providers, true);
    assert.deepEqual(status.enabled, [builtin]);
    assert.equal((await req({op: "invoke", id: log})).ok, false);
    assert.equal((await req({op: "invoke", id: builtin})).ok, true);
    assert.deepEqual(invoked, [builtin]);
    startSession(session); // Same path as native Start Bridge, no duplicate activation.
    assert.equal(attempts, 1);
    session.active = false;
    const pending = session.preparing;
    release();
    await pending;
    assert.deepEqual(errors, [explorer]);
    assert.deepEqual((await req({op: "status"})).enabled, ["menumenu.startBridge"]);
    startSession(session);
    await session.preparing;
    assert.equal(attempts, 1);
    status = await req({op: "status"});
    assert.equal(status.preparing_providers, undefined);
    assert.deepEqual(status.enabled, [builtin, log]);
    assert.deepEqual(invoked, [builtin]); // Preparing providers never executes a command.
    assert.equal((await req({op: "invoke", id: log})).ok, true);
    assert.deepEqual(invoked, [builtin, log]);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", script, str(BRIDGE)], capture_output=True,
                                text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_and_already_active_ssh_providers_are_harmless(self):
        script = r"""
const assert = require("node:assert/strict");
const path = require("node:path");
const {prepareSSHProviders} = require(path.join(path.dirname(process.argv[1]), "providers.js"));
const seen = [];
const errors = [];
(async () => {
    await prepareSSHProviders({getExtension: id => {
        seen.push(id);
        return id === "ms-vscode.remote-explorer" ?
            {isActive: true, activate: () => {throw Error("already active");}} : undefined;
    }}, id => errors.push(id));
    assert.deepEqual(seen, ["ms-vscode-remote.remote-ssh", "ms-vscode.remote-explorer"]);
    assert.deepEqual(errors, []);
})().catch(error => {console.error(error); process.exitCode = 1;});
"""
        result = subprocess.run(["node", "-e", script, str(BRIDGE)], capture_output=True,
                                text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_bridge_validates_commands_and_arguments(self):
        script = r"""
const assert = require("node:assert/strict");
const {handleRequest, createSession} = require(process.argv[1]);
const calls = [];
const id = "workbench.view.explorer";
const reload = "workbench.action.reloadWindow";
const start = "menumenu.startBridge";
const session = createSession();
const api = {
    getCommands: async () => [id, reload, "not.allowed"],
    executeCommand: async command => calls.push(command)
};
(async () => {
    const request = payload => handleRequest(api, payload, session);
    assert.deepEqual(await request({version:1, op:"status"}),
                     {version:1, ok:true, enabled:[start], bridge_state:"ready"});
    assert.equal((await request({version:1, op:"invoke", id})).ok, false);
    assert.equal((await request({version:1, op:"invoke", id:reload})).ok, false);
    assert.equal((await request({version:1, op:"invoke", id:start})).ok, true);
    assert.deepEqual(await request({version:1, op:"status"}),
                     {version:1, ok:true, enabled:[id,reload], bridge_state:"active"});
    for (const request of [
        {version:2, op:"invoke", id},
        {version:1, op:"invoke", id:"not.allowed"},
        {version:1, op:"invoke", id:"workbench.action.openSettings"},
        {version:1, op:"invoke", id, args:[]},
        null
    ]) assert.equal((await handleRequest(api, request, session)).ok, false);
    assert.deepEqual(calls, []);
    assert.equal((await request({version:1, op:"invoke", id})).ok, true);
    assert.deepEqual(calls, [id]);
    const response = await request({version:1, op:"invoke", id:reload});
    assert.equal(response.ok, true);
    assert.deepEqual(calls, [id]); // acknowledgement precedes dispatch
    assert.equal((await request({version:1, op:"invoke", id:start})).ok, false);
    assert.deepEqual(await request({version:1, op:"status"}),
                     {version:1, ok:true, enabled:[], bridge_state:"reloading"});
    await response.afterReply();
    assert.deepEqual(calls, [id,reload]);
    session.active = false;
    assert.equal((await request({version:1, op:"invoke", id})).ok, false);
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", script, str(BRIDGE)], capture_output=True,
                                text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
