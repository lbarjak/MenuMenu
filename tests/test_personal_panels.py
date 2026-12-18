"""Personal panels: generic adapter binding, atomic storage, runtime and GUI flows."""

from pathlib import Path
from types import SimpleNamespace
import os
import tempfile
import unittest
from unittest.mock import patch

from menumenu.adapter import Action, Application, Catalog, Result, Snapshot, StateField
from menumenu.model import Control, DocumentError, Group, Panel
from menumenu.runtime import Runtime
from menumenu.storage import load_panel, save_panel
from menumenu_vscode.adapter import VSCodeAdapter

try:
    import tkinter as tk
    from menumenu.ui import Designer, PanelWindow
except ImportError:
    tk = None


class FakeAdapter:
    def __init__(self):
        self.calls = []
        self.enabled = True

    def catalog(self):
        return Catalog("custom", (Action("do", "Do work", category=("Test",)),),
                       (StateField("phase", "Phase"),))

    def snapshot(self):
        return Snapshot(True, frozenset({"do"}) if self.enabled else frozenset(),
                        {"phase": "Ready"}, "Connected")

    def invoke(self, action_id):
        self.calls.append(action_id)
        return Result(True, f"Ran {action_id}")


class PersonalPanelStorageRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_vscode_panel_schema_roundtrip_and_unknown_binding_survives(self):
        panel = Panel("Offline VS Code", "vscode", 2, (
            Group("g", "General", (
                Control("known", "Explorer", "action", "workbench.view.explorer"),
                Control("legacy", "Legacy action", "action", "removed.action"),
                Control("field", "Legacy field", "indicator", "removed.field"),
            )),
        )).validated()
        target = self.root / "vscode-panel.json"
        save_panel(target, panel)
        self.assertEqual([p.name for p in self.root.iterdir()], ["vscode-panel.json"])
        loaded = load_panel(target)
        self.assertEqual(loaded, panel)
        self.assertEqual(loaded.adapter_id, "vscode")
        self.assertEqual(loaded.groups[0].controls[1].binding, "removed.action")
        self.assertEqual(loaded.to_dict()["schema_version"], 1)

    def test_runtime_generic_adapter_and_offline_unknown_bindings_disabled(self):
        panel = Panel("Generic", "custom", 2, (
            Group("g", "General", (
                Control("do", "Do work", "action", "do"),
                Control("unknown", "Missing", "action", "missing"),
            )),
        )).validated()
        adapter = FakeAdapter()
        runtime = Runtime(adapter)
        states = runtime.display(panel)
        self.assertTrue(states["do"].enabled)
        self.assertFalse(states["unknown"].enabled)
        self.assertEqual(states["unknown"].reason, "Unknown action")
        self.assertTrue(runtime.invoke(panel, "do").ok)
        self.assertEqual(adapter.calls, ["do"])
        self.assertFalse(runtime.invoke(panel, "unknown").ok)
        self.assertEqual(adapter.calls, ["do"])
        adapter.enabled = False
        self.assertFalse(runtime.display(panel)["do"].enabled)
        mismatch = Runtime(VSCodeAdapter(self.root / "runtime")).display(panel)
        self.assertFalse(mismatch["do"].enabled)
        self.assertEqual(mismatch["do"].reason, "Adapter mismatch")

    def test_vscode_offline_actions_and_unknown_actions_not_invokable(self):
        adapter = VSCodeAdapter(self.root / "runtime")
        panel = Panel("Offline VS Code", "vscode", 2, (
            Group("g", "General", (
                Control("known", "Explorer", "action", "workbench.view.explorer"),
                Control("legacy", "Legacy action", "action", "removed.action"),
                Control("field", "Legacy field", "indicator", "removed.field"),
            )),
        )).validated()
        runtime = Runtime(adapter)
        states = runtime.display(panel)
        self.assertFalse(states["known"].enabled)
        self.assertEqual(states["known"].reason, "Disconnected")
        self.assertFalse(states["legacy"].enabled)
        self.assertIn(states["legacy"].reason, ("Unknown action", "Disconnected"))
        self.assertEqual(states["field"].value, "Unavailable")
        self.assertFalse(runtime.invoke(panel, "known").ok)
        self.assertFalse(runtime.invoke(panel, "legacy").ok)
        self.assertFalse(adapter.snapshot().connected)


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class PersonalPanelGuiTests(unittest.TestCase):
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
        self.application = Application("Visual Studio Code", VSCodeAdapter(self.dir / "runtime"))
        self.window = PanelWindow(self.root, self.dir / "panel.json",
                                  self.dir / "preferences.json",
                                  applications=(self.application,))
        self.root.update_idletasks()

    def test_create_via_adapter_selection_edit_save_reopen_offline_disabled(self):
        target = self.dir / "vscode-personal.json"
        with patch("menumenu.ui.ChoiceDialog") as choice:
            choice.return_value = SimpleNamespace(result="vscode")
            editor = self.window.new_panel(path=target)
        self.assertIsInstance(editor, Designer)
        self.assertEqual(editor.catalog.adapter_id, "vscode")
        self.assertIn("vscode", editor.title())
        editor.tree.selection_set("actions")

        class FakeDialog:
            def __init__(self, *args, **kwargs):
                self.result = ("Explorer", "action", "workbench.view.explorer")

        with patch("menumenu.ui.ControlDialog", FakeDialog):
            editor.add_control()
        editor.panel_title.set("My VS Code panel")
        editor.save()
        self.root.update_idletasks()
        self.assertTrue(target.exists())
        saved = load_panel(target)
        self.assertEqual(saved.title, "My VS Code panel")
        self.assertEqual(saved.adapter_id, "vscode")
        self.assertEqual(saved.groups[0].controls[0].binding, "workbench.view.explorer")
        self.assertEqual(self.window.panel, saved)
        self.window.open_personal_panel()
        self.assertEqual(self.window._personal_runtime().adapter.catalog().adapter_id, "vscode")
        widget = self.window.widgets[saved.groups[0].controls[0].id]
        self.assertTrue(widget.instate(["disabled"]))
        self.window.invoke(saved.groups[0].controls[0].id)
        self.assertIn("Disconnected", self.window.status.get())

        second_root = tk.Tk()
        self.addCleanup(second_root.destroy)
        reopened = PanelWindow(second_root, target, self.dir / "preferences2.json",
                               applications=(Application("Visual Studio Code",
                                                         VSCodeAdapter(self.dir / "runtime")),))
        reopened.open_personal_panel()
        second_root.update_idletasks()
        self.assertEqual(reopened.panel, saved)
        self.assertEqual(reopened.title.cget("text"), "My VS Code panel (vscode)")

    def test_new_panel_cancel_leaves_no_file_and_simulator_stays_working(self):
        target = self.dir / "cancelled.json"
        editor = self.window.new_panel("vscode", path=target)
        editor.destroy()
        self.assertFalse(target.exists())
        self.window.open_personal_panel()
        self.assertFalse(self.window.widgets["start-button"].instate(["disabled"]))
        self.window.widgets["start-button"].invoke()
        self.root.update_idletasks()
        self.assertTrue(self.window.widgets["start-button"].instate(["disabled"]))
        self.assertEqual(self.window.widgets["phase-field"].cget("text"), "Running")

    def test_unknown_and_offline_bindings_visible_roundtrip_and_not_invokable(self):
        panel = Panel("Legacy panel", "vscode", 2, (
            Group("g", "General", (
                Control("known", "Explorer", "action", "workbench.view.explorer"),
                Control("legacy", "Legacy action", "action", "removed.action"),
                Control("field", "Legacy field", "indicator", "removed.field"),
            )),
        )).validated()
        target = self.dir / "legacy.json"
        save_panel(target, panel)
        window = PanelWindow(self.root, target, self.dir / "preferences3.json",
                             applications=(self.application,))
        window.open_personal_panel()
        self.root.update_idletasks()
        self.assertTrue(window.widgets["known"].instate(["disabled"]))
        self.assertTrue(window.widgets["legacy"].instate(["disabled"]))
        self.assertEqual(window.widgets["legacy"].cget("text"), "Legacy action")
        self.assertEqual(window.widgets["field"].cget("text"), "Unavailable")
        window.invoke("legacy")
        window.invoke("known")
        self.assertEqual(load_panel(target), panel)
        editor = window.edit()
        self.assertEqual(editor.catalog.adapter_id, "vscode")
        editor.destroy()
        self.assertEqual(load_panel(target), panel)


if __name__ == "__main__":
    unittest.main()
