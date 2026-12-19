"""Search behavior: pure matching plus keyboard and catalog integration."""

from pathlib import Path
import tempfile
import os
import unittest
from unittest.mock import patch

from menumenu.adapter import Action, Application, Catalog
from menumenu.catalog_search import catalog_entries, matches
from menumenu.simulator import demo_panel
from menumenu.storage import save_panel
from menumenu.taxonomy import Category, Placement, Taxonomy, default_taxonomy, save_taxonomy_file
from menumenu_vscode.adapter import VSCodeAdapter

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None


class CatalogSearchTests(unittest.TestCase):
    def setUp(self):
        self.catalog = VSCodeAdapter(Path("/nonexistent")).catalog()
        self.taxonomy = default_taxonomy(self.catalog)
        self.entries = catalog_entries(self.catalog, self.taxonomy)

    def test_find_by_label_path_and_id_without_collapsing_placements(self):
        ids = lambda query: [entry.placement_id for entry in self.entries if matches(entry, query)]
        self.assertEqual(ids("TOGGLE panel ctrl+j"),
                         ["p-panel-terminal", "p-panel-workspace"])
        self.assertEqual(ids("terminal ctrl+j"), ["p-panel-terminal"])
        self.assertEqual(ids("remote-explorer.configureSsh"), ["p-ssh-remote-explorer-config"])
        self.assertEqual(ids("workspace panel ctrl+j"), ["p-panel-workspace"])

    def test_full_paths_and_settings_multiple_placements(self):
        found = [entry for entry in self.entries if matches(entry, "ssh settings")]
        self.assertEqual([(entry.action_id, entry.path_label) for entry in found], [
            ("opensshremotes.settings", "Networking > SSH > Configuration"),
            ("opensshremotes.settings", "Preferences"),
        ])
        self.assertFalse(any(matches(entry, "") for entry in self.entries))
        self.assertFalse(any(matches(entry, "nonexistent 123") for entry in self.entries))

    def test_unavailable_and_unplaced_actions_remain_searchable(self):
        catalog = Catalog("example", (Action("alpha", "Alpha"), Action("beta", "Beta")), ())
        taxonomy = Taxonomy("example", (Category("root", "Root"),), (
            Placement("p1", "root", "alpha"),
            Placement("p2", "root", "missing.action"),
        )).validated()
        entries = catalog_entries(catalog, taxonomy)
        self.assertEqual(len(entries), 3)
        missing = next(entry for entry in entries if matches(entry, "missing.action"))
        self.assertEqual(missing.label, "Unavailable: missing.action")
        unplaced = next(entry for entry in entries if matches(entry, "beta"))
        self.assertIsNone(unplaced.placement_id)
        self.assertEqual(unplaced.path_label, "Unplaced")
        self.assertEqual(len(taxonomy.placements), 2)


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class CatalogSearchGuiTests(unittest.TestCase):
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
        self.panel_bytes = self.panel_path.read_bytes()
        self.adapter = VSCodeAdapter(self.dir / "runtime")
        self.window = PanelWindow(self.root, self.panel_path, self.dir / "preferences.json",
                                  applications=(Application("Visual Studio Code", self.adapter),))

    def test_search_filters_live_and_return_opens_detail_without_invocation(self):
        self.window.open_catalog("vscode")
        catalog = self.window.catalog_trees["vscode"]
        search = self.window.catalog_search_vars["vscode"]
        results = self.window.catalog_search_trees["vscode"]
        catalog.item("category:networking", open=True)
        self.root.update()
        self.assertTrue(catalog.winfo_ismapped())
        with patch.object(self.adapter, "invoke") as invoke:
            search.set("ssh settings")
            self.root.update()
            self.assertFalse(catalog.winfo_ismapped())
            self.assertTrue(results.winfo_ismapped())
            self.assertEqual(results.get_children(),
                             ("placement:p-ssh-settings", "placement:p-ssh-settings-preferences"))
            self.assertEqual(results.item("placement:p-ssh-settings", "values"),
                             ("Networking > SSH > Configuration",))
            search.set("nothing 12345")
            self.assertEqual(results.get_children(), ())
            search.set("remote-explorer.configureSsh")
            self.assertEqual(results.get_children(), ("placement:p-ssh-remote-explorer-config",))
            search.set("")
            self.root.update()
            self.assertTrue(catalog.winfo_ismapped())
            self.assertTrue(catalog.item("category:networking", "open"))
            search.set("remote-explorer.configureSsh")
            item = results.get_children()[0]
            self.root.update()
            self.root.focus_force()
            results.focus_force()
            results.focus_set()
            results.selection_set(item)
            results.focus(item)
            self.root.update()
            results.event_generate("<Return>", when="now")
            self.root.update()
            self.assertEqual(self.window.workspace.active, f"catalog:vscode:{item}")
            panel, widgets = self.window.catalog_views[self.window.workspace.active]
            self.assertEqual(panel.groups[0].controls[0].binding, "remote-explorer.configureSsh")
            self.assertTrue(widgets[panel.groups[0].controls[0].id].instate(["disabled"]))
            invoke.assert_not_called()
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)

    def test_user_taxonomy_update_refreshes_search_and_preserves_input(self):
        self.window.open_catalog("vscode")
        query = self.window.catalog_search_vars["vscode"]
        results = self.window.catalog_search_trees["vscode"]
        query.set("my terminal")
        self.assertEqual(results.get_children(), ())
        editor = self.window.edit_taxonomy("vscode")
        editor.rename_category("terminal", "My terminal")
        editor.save()
        self.assertEqual(query.get(), "my terminal")
        self.assertEqual(results.get_children(), ("placement:p-terminal", "placement:p-panel-terminal"))
        self.assertTrue(all(results.item(i, "values")[0].startswith("My terminal >")
                            for i in results.get_children()))
        self.window.workspace.close("catalog:vscode")
        self.assertNotIn("vscode", self.window.catalog_search_vars)
        self.window.open_catalog("vscode")
        self.assertEqual(self.window.catalog_search_vars["vscode"].get(), "")

    def test_search_unplaced_command_does_not_modify_custom_taxonomy(self):
        taxonomy = self.window.default_taxonomy_for("vscode").remove_category("networking")
        path = self.window.taxonomy_path("vscode")
        save_taxonomy_file(path, taxonomy)
        before = path.read_bytes()
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        self.assertFalse(tree.exists("category:networking"))
        self.window.catalog_search_vars["vscode"].set("opensshremotes.showLog")
        results = self.window.catalog_search_trees["vscode"]
        node, = results.get_children()
        self.assertEqual(results.item(node, "values"), ("Unplaced",))
        self.window.open_catalog_node(node, "vscode")
        panel, widgets = self.window.catalog_views[self.window.workspace.active]
        self.assertEqual(panel.groups[0].controls[0].binding, "opensshremotes.showLog")
        self.assertTrue(widgets[panel.groups[0].controls[0].id].instate(["disabled"]))
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)


if __name__ == "__main__":
    unittest.main()
