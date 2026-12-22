"""RELEASE-0.3.0-C audit regression tests (privacy, config integrity, lifecycle)."""

from pathlib import Path
import gc
import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from menumenu.adapter import Action, Application, Catalog, FormField, FormSpec, Result, Snapshot
from menumenu.model import Control, Group, Panel
from menumenu.storage import (MAX_PREFERENCES_BYTES, load_skin_id, load_tab_mode,
                              save_panel, save_skin_id, save_tab_mode)
from menumenu_hermes.adapter import HermesAdapter, _read_profile_model, _safe_cli_text

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None


class PrivacyAuditTests(unittest.TestCase):
    def test_redaction_covers_token_shapes_and_labelled_parameters(self):
        cases = [
            ("access_token=" + "SYNTHETICACCESS123456", "SYNTHETICACCESS123456"),
            ("refresh_token=" + "SYNTHETICREFRESH987654", "SYNTHETICREFRESH987654"),
            ("Authorization: Basic " + "QVdTRUNSRVRTVEJBU0lD", "QVdTRUNSRVRTVEJBU0lD"),
            ("github " + "ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
             "ghp_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"),
            ("aws " + "AKIA" + "ABCDEFGHIJKLMNOP", "AKIA" + "ABCDEFGHIJKLMNOP"),
            ("slack " + "xoxb-" + "synthetic-token-12345", "xoxb-" + "synthetic-token-12345"),
            ("google " + "AIza" + "SyABCDEFGHIJKLMNOPQRSTUVWXYZ012345",
             "AIza" + "SyABCDEFGHIJKLMNOPQRSTUVWXYZ012345"),
            ("telegram https://api.telegram.org/bot123456:" + "ABCdefGHIjkl", "ABCdefGHIjkl"),
            ("discord https://discord.com/api/webhooks/123456/" + "abcdefghijklmnop",
             "abcdefghijklmnop"),
            ("slackhook https://hooks.slack.com/services/" + "T000/B000/XXXXXXXXXXXXXXXX",
             "T000/B000/XXXXXXXXXXXXXXXX"),
            ("jwt " + "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiIxMjM0In0" + ".signature123",
             "eyJhbGciOiJIUzI1NiJ9"),
        ]
        for text, secret in cases:
            with self.subTest(text=text):
                cleaned = _safe_cli_text(text, 500)
                self.assertIsNotNone(cleaned)
                self.assertNotIn(secret, cleaned)
                self.assertIn("[redacted]", cleaned)

    def test_profile_model_reader_ignores_nested_yaml_values(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home / "config.yaml").write_text(
                "model:\n"
                "  default: top/model\n"
                "  provider: topprov\n"
                "  routing:\n"
                "    default: nested/secret\n"
                "    provider: nested-provider\n",
                encoding="utf-8")
            self.assertEqual(_read_profile_model(home), ("top/model", "topprov"))
            (home / "config.yaml").write_text(
                "model:\n"
                "  routing:\n"
                "    default: nested/secret\n"
                "    provider: nested-provider\n",
                encoding="utf-8")
            self.assertEqual(_read_profile_model(home), ("Not set", "Not set"))
            (home / "config.yaml").write_text(
                "model:\n"
                "    nested: value\n"
                "  default: irregular/line\n",
                encoding="utf-8")
            self.assertEqual(_read_profile_model(home), ("Unavailable", "Unavailable"))


class ConfigIntegrityAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.prefs = Path(self.temp.name) / "preferences.json"

    def test_concurrent_preferences_saves_do_not_lose_updates(self):
        import menumenu.storage as storage
        original = storage._load_preferences_for_update
        first_started = threading.Event()
        release = threading.Event()
        calls = []
        call_lock = threading.Lock()

        def delayed(path):
            with call_lock:
                calls.append(path)
                first = len(calls) == 1
            if first:
                first_started.set()
                self.assertTrue(release.wait(2.0))
            return original(path)

        errors = []

        def writer(function):
            try:
                function()
            except Exception as exc:
                errors.append(exc)

        with patch.object(storage, "_load_preferences_for_update", side_effect=delayed):
            first = threading.Thread(target=writer,
                                     args=(lambda: storage.save_skin_id(self.prefs, "light"),))
            second = threading.Thread(target=writer,
                                      args=(lambda: storage.save_tab_mode(self.prefs, "scroll"),))
            first.start()
            self.assertTrue(first_started.wait(2.0))
            second.start()
            time.sleep(0.05)
            release.set()
            first.join(2.0)
            second.join(2.0)
        self.assertEqual(errors, [])
        self.assertEqual(load_skin_id(self.prefs), "light")
        self.assertEqual(load_tab_mode(self.prefs), "scroll")

    def test_malformed_or_oversized_preferences_are_not_silently_replaced(self):
        import menumenu.storage as storage
        self.prefs.write_text("{bad json", encoding="utf-8")
        with self.assertRaises(ValueError):
            storage.save_skin_id(self.prefs, "light")
        self.assertEqual(self.prefs.read_text(encoding="utf-8"), "{bad json")
        oversized = {"blob": "x" * (MAX_PREFERENCES_BYTES + 1)}
        self.prefs.write_text(json.dumps(oversized), encoding="utf-8")
        original = self.prefs.read_bytes()
        with self.assertRaises(ValueError):
            storage.save_tab_mode(self.prefs, "scroll")
        self.assertEqual(self.prefs.read_bytes(), original)
        # A valid file near the limit is also protected from an oversized save.
        near_limit = {"blob": "x" * (MAX_PREFERENCES_BYTES - 32)}
        self.prefs.write_text(json.dumps(near_limit), encoding="utf-8")
        with self.assertRaises(ValueError):
            storage.save_skin_id(self.prefs, "light")


class AdapterLifecycleAuditTests(unittest.TestCase):
    def test_shutdown_joins_adapter_background_workers(self):
        class WorkerAdapter:
            def __init__(self):
                self.release = threading.Event()
                self.started = threading.Event()
                self.wait_called = False
                self.thread = threading.Thread(target=self.run, daemon=True)

            def run(self):
                self.started.set()
                self.release.wait(2.0)

            def catalog(self):
                return Catalog("lifecycle", (Action("go", "Go"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {})

            def invoke(self, action_id):
                return Result(True, "ok")

            def wait_for_background_workers(self, timeout=5.0):
                self.wait_called = True
                self.thread.join(timeout)
                return not self.thread.is_alive()

        assert tk is not None
        root = tk.Tk()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(root.destroy)
        adapter = WorkerAdapter()
        window = PanelWindow(root, Path(temp.name) / "panel.json",
                             Path(temp.name) / "prefs.json",
                             applications=(Application("Worker", adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        adapter.thread.start()
        self.assertTrue(adapter.started.wait(2.0))
        threading.Timer(0.1, adapter.release.set).start()
        started = time.monotonic()
        window.shutdown()
        elapsed = time.monotonic() - started
        self.assertTrue(adapter.wait_called)
        self.assertFalse(adapter.thread.is_alive())
        self.assertGreaterEqual(elapsed, 0.05)
        self.assertLess(elapsed, 2.0)

    def test_form_confirmation_text_is_honored_before_execution(self):
        assert tk is not None
        root = tk.Tk()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(root.destroy)

        class FormAdapter:
            def __init__(self):
                self.invoked = []

            def catalog(self):
                return Catalog("formaudit", (
                    Action("formaudit.new", "Launch session...", kind="form",
                           confirm_text="Launch this session in a new terminal?"),
                ), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"formaudit.new"}), {})

            def invoke(self, action_id):
                return Result(False, "unused")

            def form_spec(self, action_id):
                return FormSpec("Launch", (FormField("name", "Name", "text", required=True),),
                                submit_label="Launch")

            def invoke_form(self, action_id, values):
                self.invoked.append((action_id, dict(values)))
                return Result(True, "Launched.")

        adapter = FormAdapter()
        panel = Panel("Form panel", "formaudit", 1, (
            Group("g", "Form", (Control("form", "Launch", "action", "formaudit.new"),)),
        )).validated()
        panel_path = Path(temp.name) / "form-panel.json"
        save_panel(panel_path, panel)
        window = PanelWindow(root, panel_path, Path(temp.name) / "form-prefs.json",
                             applications=(Application("Form audit", adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()
        with patch("menumenu.ui.show_form_dialog", return_value={"name": "Demo"}), \
             patch("menumenu.ui.messagebox.askokcancel", return_value=False) as confirm:
            window.invoke("form")
            self.assertTrue(window.wait_for_commands())
            self.assertTrue(confirm.called)
            self.assertEqual(adapter.invoked, [])
            self.assertEqual(window.status.get(), "Change cancelled.")
        with patch("menumenu.ui.show_form_dialog", return_value={"name": "Demo"}), \
             patch("menumenu.ui.messagebox.askokcancel", return_value=True) as confirm:
            window.invoke("form")
            self.assertTrue(window.wait_for_commands())
            self.assertTrue(confirm.called)
            self.assertEqual(adapter.invoked, [("formaudit.new", {"name": "Demo"})])
            self.assertEqual(window.status.get(), "Launched.")


class AdapterIsolationAuditTests(unittest.TestCase):
    def test_same_action_ids_and_unavailable_adapter_are_isolated(self):
        from menumenu.runtime import Runtime
        from menumenu.model import Panel

        class Isolated:
            def __init__(self, adapter_id, label):
                self.adapter_id = adapter_id
                self.label = label
                self.invoked = []

            def catalog(self):
                return Catalog(self.adapter_id, (Action("start", "Start"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"start"}), {"state": self.label})

            def invoke(self, action_id):
                self.invoked.append(action_id)
                return Result(True, self.label)

        first, second = Isolated("first", "A"), Isolated("second", "B")
        first_panel = Panel("First", "first", 1, (
            Group("g", "G", (Control("start", "Start", "action", "start"),)),
        )).validated()
        second_panel = Panel("Second", "second", 1, (
            Group("g", "G", (Control("start", "Start", "action", "start"),)),
        )).validated()
        runtime_first, runtime_second = Runtime(first), Runtime(second)
        snapshot_first = first.snapshot()
        snapshot_second = second.snapshot()
        self.assertTrue(runtime_first.display_from_snapshot(first_panel, snapshot_first)["start"].enabled)
        self.assertTrue(runtime_second.display_from_snapshot(second_panel, snapshot_second)["start"].enabled)
        mismatch = runtime_second.display_from_snapshot(first_panel, snapshot_second)["start"]
        self.assertFalse(mismatch.enabled)
        self.assertEqual(mismatch.reason, "Adapter mismatch")
        result = runtime_first.invoke(first_panel, "start", snapshot_first)
        self.assertTrue(result.ok)
        self.assertEqual(first.invoked, ["start"])
        self.assertEqual(second.invoked, [])
        refused = runtime_second.invoke(first_panel, "start", snapshot_second)
        self.assertFalse(refused.ok)
        self.assertEqual(refused.message, "Adapter mismatch")
        unavailable = runtime_second.display_from_snapshot(
            second_panel, Snapshot(False, frozenset(), {}))["start"]
        self.assertFalse(unavailable.enabled)
        self.assertEqual(second.invoked, [])


class AdapterLockAuditTests(unittest.TestCase):
    def test_hermes_snapshot_and_command_cache_updates_are_serialized(self):
        with tempfile.TemporaryDirectory(dir=Path.home() / ".cache") as directory:
            home = Path(directory)
            os.chmod(home, 0o700)
            adapter = HermesAdapter(home, binary=home / "missing", snapshot_ttl=0,
                                    auto_refresh_models=False,
                                    auto_refresh_activity=False,
                                    auto_refresh_usage=False,
                                    auto_refresh_jobs=False,
                                    auto_refresh_profiles=False,
                                    auto_refresh_skills=False,
                                    auto_refresh_tools=False,
                                    auto_refresh_mcp=False,
                                    auto_refresh_sessions=False)
            entered = threading.Event()
            release = threading.Event()
            calls = []

            def slow_discover(now):
                calls.append(now)
                if len(calls) == 1:
                    entered.set()
                    self.assertTrue(release.wait(2.0))
                return Snapshot(True, frozenset(), {"step": str(len(calls))})

            adapter._discover = slow_discover
            snapshot_result = []
            snapshot_thread = threading.Thread(
                target=lambda: snapshot_result.append(adapter.snapshot()), daemon=True)
            snapshot_thread.start()
            self.assertTrue(entered.wait(2.0))
            invoke_result = []
            invoke_thread = threading.Thread(
                target=lambda: invoke_result.append(adapter.invoke("hermes.refreshStatus")),
                daemon=True)
            invoke_thread.start()
            time.sleep(0.05)
            self.assertEqual(calls, [calls[0]])
            self.assertEqual(invoke_result, [])
            release.set()
            snapshot_thread.join(2.0)
            invoke_thread.join(2.0)
            self.assertEqual(len(calls), 2)
            self.assertEqual(len(snapshot_result), 1)
            self.assertEqual(len(invoke_result), 1)


class ModelStartupAuditTests(unittest.TestCase):
    def test_thread_start_failure_clears_running_state(self):
        from tests.test_hermes import HermesSelectionTests, wait_for_apply
        case = HermesSelectionTests("test_choices_use_local_inventory_current_config_and_scope_detail")
        case.setUp()
        self.addCleanup(lambda: case.doCleanups())
        adapter = HermesAdapter(case.home, binary=case.binary, snapshot_ttl=0,
                                auto_refresh_models=False,
                                auto_refresh_activity=False,
                                auto_refresh_usage=False,
                                auto_refresh_jobs=False,
                                auto_refresh_profiles=False,
                                auto_refresh_skills=False,
                                auto_refresh_tools=False,
                                auto_refresh_mcp=False,
                                auto_refresh_sessions=False)
        self.addCleanup(adapter.wait_for_background_workers)
        with patch("threading.Thread.start", side_effect=RuntimeError("cannot start")):
            result = adapter.invoke_choice("hermes.chooseDefaultModel",
                                           case.choice_id("openrouter", "new/model"))
        self.assertFalse(result.ok)
        self.assertIn("could not be started", result.message)
        self.assertFalse(adapter._apply_running)
        self.assertIsNone(adapter._apply_thread)
        result = adapter.invoke_choice("hermes.chooseDefaultModel",
                                       case.choice_id("openrouter", "new/model"))
        self.assertTrue(result.ok)
        wait_for_apply(adapter)
        self.assertEqual(case.read_state()["default"], "new/model")
