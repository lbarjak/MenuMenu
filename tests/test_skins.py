"""Visual skins: centralized layer, live switching, independent persistence."""

from pathlib import Path
import os
import tempfile
import unittest

from menumenu import skins
from menumenu.storage import (load_skin_id, load_tab_mode, save_skin_id, save_tab_mode,
                              save_panel)
from menumenu.simulator import demo_panel

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None


class SkinModelTests(unittest.TestCase):
    def test_distinct_coherent_light_and_dark_palettes(self):
        light, dark = skins.get_skin("light"), skins.get_skin("dark")
        self.assertNotEqual(light.bg, dark.bg)
        self.assertNotEqual(light.fg, dark.fg)
        self.assertEqual((light.appearance, dark.appearance), ("light", "dark"))
        self.assertTrue(all(v.startswith("#") for v in (light.accent, dark.accent, light.disabled)))
        self.assertNotEqual(light.accent, light.fg)
        self.assertIs(skins.get_skin("missing"), dark)
        self.assertTrue(hasattr(skins, "configure") and hasattr(skins, "Palette"))

    def test_skin_persists_independently_of_panel_and_preserves_tab_preference(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prefs = root / "preferences.json"
            panel = root / "panel.json"
            save_panel(panel, demo_panel())
            before = panel.read_bytes()
            self.assertEqual(load_skin_id(prefs), "dark")
            save_tab_mode(prefs, "scroll")
            save_skin_id(prefs, "light")
            self.assertEqual(load_tab_mode(prefs), "scroll")
            self.assertEqual(load_skin_id(prefs), "light")
            save_tab_mode(prefs, "wrap")
            self.assertEqual(load_skin_id(prefs), "light")
            self.assertEqual(panel.read_bytes(), before)
            prefs.write_text("{broken", encoding="utf-8")
            self.assertEqual(load_skin_id(prefs), "dark")
            self.assertEqual(load_tab_mode(prefs), "wrap")


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class SkinGuiTests(unittest.TestCase):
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
        self.panel_path = self.dir / "panel.json"
        save_panel(self.panel_path, demo_panel())
        self.before_panel = self.panel_path.read_bytes()
        self.window = PanelWindow(self.root, self.panel_path, self.dir / "preferences.json")

    def test_live_skin_switch_persists_and_restarts_light_without_restart_or_panel_change(self):
        self.assertEqual(self.window.skin_id.get(), "dark")
        dark_bg = self.root.cget("background")
        tab_dark = self.window.workspace.home_tab.cget("background")
        self.window.skin_id.set("light")
        self.window.change_skin()
        self.assertEqual(self.root.cget("background"), skins.LIGHT.bg)
        self.assertNotEqual(self.root.cget("background"), dark_bg)
        self.assertEqual(self.window.workspace.home_tab.cget("background"), skins.LIGHT.accent)
        self.assertNotEqual(self.window.workspace.home_tab.cget("background"), tab_dark)
        self.assertEqual(self.window.status.get(), "Visual skin: Daylight")
        self.assertEqual(load_skin_id(self.dir / "preferences.json"), "light")
        self.assertEqual(self.panel_path.read_bytes(), self.before_panel)
        self.window.open_personal_panel()
        self.assertIn("start-button", self.window.widgets)
        self.window.open_catalog("simulator")
        self.window.open_about()
        self.root.update_idletasks()
        self.assertEqual(self.window.theme_button.cget("background"), skins.LIGHT.bg)
        second_root = tk.Tk()
        self.addCleanup(second_root.destroy)
        reopened = PanelWindow(second_root, self.panel_path, self.dir / "preferences.json")
        self.assertEqual(reopened.skin_id.get(), "light")
        self.assertEqual(second_root.cget("background"), skins.LIGHT.bg)
        self.assertEqual(reopened.palette.id, "light")


if __name__ == "__main__":
    unittest.main()
