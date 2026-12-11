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
