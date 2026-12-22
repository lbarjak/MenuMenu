"""v0.2.0 upgrade and legacy Hermes development preference compatibility tests."""

from pathlib import Path
import json
import tempfile
import unittest

from menumenu.storage import (load_favorite_choices, load_legacy_favorite_choices,
                              load_panel, load_saved_forms, load_skin_id, load_tab_mode,
                              load_unmigrated_favorite_choices, migrate_legacy_favorite_choices)
from menumenu.taxonomy import load_taxonomy_file


class V020UpgradeCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "menumenu"
        self.config.mkdir(mode=0o700)

    def test_v020_panel_preferences_and_custom_taxonomy_load_unchanged(self):
        panel_path = self.config / "vscode-personal.json"
        panel_raw = {
            "schema_version": 1,
            "title": "Upgrade VS Code Panel",
            "adapter_id": "vscode",
            "columns": 2,
            "groups": [
                {"id": "actions", "label": "Custom Actions", "controls": [
                    {"id": "toggle", "label": "Toggle Panel (custom label)", "kind": "action",
                     "binding": "workbench.action.togglePanel"},
                    {"id": "settings", "label": "Open Settings", "kind": "action",
                     "binding": "workbench.action.openSettings"},
                ]},
                {"id": "search", "label": "Custom Search Actions", "controls": [
                    {"id": "open-search", "label": "Search Sidebar", "kind": "action",
                     "binding": "workbench.view.search"},
                ]},
            ],
        }
        panel_path.write_text(json.dumps(panel_raw), encoding="utf-8")
        preferences_path = self.config / "preferences.json"
        preferences_path.write_text(json.dumps({
            "skin": "light", "tab_overflow": "scroll",
        }), encoding="utf-8")
        taxonomy_path = self.config / "vscode-taxonomy.json"
        taxonomy_path.write_text(json.dumps({
            "schema": "menumenu_taxonomy_v1",
            "adapter_id": "vscode",
            "categories": [
                {"id": "custom", "label": "My Upgrade Category", "parent_id": None},
                {"id": "custom-child", "label": "Child", "parent_id": "custom"},
            ],
            "placements": [
                {"id": "p-settings", "category_id": "custom-child",
                 "action_id": "workbench.action.openSettings"},
                {"id": "p-unknown", "category_id": "custom-child",
                 "action_id": "custom.extension.action"},
            ],
        }), encoding="utf-8")
        before = {path: path.read_bytes() for path in
                  (panel_path, preferences_path, taxonomy_path)}

        panel = load_panel(panel_path)
        self.assertEqual(panel.title, "Upgrade VS Code Panel")
        self.assertEqual(panel.columns, 2)
        self.assertEqual([g.label for g in panel.groups], ["Custom Actions", "Custom Search Actions"])
        self.assertEqual({c.id: c.binding for g in panel.groups for c in g.controls}, {
            "toggle": "workbench.action.togglePanel",
            "settings": "workbench.action.openSettings",
            "open-search": "workbench.view.search",
        })
        self.assertEqual(load_skin_id(preferences_path), "light")
        self.assertEqual(load_tab_mode(preferences_path), "scroll")
        taxonomy = load_taxonomy_file(taxonomy_path, "vscode")
        self.assertEqual([c.label for c in taxonomy.categories],
                         ["My Upgrade Category", "Child"])
        self.assertEqual([p.action_id for p in taxonomy.placements],
                         ["workbench.action.openSettings", "custom.extension.action"])
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content, path.name)

    def test_legacy_hermes_development_preferences_are_preserved(self):
        preferences_path = self.config / "preferences.json"
        preferences_path.write_text(json.dumps({
            "skin": "light",
            "tab_overflow": "wrap",
            "favorite_choices": {"hermes": [
                {"id": "model-a", "label": "Model A", "detail": "Legacy model favorite",
                 "group": "prov"},
                "work",
                {"id": "ambiguous", "label": "Ambiguous", "detail": "", "group": ""},
            ]},
            "saved_forms": {"hermes": {"hermes.newSession": [
                {"id": "legacyproj", "label": "Legacy project",
                 "values": {"working_directory": "/tmp/legacy", "profile": ""}},
            ]}},
        }), encoding="utf-8")
        before = preferences_path.read_bytes()
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(
            preferences_path, "hermes")], ["model-a", "work", "ambiguous"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(
            preferences_path, "hermes")], ["model-a", "work", "ambiguous"])
        self.assertEqual([e["id"] for e in load_saved_forms(
            preferences_path, "hermes", "hermes.newSession")], ["legacyproj"])
        self.assertEqual(load_skin_id(preferences_path), "light")
        self.assertEqual(load_tab_mode(preferences_path), "wrap")

        # Unavailable inventories keep the exact legacy preferences bytes.
        deferred = migrate_legacy_favorite_choices(preferences_path, "hermes", {
            "models": {"model-a", "ambiguous"},
            "profiles": {"work", "ambiguous"},
            "tools": None,
        })
        self.assertFalse(deferred["complete"])
        self.assertEqual(deferred["pending"], ["model-a", "work", "ambiguous"])
        self.assertEqual(preferences_path.read_bytes(), before)

        # Complete inventories recover safely: unique entries migrate, shared
        # ambiguous/unknown entries are archived, and unrelated data survives.
        recovered = migrate_legacy_favorite_choices(preferences_path, "hermes", {
            "models": {"model-a", "ambiguous"},
            "profiles": {"work", "ambiguous"},
            "tools": set(),
        })
        self.assertTrue(recovered["complete"])
        self.assertEqual(recovered["migrated"], {"models": ["model-a"], "profiles": ["work"]})
        self.assertEqual(recovered["archived"], ["ambiguous"])
        self.assertEqual([e["id"] for e in load_favorite_choices(
            preferences_path, "hermes", "models")], ["model-a"])
        self.assertEqual([e["id"] for e in load_favorite_choices(
            preferences_path, "hermes", "profiles")], ["work"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(
            preferences_path, "hermes")], ["ambiguous"])
        self.assertEqual([e["id"] for e in load_saved_forms(
            preferences_path, "hermes", "hermes.newSession")], ["legacyproj"])
        self.assertEqual(load_skin_id(preferences_path), "light")
        self.assertEqual(load_tab_mode(preferences_path), "wrap")


if __name__ == "__main__":
    unittest.main()
