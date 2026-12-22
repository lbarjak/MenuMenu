"""Non-blocking adapter status refresh regression tests."""

from pathlib import Path
import os
import tempfile
import threading
import time
import unittest

from menumenu.adapter import Action, Application, Catalog, Result, Snapshot, StateField
from menumenu.model import Control, Group, Panel
from menumenu.status import StatusMonitor
from menumenu.storage import save_panel

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None


class StatusMonitorTests(unittest.TestCase):
    def test_duplicate_requests_coalesce_and_single_probe_runs(self):
        class CountingAdapter:
            def __init__(self):
                self.calls = 0
                self.active = 0
                self.max_active = 0
                self.lock = threading.Lock()

            def catalog(self):
                return Catalog("counting", (), ())

            def snapshot(self):
                with self.lock:
                    self.calls += 1
                    self.active += 1
                    self.max_active = max(self.max_active, self.active)
                time.sleep(0.03)
                with self.lock:
                    self.active -= 1
                return Snapshot(True, frozenset(), {})

            def invoke(self, action_id):
                return Result(False, "unused")

        adapter = CountingAdapter()
        monitor = StatusMonitor()
        monitor.register("counting", adapter)
        self.addCleanup(monitor.stop)
        for _ in range(12):
            monitor.request("counting")
        deadline = time.monotonic() + 2.0
        while not monitor.has_results() and time.monotonic() < deadline:
            time.sleep(0.002)
        self.assertTrue(monitor.has_results())
        self.assertEqual(adapter.calls, 1)
        self.assertEqual(adapter.max_active, 1)
        results = monitor.drain()
        self.assertFalse(monitor.busy())
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].version, monitor.version("counting"))
        self.assertIsNotNone(results[0].snapshot)

    def test_slow_adapter_does_not_delay_independent_adapter(self):
        class SlowAdapter:
            def __init__(self):
                self.started = threading.Event()
                self.release = threading.Event()

            def catalog(self):
                return Catalog("slow", (), ())

            def snapshot(self):
                self.started.set()
                self.release.wait(2.0)
                return Snapshot(True, frozenset(), {"value": "slow"})

            def invoke(self, action_id):
                return Result(False, "unused")

        class FastAdapter:
            def catalog(self):
                return Catalog("fast", (), ())

            def snapshot(self):
                return Snapshot(True, frozenset(), {"value": "fast"})

            def invoke(self, action_id):
                return Result(False, "unused")

        slow, fast = SlowAdapter(), FastAdapter()
        monitor = StatusMonitor()
        monitor.register("slow", slow)
        monitor.register("fast", fast)
        self.addCleanup(monitor.stop)
        self.addCleanup(slow.release.set)
        monitor.request()
        self.assertTrue(slow.started.wait(1.0))
        results = []
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            results.extend(monitor.drain())
            if any(result.adapter_id == "fast" for result in results):
                break
            time.sleep(0.002)
        fast_results = [result for result in results if result.adapter_id == "fast"]
        self.assertEqual(len(fast_results), 1)
        fast_snapshot = fast_results[0].snapshot
        self.assertIsNotNone(fast_snapshot)
        assert fast_snapshot is not None
        self.assertEqual(fast_snapshot.values["value"], "fast")
        self.assertFalse(any(result.adapter_id == "slow" for result in results))
        self.assertTrue(monitor.busy())
        slow.release.set()
        deadline = time.monotonic() + 1.0
        slow_results = []
        while time.monotonic() < deadline and not slow_results:
            slow_results = [result for result in monitor.drain() if result.adapter_id == "slow"]
            time.sleep(0.002)
        self.assertEqual(len(slow_results), 1)
        slow_snapshot = slow_results[0].snapshot
        self.assertIsNotNone(slow_snapshot)
        assert slow_snapshot is not None
        self.assertEqual(slow_snapshot.values["value"], "slow")

    def test_worker_survives_adapter_errors_and_stop_is_clean(self):
        class FlakyAdapter:
            def __init__(self):
                self.fail = True

            def catalog(self):
                return Catalog("flaky", (), ())

            def snapshot(self):
                if self.fail:
                    raise TimeoutError("simulated endpoint timeout")
                return Snapshot(True, frozenset(), {"value": "ok"})

            def invoke(self, action_id):
                return Result(False, "unused")

        adapter = FlakyAdapter()
        monitor = StatusMonitor()
        monitor.register("flaky", adapter)
        monitor.request("flaky")
        deadline = time.monotonic() + 2.0
        result = None
        while time.monotonic() < deadline and result is None:
            for item in monitor.drain():
                result = item
            time.sleep(0.002)
        self.assertIsNotNone(result)
        assert result is not None
        self.assertIsNotNone(result.error)
        self.assertIsNone(result.snapshot)
        adapter.fail = False
        monitor.request("flaky")
        deadline = time.monotonic() + 2.0
        result = None
        while time.monotonic() < deadline and result is None:
            for item in monitor.drain():
                result = item
            time.sleep(0.002)
        self.assertIsNotNone(result)
        assert result is not None
        self.assertIsNone(result.error)
        self.assertIsNotNone(result.snapshot)
        assert result.snapshot is not None
        self.assertEqual(result.snapshot.values["value"], "ok")
        self.assertTrue(monitor.stop(2.0))
        self.assertFalse(any(thread.name == "menumenu-status-flaky"
                             for thread in threading.enumerate()))


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class PanelStatusIntegrationTests(unittest.TestCase):
    def setUp(self):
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

    def make_panel(self, adapter_id):
        panel = Panel("Status panel", adapter_id, 1, (
            Group("g", "Group", (
                Control("go", "Go", "action", "go"),
                Control("phase", "Phase", "indicator", "phase"),
            )),
        )).validated()
        path = self.dir / f"{adapter_id}-panel.json"
        save_panel(path, panel)
        return path

    def open_window(self, adapter, adapter_id):
        path = self.make_panel(adapter_id)
        window = PanelWindow(self.root, path, self.dir / f"{adapter_id}-prefs.json",
                             applications=(Application("Scripted", adapter),))
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()
        return window

    def test_refresh_uses_cached_snapshot_off_main_thread(self):
        class CountingAdapter:
            def __init__(self):
                self.calls = []
                self.lock = threading.Lock()

            def catalog(self):
                return Catalog("counting", (Action("go", "Go"),),
                               (StateField("phase", "Phase"),))

            def snapshot(self):
                with self.lock:
                    self.calls.append((threading.current_thread().name,
                                       threading.current_thread() is threading.main_thread()))
                return Snapshot(True, frozenset({"go"}), {"phase": "Ready"})

            def invoke(self, action_id):
                return Result(True, "Done")

        adapter = CountingAdapter()
        window = self.open_window(adapter, "counting")
        baseline = len(adapter.calls)
        for _ in range(10):
            window.refresh()
        self.assertEqual(len(adapter.calls), baseline)
        self.assertTrue(all(not on_main for _, on_main in adapter.calls))
        self.assertEqual(window.widgets["phase"].cget("text"), "Ready")

    def test_slow_probe_does_not_block_tk_heartbeat_and_recovers(self):
        class DelayAdapter:
            def __init__(self, delay=0.25):
                self.delay = delay
                self.phase = "Recovered"

            def catalog(self):
                return Catalog("delay", (Action("go", "Go"),),
                               (StateField("phase", "Phase"),))

            def snapshot(self):
                time.sleep(self.delay)
                return Snapshot(True, frozenset({"go"}), {"phase": self.phase})

            def invoke(self, action_id):
                return Result(True, "Done")

        adapter = DelayAdapter(0.25)
        window = self.open_window(adapter, "delay")
        self.assertEqual(window.widgets["phase"].cget("text"), "Recovered")
        samples = []
        next_time = time.monotonic() + 0.01
        running = True

        def beat():
            nonlocal next_time
            if not running:
                return
            now = time.monotonic()
            samples.append(max(0.0, (now - next_time) * 1000.0))
            next_time += 0.02
            if now - next_time > 0.02:
                next_time = now + 0.02
            self.root.after(10, beat)

        self.root.after(10, beat)
        adapter.delay = 0.30
        adapter.phase = "Recovered again"
        window.request_status_refresh("delay")
        start = time.monotonic()
        while time.monotonic() - start < 0.12:
            self.root.update()
            time.sleep(0.002)
        running = False
        self.assertTrue(samples)
        self.assertLess(max(samples), 150.0)
        self.assertTrue(window.wait_for_status())
        self.assertEqual(window.widgets["phase"].cget("text"), "Recovered again")

    def test_stale_probe_result_is_discarded_after_invalidation(self):
        class StagedAdapter:
            def __init__(self):
                self.mode = "ready"
                self.started = threading.Event()
                self.release = threading.Event()

            def catalog(self):
                return Catalog("staged", (Action("go", "Go"),),
                               (StateField("phase", "Phase"),))

            def snapshot(self):
                if self.mode == "slow":
                    self.started.set()
                    self.release.wait(2.0)
                    return Snapshot(True, frozenset({"go"}), {"phase": "Old"},
                                    notice="Stale notice")
                if self.mode == "fresh":
                    return Snapshot(True, frozenset({"go"}), {"phase": "Fresh"})
                return Snapshot(True, frozenset({"go"}), {"phase": "Ready"})

        adapter = StagedAdapter()
        window = self.open_window(adapter, "staged")
        history = []
        original_apply = window._apply_status_probe

        def recording_apply(result):
            applied = original_apply(result)
            phase = result.snapshot.values.get("phase") if result.snapshot else None
            history.append((result.version, phase, applied))
            return applied

        window._apply_status_probe = recording_apply
        adapter.mode = "slow"
        window.request_status_refresh("staged")
        deadline = time.monotonic() + 1.0
        while not adapter.started.is_set() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.002)
        self.assertTrue(adapter.started.is_set())
        adapter.mode = "fresh"
        window.request_status_refresh("staged", invalidate=True)
        adapter.release.set()
        self.assertTrue(window.wait_for_status())
        self.assertEqual(window.snapshots["staged"].values["phase"], "Fresh")
        self.assertEqual(window.widgets["phase"].cget("text"), "Fresh")
        self.assertTrue(all(not applied or phase != "Old" for _, phase, applied in history))

    def test_action_result_preserved_while_stale_probe_finishes(self):
        class ActionAdapter:
            def __init__(self):
                self.mode = "ready"
                self.started = threading.Event()
                self.release = threading.Event()
                self.invoked = []

            def catalog(self):
                return Catalog("actionstatus", (Action("go", "Go"),),
                               (StateField("phase", "Phase"),))

            def snapshot(self):
                if self.mode == "slow":
                    self.started.set()
                    self.release.wait(2.0)
                    return Snapshot(True, frozenset({"go"}), {"phase": "Old"},
                                    notice="Stale notice")
                return Snapshot(True, frozenset({"go"}), {"phase": "Fresh"})

            def invoke(self, action_id):
                self.invoked.append(action_id)
                return Result(True, "Action complete.")

        adapter = ActionAdapter()
        window = self.open_window(adapter, "actionstatus")
        adapter.mode = "slow"
        window.request_status_refresh("actionstatus")
        deadline = time.monotonic() + 1.0
        while not adapter.started.is_set() and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.002)
        self.assertTrue(adapter.started.is_set())
        window.invoke("go")
        self.assertTrue(window.wait_for_commands())
        self.assertEqual(window.status.get(), "Action complete.")
        adapter.mode = "fresh"
        adapter.release.set()
        self.assertTrue(window.wait_for_status())
        self.assertEqual(adapter.invoked, ["go"])
        self.assertEqual(window.status.get(), "Action complete.")
        self.assertEqual(window.widgets["phase"].cget("text"), "Fresh")

    def test_unavailable_errors_and_recovery_preserve_safe_state(self):
        class RecoveryAdapter:
            def __init__(self):
                self.mode = "ready"

            def catalog(self):
                return Catalog("recovery", (Action("go", "Go"),),
                               (StateField("phase", "Phase"),))

            def snapshot(self):
                if self.mode == "raise":
                    raise TimeoutError("endpoint unavailable")
                if self.mode == "disconnected":
                    return Snapshot(False, frozenset(), {})
                if self.mode == "connected":
                    return Snapshot(True, frozenset({"go"}), {"phase": "Back"})
                return Snapshot(True, frozenset({"go"}), {"phase": "Ready"})

        adapter = RecoveryAdapter()
        window = self.open_window(adapter, "recovery")
        adapter.mode = "raise"
        window.request_status_refresh("recovery")
        self.assertTrue(window.wait_for_status())
        self.assertEqual(window.widgets["phase"].cget("text"), "Ready")
        adapter.mode = "disconnected"
        window.request_status_refresh("recovery")
        self.assertTrue(window.wait_for_status())
        self.assertEqual(window.widgets["phase"].cget("text"), "Unavailable")
        self.assertTrue(window.widgets["go"].instate(["disabled"]))
        adapter.mode = "connected"
        window.request_status_refresh("recovery")
        self.assertTrue(window.wait_for_status())
        self.assertEqual(window.widgets["phase"].cget("text"), "Back")
        self.assertFalse(window.widgets["go"].instate(["disabled"]))

    def test_tab_close_resize_skin_and_repeated_cycles_with_slow_probe(self):
        class SlowAdapter:
            def __init__(self):
                self.delay = 0.03

            def catalog(self):
                return Catalog("slowpanel", (Action("go", "Go"),),
                               (StateField("phase", "Phase"),))

            def snapshot(self):
                time.sleep(self.delay)
                return Snapshot(True, frozenset({"go"}), {"phase": "Ready"})

        adapter = SlowAdapter()
        window = self.open_window(adapter, "slowpanel")
        fd_before = len(list(Path("/proc/self/fd").iterdir()))
        worker_names = {t.name for t in threading.enumerate() if t.name.startswith("menumenu-status-")}
        for index in range(12):
            if "panel" not in window.personal_views:
                window.open_personal_panel()
            window.request_status_refresh("slowpanel")
            self.root.geometry("730x650" if index % 2 else "1000x800")
            self.root.update()
            window.skin_id.set("light" if index % 2 else "dark")
            window.change_skin()
            window.workspace.close("panel")
            self.root.update_idletasks()
        window.workspace.close("panel")
        self.assertTrue(window.wait_for_status())
        self.assertIn("panel", window.personal_documents)
        self.assertEqual(window.widgets, {})
        fd_after = len(list(Path("/proc/self/fd").iterdir()))
        self.assertLessEqual(fd_after, fd_before + 2)
        self.assertEqual({t.name for t in threading.enumerate() if t.name.startswith("menumenu-status-")},
                         worker_names)
        self.assertLessEqual(len(worker_names), 2)

    def test_shutdown_stops_status_workers_cleanly(self):
        class SlowShutdownAdapter:
            def catalog(self):
                return Catalog("shutdown", (), ())

            def snapshot(self):
                time.sleep(0.15)
                return Snapshot(False, frozenset(), {})

            def invoke(self, action_id):
                return Result(False, "unused")

        assert tk is not None
        root = tk.Tk()

        def cleanup_root():
            try:
                root.destroy()
            except Exception:
                pass
        self.addCleanup(cleanup_root)
        adapter = SlowShutdownAdapter()
        path = self.make_panel("shutdown")
        window = PanelWindow(root, path, self.dir / "shutdown-prefs.json",
                             applications=(Application("Shutdown", adapter),))
        window.request_status_refresh()
        started = time.monotonic()
        root.destroy()
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 1.5)
        self.assertFalse(any(thread.name.startswith("menumenu-status-shutdown")
                             for thread in threading.enumerate()))
