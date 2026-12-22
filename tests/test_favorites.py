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
                              load_skin_id, load_unmigrated_favorite_choices,
                              migrate_legacy_favorite_choices,
                              save_favorite_choices, save_panel, save_skin_id)
from menumenu_hermes.adapter import HermesAdapter
from menumenu_hermes import resources as hermes_resources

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

    def test_unavailable_inventory_preserves_legacy_and_never_guesses_absence(self):
        data = {
            "skin": "light",
            "favorite_choices": {"work": [
                {"id": "work", "label": "Work", "detail": "", "group": ""},
                {"id": "private", "label": "Private", "detail": "", "group": ""},
            ]},
            "other": {"keep": True},
        }
        self.prefs.write_text(json.dumps(data), encoding="utf-8")
        before = self.prefs.read_text(encoding="utf-8")
        result = migrate_legacy_favorite_choices(self.prefs, "work", {
            "profiles": {"work", "private"},
            "tools": None,
        })
        self.assertFalse(result["complete"])
        self.assertEqual(result["migrated"], {})
        self.assertEqual(result["archived"], [])
        self.assertEqual(result["pending"], ["work", "private"])
        self.assertEqual(result["unavailable"], ["tools"])
        self.assertEqual(self.prefs.read_text(encoding="utf-8"), before)
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(self.prefs, "work")],
                         ["work", "private"])
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(self.prefs, "work")],
                         ["work", "private"])
        self.assertEqual(load_skin_id(self.prefs), "light")
        raw = json.loads(self.prefs.read_text(encoding="utf-8"))
        self.assertEqual(raw["other"], {"keep": True})
        self.assertEqual(raw["favorite_choices"]["work"], data["favorite_choices"]["work"])

    def test_unavailable_inventory_preserves_existing_domain_favorites(self):
        data = {"skin": "dark", "favorite_choices": {"work": {
            "profiles": [{"id": "existing", "label": "Existing", "detail": "", "group": ""}],
            "_legacy": [{"id": "work", "label": "Work", "detail": "", "group": ""}],
            "unrecognized": {"keep": True},
        }}}
        self.prefs.write_text(json.dumps(data), encoding="utf-8")
        before = self.prefs.read_text(encoding="utf-8")
        result = migrate_legacy_favorite_choices(self.prefs, "work", {
            "profiles": {"existing", "work"},
            "tools": None,
        })
        self.assertFalse(result["complete"])
        self.assertEqual(result["pending"], ["work"])
        self.assertEqual(self.prefs.read_text(encoding="utf-8"), before)
        self.assertEqual([e["id"] for e in load_favorite_choices(self.prefs, "work", "profiles")],
                         ["existing"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(self.prefs, "work")],
                         ["work"])

    def test_valid_empty_inventory_differs_from_unavailable_inventory(self):
        entries = [{"id": "work", "label": "Work", "detail": "", "group": ""}]
        for empty in (set(), [], ()):
            with self.subTest(empty=empty):
                self.prefs.write_text(json.dumps({
                    "favorite_choices": {"work": entries},
                }), encoding="utf-8")
                result = migrate_legacy_favorite_choices(self.prefs, "work", {
                    "profiles": {"work"},
                    "tools": empty,
                })
                self.assertTrue(result["complete"])
                self.assertEqual(result["unavailable"], [])
                self.assertEqual(result["migrated"], {"profiles": ["work"]})
                self.assertEqual(result["pending"], [])
                self.assertEqual([e["id"] for e in load_favorite_choices(
                    self.prefs, "work", "profiles")], ["work"])
                self.assertEqual(load_legacy_favorite_choices(self.prefs, "work"), [])

    def test_deferred_migration_recovers_without_guessing_ambiguous_entry(self):
        entries = [{"id": "work", "label": "Work", "detail": "", "group": ""}]
        self.prefs.write_text(json.dumps({
            "skin": "light",
            "favorite_choices": {"work": entries},
        }), encoding="utf-8")
        first = migrate_legacy_favorite_choices(self.prefs, "work", {
            "profiles": {"work"},
            "tools": None,
        })
        self.assertFalse(first["complete"])
        self.assertEqual(load_legacy_favorite_choices(self.prefs, "work")[0]["id"], "work")
        second = migrate_legacy_favorite_choices(self.prefs, "work", {
            "profiles": {"work"},
            "tools": {"work"},
        })
        self.assertTrue(second["complete"])
        self.assertEqual(second["migrated"], {})
        self.assertEqual(second["archived"], ["work"])
        self.assertEqual(load_favorite_choices(self.prefs, "work", "profiles"), [])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(self.prefs, "work")],
                         ["work"])
        self.assertEqual(load_skin_id(self.prefs), "light")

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

    def make_work_window(self):
        class WorkAdapter:
            def __init__(self):
                self.calls = []
                self.profile_choices = (
                    Choice("work", "Work profile", "", "Profiles"),
                    Choice("other", "Other profile", "", "Profiles"),
                )
                self.tool_choices = (Choice("work", "Work tool", "", "Tools"),)
                self.fail_actions = {"enable-tool"}

            def catalog(self):
                return Catalog("worktest", (
                    Action("choose-profile", "Choose profile...", kind="choice",
                           favorite_domain="profiles"),
                    Action("enable-tool", "Enable tool...", kind="choice",
                           favorite_domain="tools"),
                    Action("disable-tool", "Disable tool...", kind="choice",
                           favorite_domain="tools"),
                ), ())

            def snapshot(self):
                return Snapshot(True, frozenset({
                    "choose-profile", "enable-tool", "disable-tool",
                }), {})

            def invoke(self, action_id):
                return Result(False, "unused")

            def choices(self, action_id):
                self.calls.append(action_id)
                if action_id in self.fail_actions:
                    raise TimeoutError("inventory timed out")
                if action_id == "choose-profile":
                    return self.profile_choices
                if action_id == "enable-tool":
                    return self.tool_choices
                return ()

            def invoke_choice(self, action_id, choice_id):
                return Result(True, f"Applied {choice_id}")

        panel = Panel("Work panel", "worktest", 1, (
            Group("g", "Choices", (
                Control("profile", "Choose profile", "action", "choose-profile"),
            )),
        )).validated()
        path = self.directory / "work-panel.json"
        save_panel(path, panel)
        adapter = WorkAdapter()
        window = PanelWindow(self.root, path, self.directory / "work-prefs.json",
                             applications=(Application("Work adapter", adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()
        return window, adapter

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

    def test_ui_partial_inventory_failure_preserves_legacy_and_recovers_ambiguous(self):
        window, adapter = self.make_work_window()
        prefs = window.settings_path
        prefs.write_text(json.dumps({
            "skin": "light",
            "favorite_choices": {"worktest": [
                {"id": "work", "label": "Work", "detail": "", "group": ""},
            ]},
        }), encoding="utf-8")
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], [])
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(prefs, "worktest")],
                         ["work"])
        self.assertEqual(load_favorite_choices(prefs, "worktest", "profiles"), [])
        self.assertEqual(load_favorite_choices(prefs, "worktest", "tools"), [])
        self.assertEqual(load_skin_id(prefs), "light")

        # A later dialog retries only the unavailable domain; the successful
        # profiles inventory stays cached instead of being rescanned.
        adapter.calls.clear()
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], [])
        self.assertEqual(adapter.calls, ["enable-tool", "choose-profile"])
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(prefs, "worktest")],
                         ["work"])

        # Saving an explicit domain favorite while migration is deferred must
        # preserve the legacy entry, the new favorite and unrelated prefs.
        existing = [Choice("existing", "Existing profile", "", "Profiles")]
        self.invoke_with_dialog(window, "profile", save=existing, select=None)
        self.assertEqual([e["id"] for e in load_favorite_choices(
            prefs, "worktest", "profiles")], ["existing"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(prefs, "worktest")],
                         ["work"])
        self.assertEqual(load_skin_id(prefs), "light")

        # Recovery: the tools inventory becomes available and also offers
        # "work"; it is ambiguous, so it is archived rather than migrated.
        adapter.fail_actions = set()
        adapter.tool_choices = (
            Choice("work", "Work tool", "", "Tools"),
            Choice("tool-only", "Tool only", "", "Tools"),
        )
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], ["existing"])
        self.assertEqual([e["id"] for e in load_favorite_choices(
            prefs, "worktest", "profiles")], ["existing"])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(prefs, "worktest")],
                         ["work"])
        self.assertEqual(load_skin_id(prefs), "light")

        # Completed migration is not rescanned on the next dialog.
        adapter.calls.clear()
        self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(adapter.calls, ["choose-profile"])

    def test_ui_partial_failure_recovers_when_later_inventory_is_valid_empty(self):
        window, adapter = self.make_work_window()
        prefs = window.settings_path
        prefs.write_text(json.dumps({
            "skin": "light",
            "favorite_choices": {"worktest": [
                {"id": "work", "label": "Work", "detail": "", "group": ""},
            ]},
        }), encoding="utf-8")
        self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(prefs, "worktest")],
                         ["work"])

        # Both tools actions now succeed with a valid empty inventory; that is
        # evidence of absence, so "work" migrates uniquely to profiles.
        adapter.fail_actions = set()
        adapter.tool_choices = ()
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], ["work"])
        self.assertEqual([e["id"] for e in load_favorite_choices(
            prefs, "worktest", "profiles")], ["work"])
        self.assertEqual(load_legacy_favorite_choices(prefs, "worktest"), [])
        self.assertEqual(load_skin_id(prefs), "light")

        adapter.calls.clear()
        self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(adapter.calls, ["choose-profile"])

    def test_ui_one_failed_action_makes_whole_domain_inventory_unavailable(self):
        window, adapter = self.make_work_window()
        prefs = window.settings_path
        prefs.write_text(json.dumps({
            "favorite_choices": {"worktest": [
                {"id": "work", "label": "Work", "detail": "", "group": ""},
            ]},
        }), encoding="utf-8")
        # enable-tool offers "work", but disable-tool raises: the tools domain
        # is incomplete and must not be treated as not containing "work".
        adapter.fail_actions = {"disable-tool"}
        adapter.tool_choices = (Choice("work", "Work tool", "", "Tools"),)
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], [])
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(prefs, "worktest")],
                         ["work"])
        self.assertEqual(load_favorite_choices(prefs, "worktest", "profiles"), [])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(prefs, "worktest")],
                         ["work"])
        # The successful enable-tool result is cached; only the failed action
        # is retried on the next dialog (besides loading the dialog itself).
        adapter.calls.clear()
        self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(adapter.calls, ["disable-tool", "choose-profile"])

    def test_ui_hermes_real_inventory_unavailable_defers_and_recovers_ambiguous(self):
        home = self.directory / "hermes-home"
        home.mkdir(mode=0o700)
        (home / "config.yaml").write_text(
            "model:\n  default: model-one\n  provider: prov-one\n", encoding="utf-8")
        (home / "config.yaml").chmod(0o600)
        work = home / "profiles" / "work"
        work.mkdir(parents=True, mode=0o700)
        (work / "config.yaml").write_text(
            "model:\n  default: model-two\n  provider: prov-two\n", encoding="utf-8")
        (work / "config.yaml").chmod(0o600)
        adapter = HermesAdapter(
            home, binary=home / "missing", auto_refresh_models=False,
            auto_refresh_activity=False, auto_refresh_usage=False,
            auto_refresh_jobs=False, auto_refresh_profiles=False,
            auto_refresh_skills=False, auto_refresh_tools=False,
            auto_refresh_mcp=False, auto_refresh_sessions=False)
        self.addCleanup(adapter.wait_for_background_workers)
        adapter._profiles_worker()
        adapter.snapshot = lambda: Snapshot(True, frozenset({"hermes.selectProfile"}), {})
        panel = Panel("Hermes favorites", "hermes", 1, (
            Group("g", "Choices", (
                Control("profile", "Choose profile", "action", "hermes.selectProfile"),
            )),
        )).validated()
        path = self.directory / "hermes-panel.json"
        save_panel(path, panel)
        prefs = self.directory / "hermes-prefs.json"
        prefs.write_text(json.dumps({
            "skin": "light",
            "favorite_choices": {"hermes": [
                {"id": "work", "label": "Work", "detail": "", "group": ""},
            ]},
        }), encoding="utf-8")
        window = PanelWindow(self.root, path, prefs,
                             applications=(Application("Hermes adapter", adapter),))
        self.addCleanup(window.shutdown)
        self.assertTrue(window.wait_for_status())
        window.open_personal_panel()

        # The real Hermes tools inventory is not loaded yet: its () must be
        # treated as unavailable, not as evidence that "work" is absent.
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], [])
        self.assertEqual([e["id"] for e in load_unmigrated_favorite_choices(prefs, "hermes")],
                         ["work"])
        self.assertEqual(load_favorite_choices(prefs, "hermes", "profiles"), [])
        self.assertEqual(load_skin_id(prefs), "light")

        # Recover the real Hermes tools inventory through its actual parser
        # state transition. Both domains now offer "work" -> archive ambiguous.
        tools_state = hermes_resources.parse_tools_output(
            "Built-in toolsets\n✓ enabled work Work tools\n", "default")
        self.assertTrue(tools_state["available"])
        adapter._apply_tools_state(tools_state)
        calls = self.invoke_with_dialog(window, "profile", select=None)
        self.assertEqual(calls[0]["favorites"], [])
        self.assertEqual(load_favorite_choices(prefs, "hermes", "profiles"), [])
        self.assertEqual([e["id"] for e in load_legacy_favorite_choices(prefs, "hermes")],
                         ["work"])
        self.assertEqual(load_skin_id(prefs), "light")


class HermesChoiceInventoryTests(unittest.TestCase):
    ALL_CHOICE_ACTIONS = (
        "hermes.chooseDefaultModel", "hermes.chooseFavoriteModel",
        "hermes.enableScheduledJob", "hermes.disableScheduledJob",
        "hermes.runScheduledJobNow", "hermes.selectSession", "hermes.resumeSession",
        "hermes.selectProfile", "hermes.selectSkill", "hermes.enableSkill",
        "hermes.disableSkill", "hermes.selectTool", "hermes.enableTool",
        "hermes.disableTool", "hermes.selectMcpServer", "hermes.enableMcpServer",
        "hermes.disableMcpServer",
    )

    def make_adapter(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        os.chmod(home, 0o700)
        adapter = HermesAdapter(
            home, binary=home / "missing", auto_refresh_models=False,
            auto_refresh_activity=False, auto_refresh_usage=False,
            auto_refresh_jobs=False, auto_refresh_profiles=False,
            auto_refresh_skills=False, auto_refresh_tools=False,
            auto_refresh_mcp=False, auto_refresh_sessions=False)
        self.addCleanup(adapter.wait_for_background_workers)
        return adapter, home

    def test_all_hermes_choice_inventories_are_unavailable_before_loading(self):
        adapter, _home = self.make_adapter()
        for action_id in self.ALL_CHOICE_ACTIONS:
            with self.subTest(action_id=action_id):
                inventory = adapter.choice_inventory(action_id)
                self.assertFalse(inventory.available)
                self.assertFalse(inventory.complete)
                self.assertEqual(inventory.choices, ())
                # Existing normal dialog behavior for unavailable state stays ().
                self.assertEqual(adapter.choices(action_id), ())

    def test_tools_inventory_loading_unavailable_truncated_and_recovery(self):
        adapter, _home = self.make_adapter()
        state = hermes_resources.parse_tools_output(
            "Built-in toolsets\n✓ enabled web Web search\n", "default")
        self.assertTrue(state["available"])
        adapter._apply_tools_state(state)
        selected = adapter.choice_inventory("hermes.selectTool")
        self.assertTrue(selected.available)
        self.assertTrue(selected.complete)
        self.assertEqual([choice.id for choice in selected.choices], ["web"])
        self.assertEqual(selected.choices, adapter.choices("hermes.selectTool"))
        # Enabled-only web means enableTool has a valid empty inventory, not
        # an unavailable one; normal choices is still ().
        empty = adapter.choice_inventory("hermes.enableTool")
        self.assertTrue(empty.available)
        self.assertTrue(empty.complete)
        self.assertEqual(empty.choices, ())
        self.assertEqual(adapter.choices("hermes.enableTool"), ())

        with adapter._tools_lock:
            adapter._tools_loading = True
        loading = adapter.choice_inventory("hermes.selectTool")
        self.assertFalse(loading.available)
        self.assertFalse(loading.complete)
        # Normal dialog behavior still exposes the previous cached choices.
        self.assertEqual([choice.id for choice in loading.choices], ["web"])
        self.assertEqual(adapter.choices("hermes.selectTool"), loading.choices)
        with adapter._tools_lock:
            adapter._tools_loading = False

        adapter._apply_tools_state({"available": False, "rows": (), "values": {},
                                    "truncated": False})
        failed = adapter.choice_inventory("hermes.selectTool")
        self.assertFalse(failed.available)
        self.assertFalse(failed.complete)
        self.assertEqual(failed.choices, ())

        adapter._apply_tools_state(state)
        recovered = adapter.choice_inventory("hermes.selectTool")
        self.assertTrue(recovered.available)
        self.assertTrue(recovered.complete)
        self.assertEqual([choice.id for choice in recovered.choices], ["web"])

        lines = ["Built-in toolsets"] + [
            f"✓ enabled tool{i} Description" for i in range(hermes_resources.MAX_TOOLSETS + 2)
        ]
        truncated_state = hermes_resources.parse_tools_output("\n".join(lines), "default")
        self.assertTrue(truncated_state["truncated"])
        self.assertEqual(len(truncated_state["rows"]), hermes_resources.MAX_TOOLSETS)
        adapter._apply_tools_state(truncated_state)
        truncated = adapter.choice_inventory("hermes.selectTool")
        self.assertTrue(truncated.available)
        self.assertFalse(truncated.complete)
        self.assertEqual(truncated.choices, adapter.choices("hermes.selectTool"))

    def test_profiles_models_resources_sessions_and_jobs_inventory_states(self):
        adapter, home = self.make_adapter()
        (home / "config.yaml").write_text(
            "model:\n  default: model-one\n  provider: prov-one\n", encoding="utf-8")
        (home / "config.yaml").chmod(0o600)
        work = home / "profiles" / "work"
        work.mkdir(parents=True, mode=0o700)
        (work / "config.yaml").write_text(
            "model:\n  default: model-two\n  provider: prov-two\n", encoding="utf-8")
        (work / "config.yaml").chmod(0o600)
        adapter._profiles_worker()
        profiles = adapter.choice_inventory("hermes.selectProfile")
        self.assertTrue(profiles.available)
        self.assertTrue(profiles.complete)
        self.assertEqual({choice.id for choice in profiles.choices}, {"default", "work"})
        with adapter._profiles_lock:
            adapter._profiles_loading = True
        loading_profiles = adapter.choice_inventory("hermes.selectProfile")
        self.assertFalse(loading_profiles.available)
        self.assertFalse(loading_profiles.complete)
        self.assertEqual({choice.id for choice in loading_profiles.choices},
                         {"default", "work"})
        self.assertEqual(adapter.choices("hermes.selectProfile"), loading_profiles.choices)
        with adapter._profiles_lock:
            adapter._profiles_loading = False

        # Model inventory needs loaded config probes and readable cache files.
        with adapter._model_lock:
            adapter._model_loaded = True
            adapter._model_loading = False
            adapter._model_values = {"hermes_default_model": "Not set",
                                     "hermes_provider": "Not set"}
        missing_cache = adapter.choice_inventory("hermes.chooseDefaultModel")
        self.assertFalse(missing_cache.available)
        self.assertFalse(missing_cache.complete)
        cache = home / "cache"
        cache.mkdir(mode=0o700)
        for name in ("model_catalog.json", "provider_models_cache.json"):
            path = (cache if name == "model_catalog.json" else home) / name
            path.write_text("{}", encoding="utf-8")
            path.chmod(0o600)
        models = adapter.choice_inventory("hermes.chooseDefaultModel")
        self.assertTrue(models.available)
        self.assertTrue(models.complete)
        self.assertEqual(models.choices, ())
        (home / "provider_models_cache.json").unlink()
        model_recovery = adapter.choice_inventory("hermes.chooseDefaultModel")
        self.assertFalse(model_recovery.available)
        self.assertFalse(model_recovery.complete)

        adapter._apply_skills_state({"available": True, "rows": (),
                                     "disabled_state": "unavailable",
                                     "truncated": False, "values": {}})
        skills_unknown = adapter.choice_inventory("hermes.selectSkill")
        self.assertTrue(skills_unknown.available)
        self.assertFalse(skills_unknown.complete)
        adapter._apply_skills_state({"available": True, "rows": (),
                                     "disabled_state": "ok",
                                     "truncated": False, "values": {}})
        skills_empty = adapter.choice_inventory("hermes.selectSkill")
        self.assertTrue(skills_empty.available)
        self.assertTrue(skills_empty.complete)
        self.assertEqual(skills_empty.choices, ())
        adapter._apply_mcp_state({"available": True, "rows": (), "truncated": True,
                                  "values": {}})
        mcp_truncated = adapter.choice_inventory("hermes.selectMcpServer")
        self.assertTrue(mcp_truncated.available)
        self.assertFalse(mcp_truncated.complete)

        with adapter._sessions_lock:
            adapter._sessions_loaded = True
            adapter._sessions_available = True
            adapter._sessions_loading = False
            adapter._sessions_catalog = ()
            adapter._sessions_total = 0
            adapter._sessions_truncated = 0
            adapter._sessions_active_state = "ok"
            adapter._sessions_active_ids = set()
        sessions_empty = adapter.choice_inventory("hermes.selectSession")
        self.assertTrue(sessions_empty.available)
        self.assertTrue(sessions_empty.complete)
        self.assertEqual(sessions_empty.choices, ())
        with adapter._sessions_lock:
            adapter._sessions_total = 1
        sessions_truncated = adapter.choice_inventory("hermes.selectSession")
        self.assertTrue(sessions_truncated.available)
        self.assertFalse(sessions_truncated.complete)
        with patch("menumenu_hermes.adapter._read_active_sessions", return_value=("ok", {})):
            with patch.object(adapter, "_resolve_terminal_info",
                              return_value=("xterm", "xterm")):
                resume_missing = adapter.choice_inventory("hermes.resumeSession")
                self.assertTrue(resume_missing.available)
                self.assertFalse(resume_missing.complete)

        with adapter._jobs_lock:
            adapter._jobs_loaded = True
            adapter._jobs_available = True
            adapter._jobs_loading = False
            adapter._jobs_catalog = ()
            adapter._jobs_total = 0
            adapter._jobs_truncated = 0
            adapter._jobs_invalid = 0
        jobs_empty = adapter.choice_inventory("hermes.enableScheduledJob")
        self.assertTrue(jobs_empty.available)
        self.assertTrue(jobs_empty.complete)
        self.assertEqual(jobs_empty.choices, ())
        with adapter._jobs_lock:
            adapter._jobs_truncated = 1
        jobs_truncated = adapter.choice_inventory("hermes.enableScheduledJob")
        self.assertTrue(jobs_truncated.available)
        self.assertFalse(jobs_truncated.complete)


class HermesFavoriteDomainTests(unittest.TestCase):
    def test_hermes_choice_actions_declare_scoped_domains_with_shared_model_domain(self):
        temp = tempfile.TemporaryDirectory()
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
