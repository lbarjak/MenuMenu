"""Target-identity regression tests for VS Code bridge snapshots and invocation."""

from pathlib import Path
import gc
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from menumenu.adapter import Application, Snapshot
from menumenu.model import Control, Group, Panel
from menumenu.storage import save_panel
from menumenu_vscode.adapter import VSCodeAdapter

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None

EXPLORER = "workbench.view.explorer"
CHANGED = "VS Code bridge unavailable or changed. Refresh and try again."


class FakeEndpoints:
    def __init__(self, directory: Path):
        self.a = directory / "a.sock"
        self.b = directory / "b.sock"
        self.a.write_text("a")
        self.b.write_text("b")
        self.endpoints = [self.a]
        self.invocations = []
        self.status_calls = []
        self.block_endpoint = None
        self.probe_started = threading.Event()
        self.probe_release = threading.Event()

    def request(self, endpoint, payload, timeout):
        if endpoint not in self.endpoints:
            raise OSError("endpoint disappeared")
        if payload.get("op") == "status":
            self.status_calls.append(endpoint)
            if endpoint == self.block_endpoint:
                self.probe_started.set()
                if not self.probe_release.wait(2.0):
                    raise TimeoutError("simulated slow probe")
            return {"version": 1, "ok": True, "enabled": [EXPLORER], "bridge_state": "active"}
        if payload.get("op") == "invoke":
            self.invocations.append((endpoint, payload.get("id")))
            return {"version": 1, "ok": True, "message": "Executed"}
        raise ValueError("unexpected request")


class VSCodeTargetIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.fixture = FakeEndpoints(self.directory)
        self.adapter = VSCodeAdapter(self.directory / "runtime")
        self.patcher_endpoints = patch.object(
            self.adapter, "_endpoints", side_effect=lambda: list(self.fixture.endpoints))
        self.patcher_request = patch.object(self.adapter, "_request", side_effect=self.fixture.request)
        self.patcher_endpoints.start()
        self.patcher_request.start()
        self.addCleanup(self.patcher_endpoints.stop)
        self.addCleanup(self.patcher_request.stop)

    def test_equal_visible_snapshots_from_different_targets_compare_different(self):
        snapshot_a = self.adapter.snapshot()
        self.assertTrue(snapshot_a.connected)
        self.assertEqual(self.adapter._endpoint, self.fixture.a)
        self.assertIsNotNone(snapshot_a.target_identity)
        self.fixture.endpoints = [self.fixture.b]
        self.adapter._checked = float("-inf")
        snapshot_b = self.adapter.snapshot()
        self.assertTrue(snapshot_b.connected)
        self.assertEqual(self.adapter._endpoint, self.fixture.b)
        self.assertIsNotNone(snapshot_b.target_identity)
        self.assertEqual(snapshot_a.connected, snapshot_b.connected)
        self.assertEqual(snapshot_a.enabled, snapshot_b.enabled)
        self.assertEqual(snapshot_a.values, snapshot_b.values)
        self.assertEqual(snapshot_a.connection_label, snapshot_b.connection_label)
        self.assertNotEqual(snapshot_a.target_identity, snapshot_b.target_identity)
        self.assertNotEqual(snapshot_a, snapshot_b)

    def test_stale_snapshot_rejects_changed_target_and_never_reaches_b(self):
        snapshot_a = self.adapter.snapshot()
        self.assertEqual(self.adapter._endpoint, self.fixture.a)
        self.fixture.endpoints = [self.fixture.b]
        self.adapter._checked = float("-inf")
        snapshot_b = self.adapter.snapshot()
        self.assertEqual(self.adapter._endpoint, self.fixture.b)
        self.assertNotEqual(snapshot_a.target_identity, snapshot_b.target_identity)
        result = self.adapter.invoke_bound(EXPLORER, snapshot_a)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, CHANGED)
        self.assertEqual(self.fixture.invocations, [])

    def test_ambiguous_and_unavailable_targets_reject_stale_snapshot(self):
        snapshot_a = self.adapter.snapshot()
        self.fixture.endpoints = [self.fixture.a, self.fixture.b]
        result = self.adapter.invoke_bound(EXPLORER, snapshot_a)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, CHANGED)
        self.assertEqual(self.fixture.invocations, [])

        self.fixture.endpoints = []
        result = self.adapter.invoke_bound(EXPLORER, snapshot_a)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, CHANGED)
        self.assertEqual(self.fixture.invocations, [])

    def test_same_path_replacement_has_new_identity_and_rejects_old_snapshot(self):
        snapshot_a = self.adapter.snapshot()
        self.fixture.a.unlink()
        self.fixture.a.write_text("replacement")
        self.adapter._checked = float("-inf")
        snapshot_replacement = self.adapter.snapshot()
        self.assertTrue(snapshot_replacement.connected)
        self.assertNotEqual(snapshot_a.target_identity, snapshot_replacement.target_identity)
        self.assertNotEqual(snapshot_a, snapshot_replacement)
        result = self.adapter.invoke_bound(EXPLORER, snapshot_a)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, CHANGED)
        self.assertEqual(self.fixture.invocations, [])

    def test_direct_invoke_uses_cached_target_and_rejects_changed_window(self):
        self.adapter.snapshot()
        self.fixture.endpoints = [self.fixture.b]
        result = self.adapter.invoke(EXPLORER)
        self.assertFalse(result.ok)
        self.assertEqual(result.message, CHANGED)
        self.assertEqual(self.fixture.invocations, [])
        self.adapter._checked = float("-inf")
        self.adapter.snapshot()
        result = self.adapter.invoke(EXPLORER)
        self.assertTrue(result.ok)
        self.assertEqual(self.fixture.invocations, [(self.fixture.b, EXPLORER)])


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class VSCodeTargetIdentityUiTests(unittest.TestCase):
    def setUp(self):
        assert tk is not None
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            if os.environ.get("MENUMENU_REQUIRE_DISPLAY") == "1":
                self.fail(f"A display is required: {exc}")
            self.skipTest(f"No graphical display: {exc}")
        self.addCleanup(gc.collect)
        self.addCleanup(self.root.destroy)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.fixture = FakeEndpoints(self.directory)
        self.adapter = VSCodeAdapter(self.directory / "runtime")
        panel = Panel("VS Code panel", "vscode", 1, (
            Group("g", "Actions", (
                Control("explorer", "Explorer", "action", EXPLORER),
            )),
        )).validated()
        self.panel_path = self.directory / "vscode-panel.json"
        save_panel(self.panel_path, panel)

    def open_window(self):
        window = PanelWindow(self.root, self.panel_path, self.directory / "prefs.json",
                             applications=(Application("Visual Studio Code", self.adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()
        return window

    def test_ui_race_before_reconciliation_rejects_stale_snapshot(self):
        with patch.object(self.adapter, "_endpoints", side_effect=lambda: list(self.fixture.endpoints)), \
             patch.object(self.adapter, "_request", side_effect=self.fixture.request):
            window = self.open_window()
            snapshot_a = window.snapshots["vscode"]
            self.assertTrue(snapshot_a.connected)
            self.assertFalse(window.widgets["explorer"].instate(["disabled"]))
            self.fixture.endpoints = [self.fixture.b]
            self.adapter._checked = float("-inf")
            window.request_status_refresh("vscode")
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                if (self.adapter._endpoint == self.fixture.b
                        and window.status_monitor.has_results()):
                    break
                time.sleep(0.002)
            self.assertEqual(self.adapter._endpoint, self.fixture.b)
            self.assertTrue(window.status_monitor.has_results())
            self.assertEqual(window.snapshots["vscode"].target_identity,
                             snapshot_a.target_identity)
            window.invoke("explorer")
            refresh_count = 0
            original_refresh = window.refresh

            def counting_refresh():
                nonlocal refresh_count
                refresh_count += 1
                original_refresh()

            window.refresh = counting_refresh
            self.assertTrue(window.wait_for_commands())
            self.assertFalse(self.fixture.invocations)
            self.assertEqual(window.status.get(), CHANGED)
            if window.snapshots["vscode"].target_identity == snapshot_a.target_identity:
                self.assertTrue(window.wait_for_status())
            self.assertGreaterEqual(refresh_count, 1)
            snapshot_b = window.snapshots["vscode"]
            self.assertTrue(snapshot_b.connected)
            self.assertEqual(snapshot_b.enabled, snapshot_a.enabled)
            self.assertEqual(snapshot_b.connection_label, snapshot_a.connection_label)
            self.assertNotEqual(snapshot_b.target_identity, snapshot_a.target_identity)
            self.assertEqual(self.fixture.invocations, [])

    def test_in_flight_background_probe_does_not_redirect_command_to_b(self):
        with patch.object(self.adapter, "_endpoints", side_effect=lambda: list(self.fixture.endpoints)), \
             patch.object(self.adapter, "_request", side_effect=self.fixture.request):
            window = self.open_window()
            snapshot_a = window.snapshots["vscode"]
            self.assertEqual(snapshot_a.target_identity[:len(str(self.fixture.a))],
                             str(self.fixture.a))
            self.fixture.endpoints = [self.fixture.b]
            self.fixture.block_endpoint = self.fixture.b
            self.adapter._checked = float("-inf")
            window.request_status_refresh("vscode")
            self.assertTrue(self.fixture.probe_started.wait(2.0))

            def release_probe():
                time.sleep(0.05)
                self.fixture.probe_release.set()

            releaser = threading.Thread(target=release_probe, daemon=True)
            releaser.start()
            started = time.monotonic()
            result = window.perform_invoke(window.panel, "explorer")
            elapsed = time.monotonic() - started
            releaser.join(2.0)
            self.assertFalse(result.ok)
            self.assertEqual(result.message, CHANGED)
            self.assertGreaterEqual(elapsed, 0.03)
            self.assertEqual(self.fixture.invocations, [])
            self.assertTrue(window.wait_for_status())
            self.assertEqual(window.snapshots["vscode"].target_identity,
                             self.adapter._cached.target_identity)
            self.assertNotEqual(window.snapshots["vscode"].target_identity,
                                snapshot_a.target_identity)
            self.assertEqual(self.fixture.invocations, [])

    def test_queued_command_revalidates_target_before_execution_off_tk_thread(self):
        with patch.object(self.adapter, "_endpoints", side_effect=lambda: list(self.fixture.endpoints)), \
             patch.object(self.adapter, "_request", side_effect=self.fixture.request):
            window = self.open_window()
            lock = self.adapter._lock
            lock.acquire()
            try:
                self.fixture.endpoints = [self.fixture.b]
                window.invoke("explorer")
                self.assertTrue(window.status.get().startswith("Executing"))
                tick = time.monotonic()
                worst = 0.0
                for _ in range(50):
                    self.root.update()
                    time.sleep(0.002)
                    now = time.monotonic()
                    worst = max(worst, (now - tick) * 1000.0)
                    tick = now
                self.assertLess(worst, 150.0)
            finally:
                lock.release()
            self.assertTrue(window.wait_for_commands())
            self.assertEqual(self.fixture.invocations, [])
            self.assertEqual(window.status.get(), CHANGED)
            self.assertTrue(window.wait_for_status())

    def test_in_flight_probe_waits_in_worker_not_on_tk_thread(self):
        with patch.object(self.adapter, "_endpoints", side_effect=lambda: list(self.fixture.endpoints)), \
             patch.object(self.adapter, "_request", side_effect=self.fixture.request):
            window = self.open_window()
            self.fixture.endpoints = [self.fixture.b]
            self.fixture.block_endpoint = self.fixture.b
            self.adapter._checked = float("-inf")
            window.request_status_refresh("vscode")
            self.assertTrue(self.fixture.probe_started.wait(2.0))
            window.invoke("explorer")
            tick = time.monotonic()
            worst = 0.0
            for _ in range(50):
                self.root.update()
                time.sleep(0.002)
                now = time.monotonic()
                worst = max(worst, (now - tick) * 1000.0)
                tick = now
            self.assertLess(worst, 150.0)
            self.assertTrue(window.status.get().startswith("Executing"))
            self.fixture.probe_release.set()
            self.assertTrue(window.wait_for_commands())
            self.assertEqual(self.fixture.invocations, [])
            self.assertEqual(window.status.get(), CHANGED)
            self.assertTrue(window.wait_for_status())
