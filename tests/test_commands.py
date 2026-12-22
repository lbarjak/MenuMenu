"""Bounded, non-blocking external command execution regression tests."""

from pathlib import Path
import gc
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from menumenu.adapter import Action, Application, Catalog, Choice, Result, Snapshot, StateField
from menumenu.commands import CommandExecutor
from menumenu.model import Control, Group, Panel
from menumenu.storage import save_panel

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None


class CommandExecutorTests(unittest.TestCase):
    def test_bounded_queue_order_duplicate_and_no_retry_after_failure(self):
        executor = CommandExecutor(max_outstanding=3)
        executor.register("test")
        release = threading.Event()
        calls = []

        def blocking():
            calls.append("first")
            release.wait(2.0)
            return Result(True, "first done")

        def numbered(label):
            def run():
                calls.append(label)
                return Result(True, f"{label} done")
            return run

        self.assertEqual(executor.submit("test", "scope", "one", blocking), "ok")
        self.assertEqual(executor.submit("test", "scope", "one", blocking), "duplicate")
        self.assertEqual(executor.submit("test", "scope", "two", numbered("two")), "ok")
        self.assertEqual(executor.submit("test", "scope", "three", numbered("three")), "ok")
        self.assertEqual(executor.submit("test", "scope", "four", numbered("four")), "full")
        release.set()
        outcomes = []
        deadline = time.monotonic() + 2.0
        while len(outcomes) < 3 and time.monotonic() < deadline:
            outcomes.extend(executor.drain())
            time.sleep(0.002)
        self.assertEqual([outcome.control_id for outcome in outcomes],
                         ["one", "two", "three"])
        self.assertEqual(calls, ["first", "two", "three"])
        self.assertFalse(executor.busy())
        command_threads = [thread for thread in threading.enumerate()
                           if thread.name == "menumenu-command-test"]
        self.assertEqual(len(command_threads), 1)

        failed_calls = []

        def failing():
            failed_calls.append("failure")
            raise RuntimeError("injected failure")

        self.assertEqual(executor.submit("test", "scope", "fail", failing, "Failed once only."), "ok")
        outcomes = []
        deadline = time.monotonic() + 2.0
        while not outcomes and time.monotonic() < deadline:
            outcomes.extend(executor.drain())
            time.sleep(0.002)
        self.assertEqual(len(outcomes), 1)
        self.assertFalse(outcomes[0].result.ok)
        self.assertEqual(outcomes[0].result.message, "Failed once only.")
        time.sleep(0.05)
        self.assertEqual(failed_calls, ["failure"])
        self.assertTrue(executor.stop(2.0))
        self.assertFalse(any(thread.name == "menumenu-command-test"
                             for thread in threading.enumerate()))


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class CommandUiTests(unittest.TestCase):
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
        self.dir = Path(self.temp.name)

    def make_window(self, adapter, controls=("go",), binding="go"):
        adapter_id = adapter.catalog().adapter_id
        panel = Panel("Command panel", adapter_id, 1, (
            Group("g", "Commands", tuple(
                Control(control_id, f"Run {control_id}", "action", binding)
                for control_id in controls)),
        )).validated()
        path = self.dir / f"{adapter_id}-panel.json"
        save_panel(path, panel)
        window = PanelWindow(self.root, path, self.dir / f"{adapter_id}-prefs.json",
                             applications=(Application("Command adapter", adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()
        return window

    def test_slow_ack_runs_off_tk_thread_with_feedback_and_single_execution(self):
        class SlowAckAdapter:
            def __init__(self):
                self.calls = []
                self.delay = 0.25

            def catalog(self):
                return Catalog("slowack", (Action("go", "Go"),), (StateField("state", "State"),))

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {"state": "Ready"})

            def invoke(self, action_id):
                self.calls.append(action_id)
                time.sleep(self.delay)
                return Result(True, "Command complete.")

        adapter = SlowAckAdapter()
        window = self.make_window(adapter)
        widget = window.widgets["go"]
        samples = []
        next_time = time.monotonic() + 0.01
        running = True
        beat_after = None

        def beat():
            nonlocal next_time, beat_after
            if not running:
                return
            now = time.monotonic()
            samples.append(max(0.0, (now - next_time) * 1000.0))
            next_time += 0.02
            if now - next_time > 0.02:
                next_time = now + 0.02
            beat_after = self.root.after(10, beat)

        beat_after = self.root.after(10, beat)
        widget.invoke()
        self.assertTrue(window.status.get().startswith("Executing"))
        self.assertTrue(widget.instate(["disabled"]))
        start = time.monotonic()
        while time.monotonic() - start < 0.12:
            self.root.update()
            time.sleep(0.002)
        running = False
        if beat_after is not None:
            self.root.after_cancel(beat_after)
        self.assertTrue(samples)
        self.assertLess(max(samples), 150.0)
        self.assertTrue(window.status.get().startswith("Executing"))
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(adapter.calls, ["go"])
        self.assertEqual(window.status.get(), "Command complete.")
        self.assertFalse(widget.instate(["disabled"]))

    def test_repeated_clicks_prevent_duplicate_execution_and_queue_is_bounded(self):
        class BlockingAdapter:
            def __init__(self):
                self.calls = []
                self.release = threading.Event()

            def catalog(self):
                return Catalog("bounded", (Action("go", "Go"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {})

            def invoke(self, action_id):
                self.calls.append(action_id)
                self.release.wait(2.0)
                return Result(True, "Done")

        adapter = BlockingAdapter()
        controls = tuple(f"go{i}" for i in range(9))
        window = self.make_window(adapter, controls)
        window.invoke("go0")
        window.invoke("go0")
        self.assertEqual(window.status.get(), "Command already in progress.")
        for index in range(1, 8):
            window.invoke(f"go{index}")
        window.invoke("go8")
        self.assertEqual(window.status.get(),
                         "Command queue is full. Wait for the current command to finish.")
        adapter.release.set()
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(len(adapter.calls), 8)
        self.assertEqual(window.status.get(), "Done")

    def test_concurrent_status_probes_keep_command_result_and_feedback(self):
        class SlowAckAdapter:
            def __init__(self):
                self.release = threading.Event()
                self.calls = []

            def catalog(self):
                return Catalog("concurrent", (Action("go", "Go"),),
                               (StateField("state", "State"),))

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {"state": "Ready"})

            def invoke(self, action_id):
                self.calls.append(action_id)
                self.release.wait(2.0)
                return Result(True, "Executed once.")

        adapter = SlowAckAdapter()
        window = self.make_window(adapter)
        window.widgets["go"].invoke()
        window.request_status_refresh("concurrent")
        self.root.update()
        self.assertTrue(window.status.get().startswith("Executing"))
        adapter.release.set()
        self.assertTrue(window.wait_for_commands())
        self.assertTrue(window.wait_for_status())
        self.assertEqual(adapter.calls, ["go"])
        self.assertEqual(window.status.get(), "Executed once.")

    def test_unavailable_failure_exception_is_not_retried(self):
        class FailingAdapter:
            def __init__(self):
                self.calls = 0

            def catalog(self):
                return Catalog("failing", (Action("go", "Go"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {})

            def invoke(self, action_id):
                self.calls += 1
                raise RuntimeError("endpoint unavailable")

        adapter = FailingAdapter()
        window = self.make_window(adapter)
        window.widgets["go"].invoke()
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(adapter.calls, 1)
        self.assertEqual(window.status.get(), "Command failed.")
        self.root.update()
        time.sleep(0.05)
        self.assertEqual(adapter.calls, 1)
        self.assertFalse(window.widgets["go"].instate(["disabled"]))

    def test_tab_closure_while_command_runs_and_clean_shutdown(self):
        class BlockingAdapter:
            def __init__(self):
                self.release = threading.Event()
                self.calls = 0

            def catalog(self):
                return Catalog("close", (Action("go", "Go"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {})

            def invoke(self, action_id):
                self.calls += 1
                self.release.wait(2.0)
                return Result(True, "Finished after close.")

        adapter = BlockingAdapter()
        window = self.make_window(adapter)
        window.widgets["go"].invoke()
        self.assertTrue(window.status.get().startswith("Executing"))
        window.workspace.close("panel")
        self.assertNotIn("panel", window.workspace.tabs)
        self.assertEqual(window.widgets, {})
        adapter.release.set()
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(adapter.calls, 1)
        self.assertEqual(window.status.get(), "Finished after close.")

    def test_shutdown_joins_inflight_command_worker(self):
        assert tk is not None
        class SlowAdapter:
            def catalog(self):
                return Catalog("shutdowncmd", (Action("go", "Go"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"go"}), {})

            def invoke(self, action_id):
                time.sleep(0.15)
                return Result(True, "Done")

        adapter = SlowAdapter()
        root = tk.Tk()
        panel = Panel("Shutdown panel", "shutdowncmd", 1, (
            Group("g", "Commands", (Control("go", "Go", "action", "go"),)),
        )).validated()
        path = self.dir / "shutdown-panel.json"
        save_panel(path, panel)
        window = PanelWindow(root, path, self.dir / "shutdown-prefs.json",
                             applications=(Application("Shutdown", adapter),))
        self.addCleanup(window.shutdown)
        try:
            self.assertTrue(window.wait_for_status())
            window.open_personal_panel()
            window.widgets["go"].invoke()
            started = time.monotonic()
            root.destroy()
            elapsed = time.monotonic() - started
            self.assertLess(elapsed, 1.5)
            self.assertFalse(any(thread.name.startswith("menumenu-command-shutdowncmd")
                                 for thread in threading.enumerate()))
        finally:
            try:
                root.destroy()
            except Exception:
                pass

    def test_choice_dialog_confirmation_preserved_and_execution_is_background(self):
        class ChoiceAdapter:
            def __init__(self):
                self.release = threading.Event()
                self.invoked = []

            def catalog(self):
                return Catalog("asyncchoice", (
                    Action("choose", "Choose...", kind="choice"),), ())

            def snapshot(self):
                return Snapshot(True, frozenset({"choose"}), {})

            def choices(self, action_id):
                return (Choice("p1", "Model A", "Detail", "prov"),)

            def invoke(self, action_id):
                return Result(False, "unused")

            def invoke_choice(self, action_id, choice_id):
                self.invoked.append((action_id, choice_id))
                self.release.wait(2.0)
                return Result(True, f"Chosen {choice_id}")

        adapter = ChoiceAdapter()
        window = self.make_window(adapter, binding="choose")
        selected = Choice("p1", "Model A", "Detail", "prov")
        with patch("menumenu.ui.show_choice_dialog", return_value=selected), \
             patch("menumenu.ui.messagebox.askokcancel", return_value=True) as confirm:
            window.invoke("go")
        self.assertTrue(confirm.called)
        self.assertTrue(window.status.get().startswith("Executing"))
        adapter.release.set()
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(adapter.invoked, [("choose", "p1")])
        self.assertEqual(window.status.get(), "Chosen p1")
