"""Tab layout and preference tests, independent of Tk."""

from pathlib import Path
import tempfile
import unittest

from menumenu.storage import load_tab_mode, save_tab_mode
from menumenu.tabs import tab_positions


class TabLayoutTests(unittest.TestCase):
    def test_wrap_in_order(self):
        self.assertEqual(tab_positions([80, 100, 70, 90], 190, True),
                         [(0, 0), (0, 84), (1, 0), (1, 74)])

    def test_scroll_keeps_one_row(self):
        self.assertEqual(tab_positions([80, 100, 70], 100, False),
                         [(0, 0), (0, 84), (0, 188)])

    def test_too_wide_tab_has_own_row(self):
        self.assertEqual(tab_positions([200, 30, 40], 100, True),
                         [(0, 0), (1, 0), (1, 34)])

    def test_exact_fit_and_empty(self):
        self.assertEqual(tab_positions([50, 50], 104, True), [(0, 0), (0, 54)])
        self.assertEqual(tab_positions([], 100, True), [])

    def test_preference_round_trip_and_default(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "preferences.json"
            self.assertEqual(load_tab_mode(path), "wrap")
            save_tab_mode(path, "scroll")
            self.assertEqual(load_tab_mode(path), "scroll")
            with self.assertRaises(ValueError):
                save_tab_mode(path, "invalid")
            self.assertEqual(load_tab_mode(path), "scroll")
            path.write_text("invalid json")
            self.assertEqual(load_tab_mode(path), "wrap")
