"""Domain-scoped favorite-choice isolation and safe legacy migration tests."""

from pathlib import Path
import gc
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from menumenu.adapter import Action, Application, Catalog, Choice, Result, Snapshot
from menumenu.model import Control, Group, Panel
from menumenu.storage import (load_favorite_choices, load_legacy_favorite_choices,
                              load_skin_id, migrate_legacy_favorite_choices,
                              save_favorite_choices, save_panel, save_skin_id)
from menumenu_hermes.adapter import HermesAdapter

try:
    import tkinter as tk
    from menumenu.ui import PanelWindow
except ImportError:
    tk = None


class FavoriteStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.prefs = Path(self.temp.name) / "preferences.json"

    def test_domains_are_isolated_and_preserve_other_preferences(self):
        save_skin_id(self.prefs, "light")
        save_favorite_choices(self.prefs, "hermes", [
            {"id": "prov/model", "label": "Model", "detail": "Detail", "group": "prov"},
        ], "models")
        save_favorite_choices(self.prefs, "hermes", [
            {"id": "job-1", "label": "Nightly", "detail": "", "group": "Enabled"},
        ], "scheduled-jobs")
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "hermes", "models")],
                         ["prov/model"])
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "hermes", "scheduled-jobs")],
                         ["job-1"])
        self.assertEqual(load_favorite_choices(self.prefs, "hermes", "sessions"), [])
        self.assertEqual(load_favorite_choices(self.prefs, "vscode", "models"), [])
        save_favorite_choices(self.prefs, "hermes", [], "models")
        self.assertEqual(load_favorite_choices(self.prefs, "hermes", "models"), [])
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "hermes", "scheduled-jobs")],
                         ["job-1"])
        self.assertEqual(load_skin_id(self.prefs), "light")
        with self.assertRaises(ValueError):
            save_favorite_choices(self.prefs, "hermes", [], "../bad")
        with self.assertRaises(ValueError):
            save_favorite_choices(self.prefs, "hermes", [], "")

    def test_single_domain_legacy_migrates_without_loss(self):
        data = {"favorite_choices": {"single": [
            {"id": "m1", "label": "Model One", "detail": "D", "group": "prov"},
            {"id": "stale", "label": "Old model", "detail": "", "group": "prov"},
        ]}, "skin": "light"}
        self.prefs.write_text(json.dumps(data), encoding="utf-8")
        result = migrate_legacy_favorite_choices(self.prefs, "single", {"models": {"m1"}})
        self.assertEqual(result["migrated"], {"models": ["m1", "stale"]})
        self.assertEqual(result["archived"], [])
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "single", "models")],
                         ["m1", "stale"])
        self.assertEqual(load_legacy_favorite_choices(self.prefs, "single"), [])
        self.assertEqual(load_skin_id(self.prefs), "light")

    def test_ambiguous_or_unknown_legacy_entries_are_archived_not_guessed(self):
        data = {"favorite_choices": {"multi": [
            {"id": "m1", "label": "Model One", "detail": "", "group": "prov"},
            {"id": "j1", "label": "Job One", "detail": "", "group": "Enabled"},
            {"id": "shared-id", "label": "Ambiguous", "detail": "", "group": ""},
            {"id": "gone", "label": "Unknown", "detail": "", "group": ""},
        ]}}
        self.prefs.write_text(json.dumps(data), encoding="utf-8")
        result = migrate_legacy_favorite_choices(self.prefs, "multi", {
            "models": {"m1", "shared-id"},
            "scheduled-jobs": {"j1", "shared-id"},
        })
        self.assertEqual(result["migrated"], {"models": ["m1"], "scheduled-jobs": ["j1"]})
        self.assertEqual(sorted(result["archived"]), ["gone", "shared-id"])
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "multi", "models")],
                         ["m1"])
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "multi", "scheduled-jobs")],
                         ["j1"])
        archived = [e["id"] for e in load_legacy_favorite_choices(self.prefs, "multi")]
        self.assertEqual(sorted(archived), ["gone", "shared-id"])
        # Repeated migration with still-ambiguous entries changes nothing.
        before = self.prefs.read_text(encoding="utf-8")
        again = migrate_legacy_favorite_choices(self.prefs, "multi", {
            "models": {"m1", "shared-id"},
            "scheduled-jobs": {"j1", "shared-id"},
        })
        self.assertEqual(again["migrated"], {})
        self.assertEqual(self.prefs.read_text(encoding="utf-8"), before)

    def test_saving_domain_over_legacy_preserves_unresolved_entries(self):
        data = {"favorite_choices": {"legacy": [
            {"id": "old", "label": "Old", "detail": "", "group": ""},
        ]}}
        self.prefs.write_text(json.dumps(data), encoding="utf-8")
        save_favorite_choices(self.prefs, "legacy", [
            {"id": "new", "label": "New", "detail": "", "group": ""},
        ], "models")
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "legacy", "models")],
                         ["new"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(self.prefs, "legacy")],
                         ["old"])
        with self.assertRaises(ValueError):
            save_favorite_choices(self.prefs, "legacy", [], None)
        with self.assertRaises(ValueError):
            save_favorite_choices(self.prefs, "legacy", [], "_legacy")

    def test_favorite_text_is_control_character_sanitized(self):
        save_favorite_choices(self.prefs, "hermes", [{
            "id": "m\x1b[31m1",
            "label": "Evil\x1b[31m\u202eTitle",
            "detail": "d\x07etail",
            "group": "grp\x00",
        }], "models")
        loaded = load_favorite_choices(self.prefs, "hermes", "models")
        self.assertEqual(len(loaded), 1)
        entry = loaded[0]
        for key in ("id", "label", "detail", "group"):
            self.assertTrue(all(ch.isprintable() for ch in entry[key]), (key, entry[key]))
        self.assertEqual(entry["label"], "Evil [31m Title")
        raw = self.prefs.read_text(encoding="utf-8")
        self.assertNotIn("\x1b", raw)
        self.assertNotIn("\u202e", raw)
        self.assertNotIn("\x07", raw)

    def test_migration_overflow_is_archived_not_truncated(self):
        existing = [{"id": f"m{i}", "label": f"M{i}", "detail": "", "group": ""}
                    for i in range(100)]
        legacy = [{"id": f"l{i}", "label": f"L{i}", "detail": "", "group": ""}
                  for i in range(100)]
        self.prefs.write_text(json.dumps({
            "favorite_choices": {"hermes": legacy},
        }), encoding="utf-8")
        save_favorite_choices(self.prefs, "hermes", existing, "models")
        # Restore a legacy-shaped list plus existing domain data for the overflow test.
        data = json.loads(self.prefs.read_text(encoding="utf-8"))
        data["favorite_choices"]["hermes"] = {"models": existing, "_legacy": legacy}
        self.prefs.write_text(json.dumps(data), encoding="utf-8")
        result = migrate_legacy_favorite_choices(self.prefs, "hermes", {
            "models": {f"m{i}" for i in range(100)} | {f"l{i}" for i in range(100)},
        })
        self.assertEqual(result["migrated"], {})
        self.assertEqual(len(result["archived"]), 100)
        self.assertEqual(len(load_favorite_choices(self.prefs, "hermes", "models")), 100)
        archived = {entry["id"] for entry in load_legacy_favorite_choices(self.prefs, "hermes")}
        self.assertEqual(archived, {f"l{i}" for i in range(100)})

    def test_fallback_domain_sanitizes_invalid_action_ids(self):
        from menumenu.adapter import Action
        from menumenu.ui import PanelWindow
        weird = Action("choose model", "Choose...", kind="choice")
        domain = PanelWindow._favorite_domain(weird)
        self.assertTrue(domain.startswith("action-"))
        self.assertTrue(PanelWindow._valid_favorite_domain(domain))
        reserved = Action("_legacy", "Choose...", kind="choice")
        self.assertNotEqual(PanelWindow._favorite_domain(reserved), "_legacy")
        save_favorite_choices(self.prefs, "hermes", [
            {"id": "m1", "label": "Model", "detail": "", "group": ""},
        ], domain)
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "hermes", domain)],
                         ["m1"])


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class FavoriteUiTests(unittest.TestCase):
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
        self.directory = Path(self.temp.name)

    def make_window(self):
        class FakeFavoriteAdapter:
            def __init__(self):
                self.calls = []

            def catalog(self):
                return Catalog("favtest", (
                    Action("choose-model", "Choose model...", kind="choice",
                           favorite_domain="models"),
                    Action("favorite-model", "Use favorite model...", kind="choice",
                           favorite_domain="models", favorites_only=True),
                    Action("run-job", "Run scheduled job...", kind="choice",
                           favorite_domain="scheduled-jobs"),
                    Action("inspect-session", "Inspect session...", kind="choice"),
                ), ())

            def snapshot(self):
                return Snapshot(True, frozenset({
                    "choose-model", "favorite-model", "run-job", "inspect-session",
                }), {})

            def invoke(self, action_id):
                return Result(False, "unused")

            def choices(self, action_id):
                self.calls.append(action_id)
                if action_id in ("choose-model", "favorite-model"):
                    return (Choice("m1", "Model One", "Model detail", "prov-a"),
                            Choice("shared-id", "Shared ambiguous", "", "prov-b"))
                if action_id == "run-job":
                    return (Choice("j1", "Job One", "Job detail", "Enabled"),
                            Choice("shared-id", "Shared ambiguous", "", "Disabled"))
                return (Choice("s1", "Session One", "", "Recent"),)

            def invoke_choice(self, action_id, choice_id):
                return Result(True, f"Applied {choice_id}")

        panel = Panel("Favorite panel", "favtest", 1, (
            Group("g", "Choices", (
                Control("model", "Choose model", "action", "choose-model"),
                Control("favorite", "Use favorite", "action", "favorite-model"),
                Control("job", "Run job", "action", "run-job"),
                Control("session", "Inspect session", "action", "inspect-session"),
            )),
        )).validated()
        path = self.directory / "fav-panel.json"
        save_panel(path, panel)
        adapter = FakeFavoriteAdapter()
        window = PanelWindow(self.root, path, self.directory / "prefs.json",
                             applications=(Application("Favorite adapter", adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()
        self.adapter = adapter
        return window

    def invoke_with_dialog(self, window, control_id, *, save=None, select=None):
        calls = []

        def fake_dialog(parent, label, choices, favorites, save_favorites, *,
                        favorites_only=False):
            calls.append({"label": label, "choices": [c.id for c in choices],
                          "favorites": [c.id for c in favorites],
                          "favorites_only": favorites_only})
            if save is not None:
                save_favorites(save)
            return select

        with patch("menumenu.ui.show_choice_dialog", side_effect=fake_dialog), \
             patch("menumenu.ui.messagebox.askokcancel", return_value=True):
            window.invoke(control_id)
            self.assertTrue(window.wait_for_commands())
        return calls

    def test_ui_favorites_are_isolated_by_domain_and_shared_for_related_actions(self):
        window = self.make_window()
        model_save = [Choice("m1", "Model One", "Model detail", "prov-a"),
                      Choice("m2", "Model Two", "", "prov-b")]
        calls = self.invoke_with_dialog(window, "model", save=model_save, select=None)
        self.assertEqual(calls[0]["favorites"], [])
        job_save = [Choice("j1", "Job One", "Job detail", "Enabled")]
        calls = self.invoke_with_dialog(window, "job", save=job_save, select=None)
        self.assertEqual(calls[0]["favorites"], [])
        calls = self.invoke_with_dialog(window, "favorite", select=None)
        self.assertEqual(calls[0]["favorites"], ["m1", "m2"])
        self.assertTrue(calls[0]["favorites_only"])
        calls = self.invoke_with_dialog(window, "model", select=None)
        self.assertEqual(calls[0]["favorites"], ["m1", "m2"])
        calls = self.invoke_with_dialog(window, "job", select=None)
        self.assertEqual(calls[0]["favorites"], ["j1"])
        # Session fallback domain is keyed by its action ID, not the models/jobs.
        calls = self.invoke_with_dialog(window, "session", select=None)
        self.assertEqual(calls[0]["favorites"], [])

    def test_ui_legacy_migration_is_safe_and_ambiguous_entries_are_archived(self):
        window = self.make_window()
        prefs = window.settings_path
        prefs.write_text(json.dumps({
            "skin": "light",
            "favorite_choices": {"favtest": [
                {"id": "m1", "label": "Model One", "detail": "", "group": "prov-a"},
                {"id": "j1", "label": "Job One", "detail": "", "group": "Enabled"},
                {"id": "shared-id", "label": "Shared ambiguous", "detail": "", "group": ""},
                {"id": "gone", "label": "Unknown", "detail": "", "group": ""},
            ]},
        }), encoding="utf-8")
        calls = self.invoke_with_dialog(window, "model", select=None)
        self.assertEqual(calls[0]["favorites"], ["m1"])
        calls = self.invoke_with_dialog(window, "favorite", select=None)
        self.assertEqual(calls[0]["favorites"], ["m1"])
        calls = self.invoke_with_dialog(window, "job", select=None)
        self.assertEqual(calls[0]["favorites"], ["j1"])
        data = json.loads(prefs.read_text(encoding="utf-8"))
        self.assertEqual(data["skin"], "light")
        archived = [entry["id"] for entry in data["favorite_choices"]["favtest"]["_legacy"]]
        self.assertEqual(sorted(archived), ["gone", "shared-id"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(prefs, "favtest")],
                         ["shared-id", "gone"])

    def test_archived_legacy_entries_are_not_rescanned_on_every_dialog(self):
        window = self.make_window()
        prefs = window.settings_path
        prefs.write_text(json.dumps({
            "favorite_choices": {"favtest": [
                {"id": "shared-id", "label": "Ambiguous", "detail": "", "group": ""},
            ]},
        }), encoding="utf-8")
        self.adapter.calls.clear()
        self.invoke_with_dialog(window, "model", select=None)
        first_calls = len(self.adapter.calls)
        self.assertGreater(first_calls, 1)
        self.invoke_with_dialog(window, "model", select=None)
        self.assertEqual(len(self.adapter.calls) - first_calls, 1)
        data = json.loads(prefs.read_text(encoding="utf-8"))
        self.assertEqual([entry["id"] for entry in data["favorite_choices"]["favtest"]["_legacy"]],
                         ["shared-id"])


class HermesFavoriteDomainTests(unittest.TestCase):
    def test_hermes_choice_actions_declare_scoped_domains_with_shared_model_domain(self):
        temp = tempfile.TemporaryDirectory(dir=Path.home() / ".cache")
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        os.chmod(home, 0o700)
        adapter = HermesAdapter(hermes_home=home, binary=home / "missing",
                                auto_refresh_models=False,
                                auto_refresh_activity=False,
                                auto_refresh_usage=False,
                                auto_refresh_jobs=False,
                                auto_refresh_profiles=False,
                                auto_refresh_skills=False,
                                auto_refresh_tools=False,
                                auto_refresh_mcp=False,
                                auto_refresh_sessions=False)
        catalog = adapter.catalog()
        actions = {action.id: action for action in catalog.actions}
        expect = {
            "hermes.chooseDefaultModel": "models",
            "hermes.chooseFavoriteModel": "models",
            "hermes.enableScheduledJob": "scheduled-jobs",
            "hermes.disableScheduledJob": "scheduled-jobs",
            "hermes.runScheduledJobNow": "scheduled-jobs",
            "hermes.selectSession": "sessions",
            "hermes.resumeSession": "sessions",
            "hermes.selectProfile": "profiles",
            "hermes.selectSkill": "skills",
            "hermes.enableSkill": "skills",
            "hermes.disableSkill": "skills",
            "hermes.selectTool": "tools",
            "hermes.enableTool": "tools",
            "hermes.disableTool": "tools",
            "hermes.selectMcpServer": "mcp-servers",
            "hermes.enableMcpServer": "mcp-servers",
            "hermes.disableMcpServer": "mcp-servers",
        }
        for action_id, domain in expect.items():
            self.assertEqual(actions[action_id].favorite_domain, domain, action_id)
        self.assertEqual(actions["hermes.chooseDefaultModel"].favorite_domain,
                         actions["hermes.chooseFavoriteModel"].favorite_domain)
        self.assertNotEqual(actions["hermes.chooseDefaultModel"].favorite_domain,
                            actions["hermes.runScheduledJobNow"].favorite_domain)
