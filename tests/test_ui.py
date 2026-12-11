"""GUI smoke tests. Run under a real X11 desktop or xvfb-run."""

from pathlib import Path
import tempfile
import os
import unittest

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow, Designer
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class UiTests(unittest.TestCase):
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
        self.window = PanelWindow(self.root, Path(self.temp.name) / "panel.json")
        self.root.update_idletasks()

    def test_widgets_stay_in_place_during_state_changes(self):
        widgets = dict(self.window.widgets)
        positions = {key: widget.grid_info() for key, widget in widgets.items() if widget.winfo_manager() == "grid"}
        self.assertFalse(widgets["start-button"].instate(["disabled"]))
        widgets["start-button"].invoke()
        self.root.update_idletasks()
        self.assertTrue(widgets["start-button"].instate(["disabled"]))
        self.assertFalse(widgets["complete-button"].instate(["disabled"]))
        self.assertEqual(widgets["phase-field"].cget("text"), "Running")
        self.assertEqual(self.window.widgets, widgets)
        self.assertEqual(positions, {key: widget.grid_info() for key, widget in widgets.items() if widget.winfo_manager() == "grid"})
        self.window.toggle_connection()
        self.assertTrue(widgets["complete-button"].instate(["disabled"]))
        self.assertEqual(widgets["phase-field"].cget("text"), "Unavailable")

    def test_designer_draft_saves_only_on_apply(self):
        received = []
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                          lambda draft: received.append(draft) or True)
        editor.panel_title.set("My custom panel")
        editor.tree.selection_set("status")
        editor.move(-1)
        self.assertEqual(received, [])
        self.assertEqual(self.window.panel.groups[0].id, "operation")
        editor.save()
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].title, "My custom panel")
        self.assertEqual(received[0].groups[0].id, "status")

    def test_preview_updates_title_and_grid_without_applying(self):
        received = []
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                          lambda draft: received.append(draft) or True)
        self.addCleanup(lambda: editor.destroy() if editor.winfo_exists() else None)
        editor.panel_title.set("Preview title")
        self.assertEqual(editor.preview_title.cget("text"), "Preview title")
        editor.columns.set("1")
        frames = editor.preview_grid.winfo_children()
        self.assertEqual([(int(f.grid_info()["row"]), int(f.grid_info()["column"])) for f in frames],
                         [(0, 0), (1, 0)])
        editor.tree.selection_set("status")
        editor.move(-1)
        self.assertEqual(editor.preview_grid.winfo_children()[0].cget("text"),
                         editor.panel.groups[0].label)
        self.assertEqual(received, [])
        self.assertEqual(self.window.panel.groups[0].id, "operation")

    def test_preview_is_inert_and_cancel_does_not_save(self):
        received = []
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(),
                          lambda draft: received.append(draft) or True)
        before = self.window.adapter.snapshot()
        editor.preview_widgets["start-button"].invoke()
        self.assertEqual(self.window.adapter.snapshot(), before)
        self.assertEqual(editor.preview_widgets["phase-field"].cget("text"), "Sample value")
        editor.columns.set("")
        self.assertTrue(editor.preview_message.cget("text"))
        editor.columns.set("2")
        self.assertEqual(editor.preview_message.cget("text"), "")
        editor.destroy()
        self.assertEqual(received, [])
        self.assertFalse(self.window.path.exists())

    def test_preview_matches_runtime_control_layout(self):
        editor = Designer(self.root, self.window.panel, self.window.adapter.catalog(), lambda _: True)
        self.addCleanup(lambda: editor.destroy() if editor.winfo_exists() else None)
        for actual, preview in zip(self.window.grid.winfo_children(), editor.preview_grid.winfo_children()):
            self.assertEqual(actual.cget("text"), preview.cget("text"))
            for coord in ("row", "column"):
                self.assertEqual(actual.grid_info()[coord], preview.grid_info()[coord])
        self.assertEqual(set(editor.preview_widgets), set(self.window.widgets))
