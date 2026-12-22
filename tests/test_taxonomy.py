"""Adapter-neutral taxonomy, editor and task-oriented catalog tests."""

from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from menumenu.adapter import Action, Application, Catalog, Result, Snapshot
from menumenu.simulator import Simulator, demo_panel
from menumenu.model import Control
from menumenu.storage import load_panel, save_panel
from menumenu.taxonomy import (SCHEMA, MAX_CATEGORIES, MAX_PLACEMENTS, Category, Placement,
                               Taxonomy, TaxonomyError, default_taxonomy,
                               load_taxonomy_file, save_taxonomy_file)
from menumenu_vscode.adapter import VSCodeAdapter

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow, catalog_pages, CATALOG_PAGE_SIZE
except ImportError:
    tk = None


def raw_taxon():
    return {
        "schema": SCHEMA,
        "adapter_id": "example",
        "categories": [
            {"id": "root", "label": "Root", "parent_id": None},
            {"id": "child", "label": "Child", "parent_id": "root"},
        ],
        "placements": [
            {"id": "p1", "category_id": "child", "action_id": "alpha"},
            {"id": "p2", "category_id": "root", "action_id": "alpha"},
            {"id": "p3", "category_id": "root", "action_id": "beta"},
        ],
    }


class TaxonomyModelTests(unittest.TestCase):
    def test_vscode_preset_is_task_oriented_and_has_useful_multiple_placements(self):
        catalog = VSCodeAdapter(Path("/nonexistent")).catalog()
        taxonomy = default_taxonomy(catalog)
        self.assertEqual(len(taxonomy.categories), 24)
        self.assertEqual(len(taxonomy.placements), 38)
        self.assertEqual(len({a.id for a in catalog.actions}), 31)
        self.assertEqual({p.action_id for p in taxonomy.placements}, {a.id for a in catalog.actions})
        toggle = "workbench.action.togglePanel"
        self.assertEqual({p.category_id for p in taxonomy.placements_for(toggle)},
                         {"terminal-integrated", "workspace-panels"})
        ssh = taxonomy.category("networking-ssh")
        self.assertEqual(taxonomy.path(ssh.id), ("Networking", "SSH"))
        ssh_refs = taxonomy.placements_in(ssh.id, include_children=True)
        self.assertEqual(len(ssh_refs), 13)
        self.assertEqual({c.label for c in taxonomy.children(ssh.id)},
                         {"Connections", "Configuration", "Diagnostics", "Help & Support"})
        self.assertEqual({p.category_id for p in taxonomy.placements_for("opensshremotes.settings")},
                         {"ssh-configuration", "preferences"})
        self.assertNotIn("Command Palette", " ".join(c.label for c in taxonomy.categories))

    def test_legacy_action_category_paths_migrate_compatibly(self):
        catalog = Catalog("example", (
            Action("alpha", "Alpha", category=("View", "Sidebar")),
            Action("plain", "Plain"),
        ), ())
        taxonomy = default_taxonomy(catalog)
        self.assertEqual(taxonomy.path("group:View/Sidebar"), ("View", "Sidebar"))
        self.assertEqual(taxonomy.placements_for("alpha")[0].id, "action:alpha")
        self.assertEqual(taxonomy.placements_for("alpha")[0].category_id, "group:View/Sidebar")
        self.assertEqual(taxonomy.placements_for("plain")[0].category_id, "actions")

    def test_validation_rejects_cycles_duplicates_unknown_and_invalid_paths(self):
        def reject(mutator):
            raw = raw_taxon()
            mutator(raw)
            with self.assertRaises(TaxonomyError):
                Taxonomy.from_dict(raw)
        reject(lambda r: r["categories"].append({"id": "child", "label": "Again", "parent_id": None}))
        reject(lambda r: r["placements"].append({"id": "p1", "category_id": "root", "action_id": "beta"}))
        reject(lambda r: r["categories"][0].update(parent_id="child"))
        reject(lambda r: r["categories"][1].update(parent_id="missing"))
        reject(lambda r: r["placements"][0].update(category_id="missing"))
        reject(lambda r: r["placements"].append({"id": "p4", "category_id": "child", "action_id": "alpha"}))
        reject(lambda r: r.update(schema="bad"))
        reject(lambda r: r.update(extra=True))
        reject(lambda r: r["categories"][0].update(label=""))
        reject(lambda r: r["categories"][0].update(label="bad\nlabel"))

    def test_unknown_ancestor_rejected_independently_of_record_order(self):
        raw = raw_taxon()
        raw["categories"] = [
            {"id": "child", "label": "Child", "parent_id": "parent"},
            {"id": "parent", "label": "Parent", "parent_id": "missing"},
        ]
        for order in (raw["categories"], list(reversed(raw["categories"]))):
            raw["categories"] = order
            with self.assertRaisesRegex(TaxonomyError, "Unknown category parent"):
                Taxonomy.from_dict(raw)

    def test_edit_and_save_enforce_category_and_placement_limits(self):
        categories = tuple(Category(f"cat-{i}", f"Category {i}") for i in range(MAX_CATEGORIES))
        placements = tuple(Placement(f"p-{i}", "cat-0", f"action-{i}") for i in range(MAX_PLACEMENTS))
        taxonomy = Taxonomy("example", categories, placements).validated()
        with self.assertRaises(TaxonomyError):
            taxonomy.add_category("Too many")
        with self.assertRaises(TaxonomyError):
            taxonomy.add_reference("cat-0", "extra")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "taxonomy.json"
            save_taxonomy_file(path, taxonomy)
            before = path.read_bytes()
            for invalid in (
                Taxonomy("example", categories + (Category("extra", "Extra"),), placements),
                Taxonomy("example", categories, placements + (Placement("extra", "cat-0", "extra"),)),
            ):
                with self.assertRaises(TaxonomyError):
                    save_taxonomy_file(path, invalid)
                self.assertEqual(path.read_bytes(), before)
            self.assertEqual(load_taxonomy_file(path, "example"), taxonomy)

    def test_arbitrary_depth_editing_multi_placement_removal_and_unknown_preserved(self):
        taxonomy = Taxonomy("example", (
            taxonomy_category("root", "Root"),
            taxonomy_category("a", "A", "root"),
            taxonomy_category("b", "B", "root"),
        ), ()).validated()
        taxonomy = taxonomy.add_category("C", "a", category_id="c").add_category(
            "D", "c", category_id="d").add_category("E", "d", category_id="e")
        self.assertEqual(len(taxonomy.path("e")), 5)
        taxonomy = taxonomy.rename_category("a", "Alpha")
        self.assertEqual(taxonomy.path("e")[:2], ("Root", "Alpha"))
        taxonomy = taxonomy.move_category("b", "c")
        self.assertEqual(taxonomy.path("b"), ("Root", "Alpha", "C", "B"))
        with self.assertRaises(TaxonomyError):
            taxonomy.move_category("c", "b")
        taxonomy = taxonomy.add_reference("a", "alpha").add_reference("b", "alpha")
        taxonomy = taxonomy.add_reference("root", "missing.action")
        self.assertEqual(len(taxonomy.placements_for("alpha")), 2)
        first = taxonomy.placements_for("alpha")[0]
        taxonomy = taxonomy.remove_reference(first.id)
        self.assertEqual(len(taxonomy.placements_for("alpha")), 1)
        self.assertEqual(len(taxonomy.placements_for("missing.action")), 1)
        moved = taxonomy.move_reference(taxonomy.placements_for("alpha")[0].id, "b")
        self.assertEqual(moved.placements_for("alpha")[0].category_id, "b")
        with self.assertRaises(TaxonomyError):
            moved.add_reference("b", "alpha")
        removed = moved.remove_category("a")
        self.assertEqual(removed.placements_for("alpha"), ())
        self.assertEqual(len(removed.placements_for("missing.action")), 1)

    def test_atomic_file_roundtrip_and_panel_independence(self):
        taxonomy = Taxonomy.from_dict(raw_taxon())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tax_path = root / "example-taxonomy.json"
            panel_path = root / "panel.json"
            save_panel(panel_path, demo_panel())
            panel_before = panel_path.read_bytes()
            save_taxonomy_file(tax_path, taxonomy)
            self.assertEqual(load_taxonomy_file(tax_path, "example"), taxonomy)
            self.assertEqual(panel_path.read_bytes(), panel_before)
            self.assertEqual(sorted(p.name for p in root.iterdir()),
                             ["example-taxonomy.json", "panel.json"])
            with self.assertRaises(TaxonomyError):
                load_taxonomy_file(tax_path, "other")
            tax_path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(TaxonomyError):
                load_taxonomy_file(tax_path, "example")
            self.assertEqual(load_panel(panel_path), demo_panel())

    def test_default_taxonomy_is_separate_and_restorable(self):
        catalog = VSCodeAdapter(Path("/nonexistent")).catalog()
        default = default_taxonomy(catalog)
        edited = default.add_category("Personal", None).remove_reference("p-panel-workspace")
        self.assertEqual(len(default.categories), 24)
        self.assertEqual(len(default.placements_for("workbench.action.togglePanel")), 2)
        self.assertEqual(len(edited.placements_for("workbench.action.togglePanel")), 1)
        self.assertNotEqual(default, edited)


def taxonomy_category(category_id, label, parent_id=None):
    from menumenu.taxonomy import Category
    return Category(category_id, label, parent_id)


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class CatalogPageTests(unittest.TestCase):
    def test_large_catalog_is_paginated_without_losing_bindings(self):
        controls = tuple(Control(f"p-{i}", f"Action {i}", "action", f"action-{i}") for i in range(500))
        pages = catalog_pages("Large category", "example", controls)
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(p.groups[0].controls) <= CATALOG_PAGE_SIZE for p in pages))
        self.assertEqual(tuple(c for p in pages for c in p.groups[0].controls), controls)
        self.assertTrue(all(p.validated() == p for p in pages))

    def test_transient_widget_ids_and_labels_do_not_break_panel_constraints(self):
        controls = (
            Control("catalog-group", "Reserved group ID", "action", "known"),
            Control("p" * 240, "Unavailable: " + "x" * 240, "action", "x" * 240),
            Control("catalog-control-0", "Generated ID collision", "action", "other"),
        )
        page, = catalog_pages("Root", "example", controls)
        self.assertEqual([c.binding for c in page.groups[0].controls], [c.binding for c in controls])
        self.assertEqual(page.validated(), page)
        self.assertEqual(len({c.id for c in page.groups[0].controls}), len(controls))

    def test_empty_category_keeps_one_empty_page(self):
        page, = catalog_pages("Empty", "example", ())
        self.assertEqual(page.groups[0].controls, ())


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class TaxonomyGuiTests(unittest.TestCase):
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
        self.assertTrue(self.window.wait_for_status())

    def wait_status(self):
        self.assertTrue(self.window.wait_for_commands())
        self.assertTrue(self.window.wait_for_status())

    def refresh_status(self):
        self.window.request_status_refresh()
        self.wait_status()

    def descendant_iids(self, tree, parent=""):
        result = []
        for iid in tree.get_children(parent):
            result.append(iid)
            result.extend(self.descendant_iids(tree, iid))
        return result

    def test_catalog_tree_multiple_placements_empty_category_and_consistent_state(self):
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        iids = self.descendant_iids(tree)
        texts = {iid: tree.item(iid, "text") for iid in iids}
        self.assertEqual(tree.item("category:networking", "text"), "Networking")
        self.assertEqual(tree.item("category:networking-ssh", "text"), "SSH")
        self.assertEqual(tree.item("category:terminal-integrated", "text"), "Integrated Terminal")
        toggle_nodes = [iid for iid in iids if tree.item(iid, "values")
                        and tree.item(iid, "values")[1] == "workbench.action.togglePanel"]
        self.assertEqual(toggle_nodes, ["placement:p-panel-terminal", "placement:p-panel-workspace"])
        self.assertEqual(texts["placement:p-panel-terminal"], "Toggle Panel (Ctrl+J)")
        self.window.open_catalog_node("category:terminal-integrated", "vscode")
        key = self.window.workspace.active
        panel, widgets = self.window.catalog_views[key]
        self.assertEqual([c.binding for c in panel.groups[0].controls],
                         ["workbench.action.terminal.toggleTerminal", "workbench.action.togglePanel"])
        self.assertTrue(widgets["p-panel-terminal"].instate(["disabled"]))
        ready = Snapshot(True, frozenset({"workbench.action.togglePanel"}), {})
        with patch.object(self.adapter, "snapshot", return_value=ready), \
             patch.object(self.adapter, "invoke_bound", return_value=Result(True, "Executed")) as invoke:
            self.refresh_status()
            self.assertFalse(widgets["p-panel-terminal"].instate(["disabled"]))
            widgets["p-panel-terminal"].invoke()
            self.wait_status()
            invoke.assert_called_once()
            self.assertEqual(invoke.call_args.args[0], "workbench.action.togglePanel")
        self.refresh_status()
        self.window.open_catalog_node("placement:p-panel-workspace", "vscode")
        panel2, widgets2 = self.window.catalog_views[self.window.workspace.active]
        self.assertEqual(panel2.groups[0].controls[0].binding, "workbench.action.togglePanel")
        self.assertTrue(widgets2["p-panel-workspace"].instate(["disabled"]))
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)

    def test_ssh_catalog_visibility_and_live_availability(self):
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        self.assertEqual(tree.parent("category:ssh-configuration"), "category:networking-ssh")
        self.assertEqual(tree.item("placement:p-ssh-connect", "text"), "Connect to Host...")
        self.window.open_catalog_node("category:networking-ssh", "vscode")
        panel, widgets = self.window.catalog_views[self.window.workspace.active]
        self.assertEqual(len(widgets), 13)
        self.assertTrue(all(w.instate(["disabled"]) for w in widgets.values()))
        with patch.object(self.adapter, "snapshot", return_value=Snapshot(
                True, frozenset({"opensshremotes.showLog"}), {})), \
             patch.object(self.adapter, "invoke_bound", return_value=Result(True, "Executed")) as invoke:
            self.refresh_status()
            self.assertFalse(widgets["p-ssh-log"].instate(["disabled"]))
            self.assertTrue(widgets["p-ssh-connect"].instate(["disabled"]))
            widgets["p-ssh-log"].invoke()
            self.wait_status()
            invoke.assert_called_once()
            self.assertEqual(invoke.call_args.args[0], "opensshremotes.showLog")
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)

    def test_existing_custom_taxonomy_is_not_overwritten_by_new_defaults(self):
        original = self.window.default_taxonomy_for("vscode").remove_category("networking")
        original = original.remove_reference("p-ssh-settings-preferences").add_category("My custom root")
        path = self.window.taxonomy_path("vscode")
        save_taxonomy_file(path, original)
        before = path.read_bytes()
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        self.assertFalse(tree.exists("category:networking"))
        editor = self.window.edit_taxonomy("vscode")
        self.assertIn("opensshremotes.showLog", editor.actions)
        editor.destroy()
        self.assertEqual(path.read_bytes(), before)

    def test_large_category_pages_navigate_and_keep_unknown_actions_disabled(self):
        from tkinter import ttk
        taxonomy = self.window.default_taxonomy_for("vscode")
        taxonomy = taxonomy.add_category("Large", None, category_id="large")
        toggle = "workbench.action.togglePanel"
        for i in range(201):
            child = f"sub-{i // 10}"
            if i % 10 == 0:
                taxonomy = taxonomy.add_category(child, "large", category_id=child)
            action = toggle if i in (0, 200) else f"missing.action{i}"
            taxonomy = taxonomy.add_reference(child, action, placement_id=f"large-{i}")
        save_taxonomy_file(self.window.taxonomy_path("vscode"), taxonomy)
        self.window.open_catalog("vscode")
        self.window.open_catalog_node("category:large", "vscode")
        key = self.window.workspace.active
        page = self.window.workspace.tabs[key].page
        def walk(widget):
            yield widget
            for child in widget.winfo_children():
                yield from walk(child)
        buttons = {w.cget("text"): w for w in walk(page)
                   if isinstance(w, ttk.Button) and w.cget("text") in ("Previous", "Next")}
        self.assertTrue(buttons["Previous"].instate(["disabled"]))
        self.assertFalse(buttons["Next"].instate(["disabled"]))
        seen = []
        with patch.object(self.adapter, "snapshot", return_value=Snapshot(True, frozenset({toggle}), {})), \
             patch.object(self.adapter, "invoke_bound", return_value=Result(True, "Executed")) as invoke:
            while True:
                self.refresh_status()
                panel, widgets = self.window.catalog_views[key]
                for control in panel.groups[0].controls:
                    seen.append(control.id)
                    self.assertEqual(widgets[control.id].instate(["disabled"]), control.binding != toggle)
                if buttons["Next"].instate(["disabled"]):
                    break
                buttons["Next"].invoke()
            self.assertEqual(seen, [f"large-{i}" for i in range(201)])
            widgets["large-200"].invoke()
            self.wait_status()
            invoke.assert_called_once()
            self.assertEqual(invoke.call_args.args[0], toggle)
            buttons["Previous"].invoke()
            self.wait_status()
            self.assertFalse(buttons["Next"].instate(["disabled"]))
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)

    def test_saved_taxonomy_invalidates_only_affected_detail_tabs(self):
        self.window.open_personal_panel()
        self.window.open_catalog("simulator")
        self.window.open_catalog_node("actions", "simulator")
        self.window.open_catalog("vscode")
        self.window.open_catalog_node("category:terminal", "vscode")
        old_key = "catalog:vscode:category:terminal"
        self.assertIn(old_key, self.window.workspace.tabs)
        editor = self.window.edit_taxonomy("vscode")
        editor.rename_category("terminal", "My terminal")
        editor.save()
        self.assertNotIn(old_key, self.window.workspace.tabs)
        self.assertIn("panel", self.window.workspace.tabs)
        self.assertIn("catalog:simulator:actions", self.window.workspace.tabs)
        self.window.open_catalog_node("category:terminal", "vscode")
        self.assertEqual(self.window.workspace.tabs[old_key].label, "My terminal")
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)

    def test_keyboard_return_opens_category_and_placement_pages(self):
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        self.root.update()
        for node in ("category:terminal", "placement:p-panel-terminal"):
            self.window.workspace.select("catalog:vscode")
            self.root.focus_force()
            tree.focus_force()
            tree.focus_set()
            tree.selection_set(node)
            tree.focus(node)
            self.root.update()
            tree.event_generate("<Return>", when="now")
            self.root.update()
            self.assertIn(f"catalog:vscode:{node}", self.window.workspace.tabs)
            self.assertEqual(self.window.workspace.active, f"catalog:vscode:{node}")

    def test_editor_add_nested_rename_move_reference_save_cancel_reset(self):
        self.window.open_catalog("vscode")
        path = self.window.taxonomy_path("vscode")
        self.assertFalse(path.exists())
        editor = self.window.edit_taxonomy("vscode")
        self.addCleanup(lambda: editor.destroy() if editor.winfo_exists() else None)
        custom = editor.add_category("My Tasks", None)
        nested = editor.add_category("Nested", custom)
        deeper = editor.add_category("Deeper", nested)
        self.assertEqual(editor.taxonomy.path(deeper), ("My Tasks", "Nested", "Deeper"))
        editor.rename_category(nested, "Nested renamed")
        self.assertEqual(editor.taxonomy.path(deeper), ("My Tasks", "Nested renamed", "Deeper"))
        placement = editor.add_reference("workbench.action.togglePanel", deeper)
        self.assertEqual(len(editor.taxonomy.placements_for("workbench.action.togglePanel")), 3)
        editor.move_reference(placement, nested)
        self.assertEqual(next(p.category_id for p in editor.taxonomy.placements if p.id == placement), nested)
        editor.remove_reference("p-panel-workspace", confirm=False)
        self.assertNotIn("p-panel-workspace", [p.id for p in editor.taxonomy.placements])
        editor.save()
        self.assertFalse(editor.winfo_exists())
        self.assertTrue(path.exists())
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)
        saved = load_taxonomy_file(path, "vscode")
        self.assertIn(deeper, [c.id for c in saved.categories])
        self.assertEqual(len(saved.placements_for("workbench.action.togglePanel")), 2)
        tree = self.window.catalog_trees["vscode"]
        self.assertIn("category:" + custom, self.descendant_iids(tree))
        # Cancel leaves the saved file untouched.
        before = path.read_bytes()
        cancelled = self.window.edit_taxonomy("vscode")
        cancelled.add_category("Discard me", None)
        cancelled.destroy()
        self.assertEqual(path.read_bytes(), before)
        # Reset restores the default in the draft; saving writes the default separately.
        reset_editor = self.window.edit_taxonomy("vscode")
        reset_editor.reset_default()
        self.assertEqual(reset_editor.taxonomy, self.window.default_taxonomy_for("vscode"))
        reset_editor.save()
        self.assertEqual(load_taxonomy_file(path, "vscode"), self.window.default_taxonomy_for("vscode"))

    def test_unknown_reference_is_preserved_visible_disabled_and_never_invoked(self):
        taxonomy = self.window.default_taxonomy_for("vscode")
        taxonomy = taxonomy.add_category("Legacy", None, category_id="legacy")
        taxonomy = taxonomy.add_reference("legacy", "missing.futureAction", placement_id="p-missing")
        save_taxonomy_file(self.window.taxonomy_path("vscode"), taxonomy)
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        self.assertEqual(tree.item("placement:p-missing", "text"), "Unavailable: missing.futureAction")
        self.window.open_catalog_node("placement:p-missing", "vscode")
        panel, widgets = self.window.catalog_views[self.window.workspace.active]
        widget = widgets["p-missing"]
        self.assertTrue(widget.instate(["disabled"]))
        adapter = self.adapter
        with patch.object(adapter, "invoke_bound") as invoke:
            self.refresh_status()
            self.assertFalse(widget.instate(["disabled"]) is False)
            invoke.assert_not_called()
        self.assertIn("p-missing", [p.id for p in load_taxonomy_file(
            self.window.taxonomy_path("vscode"), "vscode").placements])
        self.assertEqual(self.panel_path.read_bytes(), self.panel_bytes)

    def test_invalid_user_taxonomy_falls_back_without_deleting_file(self):
        path = self.window.taxonomy_path("vscode")
        path.write_text("{not valid json", encoding="utf-8")
        original = path.read_bytes()
        self.window.open_catalog("vscode")
        tree = self.window.catalog_trees["vscode"]
        self.assertIn("category:terminal", self.descendant_iids(tree))
        self.assertIn("invalid", self.window.status.get().lower())
        self.assertEqual(path.read_bytes(), original)

    def test_both_skins_small_window_layout_and_editor_keyboard(self):
        from tkinter import ttk
        for skin in ("dark", "light"):
            self.window.skin_id.set(skin)
            self.window.change_skin()
            self.root.geometry("900x600")
            self.window.open_catalog("vscode")
            self.root.update()
            editor = self.window.edit_taxonomy("vscode")
            self.addCleanup(lambda e=editor: e.destroy() if e.winfo_exists() else None)
            editor.geometry("600x420")
            editor.update()
            style = ttk.Style(self.root)
            palette = self.window.palette
            self.assertEqual(self.root.winfo_rgb(style.lookup("TFrame", "background")),
                             self.root.winfo_rgb(palette.bg))
            editor.focus_force()
            editor.tree.focus_force()
            editor.tree.focus_set()
            editor.tree.selection_set("cat:networking")
            editor.tree.focus("cat:networking")
            editor.update()
            before = bool(editor.tree.item("cat:networking", "open"))
            self.assertTrue(any("Return" in seq for seq in editor.tree.bind()))
            editor.toggle_selected()
            editor.update()
            self.assertEqual(bool(editor.tree.item("cat:networking", "open")), not before)
            self.assertTrue(editor.tree.winfo_ismapped())
            editor.destroy()


if __name__ == "__main__":
    unittest.main()
