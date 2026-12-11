from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from menumenu.model import DocumentError, Panel, Control
from menumenu.runtime import Runtime
from menumenu.simulator import Simulator, demo_panel
from menumenu.storage import default_path, load_panel, save_panel


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.panel = demo_panel()

    def test_roundtrip(self):
        self.assertEqual(self.panel, Panel.from_dict(json.loads(json.dumps(self.panel.to_dict()))))

    def test_schema_version(self):
        for version in (0, 2, True, "1"):
            with self.subTest(version=version), self.assertRaises(DocumentError):
                Panel.from_dict(dict(self.panel.to_dict(), schema_version=version))

    def test_columns(self):
        for value in (0, 9, True, 2.0, "2"):
            with self.subTest(value=value), self.assertRaises(DocumentError):
                Panel.from_dict(dict(self.panel.to_dict(), columns=value))

    def test_unknown_fields_rejected(self):
        with self.assertRaises(DocumentError):
            Panel.from_dict(dict(self.panel.to_dict(), script="not executable"))

    def test_duplicate_ids(self):
        raw = self.panel.to_dict()
        raw["groups"][1]["controls"][0]["id"] = "start-button"
        with self.assertRaises(DocumentError):
            Panel.from_dict(raw)

    def test_duplicate_group_and_control_id(self):
        raw = self.panel.to_dict()
        raw["groups"][0]["id"] = "start-button"
        with self.assertRaises(DocumentError):
            Panel.from_dict(raw)

    def test_invalid_kind(self):
        raw = self.panel.to_dict()
        raw["groups"][0]["controls"][0]["kind"] = "shell"
        with self.assertRaises(DocumentError):
            Panel.from_dict(raw)

    def test_invalid_labels(self):
        for label in ("", " ", None, 2, "a" * 121):
            with self.subTest(label=label), self.assertRaises(DocumentError):
                self.panel.add_group(label)

    def test_group_order(self):
        edited = self.panel.move_group("status", -1)
        self.assertEqual([g.id for g in edited.groups], ["status", "operation"])
        self.assertEqual([g.id for g in self.panel.groups], ["operation", "status"])

    def test_control_order(self):
        edited = self.panel.move_control("operation", "reset-button", -1)
        self.assertEqual([c.id for c in edited.group("operation").controls],
                         ["start-button", "reset-button", "complete-button"])

    def test_move_at_boundary(self):
        self.assertEqual(self.panel.move_group("operation", -1), self.panel)
        self.assertEqual(self.panel.move_control("operation", "reset-button", 1), self.panel)

    def test_move_invalid_id(self):
        with self.assertRaises(DocumentError):
            self.panel.move_group("missing", 1)

    def test_rename_keeps_id_and_binding(self):
        control = self.panel.group("operation").controls[0]
        changed = replace(control, label="Begin")
        edited = self.panel.edit_control("operation", changed)
        self.assertEqual(edited.group("operation").controls[0], changed)
        self.assertEqual(control.label, "Start")

    def test_add_and_transfer(self):
        edited = self.panel.add_group("Custom")
        group = edited.groups[-1]
        edited = edited.add_control(group.id, "Run counter", "indicator", "runs")
        control = edited.group(group.id).controls[-1]
        moved = edited.transfer_control(group.id, control.id, "status")
        self.assertEqual(moved.group(group.id).controls, ())
        self.assertEqual(moved.group("status").controls[-1], control)

    def test_remove_group_does_not_mutate_original(self):
        edited = self.panel.remove_group("operation")
        self.assertEqual([g.id for g in edited.groups], ["status"])
        self.assertEqual(len(self.panel.groups), 2)

    def test_remove_control(self):
        edited = self.panel.remove_control("operation", "start-button")
        self.assertEqual(len(edited.group("operation").controls), 2)
        with self.assertRaises(DocumentError):
            edited.remove_control("operation", "start-button")

    def test_group_limit(self):
        raw = self.panel.to_dict()
        raw["groups"] = [{"id": str(i), "label": "Group", "controls": []} for i in range(41)]
        with self.assertRaises(DocumentError):
            Panel.from_dict(raw)

    def test_total_control_limit(self):
        raw = self.panel.to_dict()
        for g in raw["groups"]:
            g["controls"] = [{"id": f'{g["id"]}-{i}', "label": "Action", "kind": "action", "binding": "start"}
                             for i in range(101)]
        with self.assertRaises(DocumentError):
            Panel.from_dict(raw)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.sim = Simulator()
        self.runtime = Runtime(self.sim)
        self.panel = demo_panel()

    def test_state_cycle_and_stable_order(self):
        expected_ids = list(self.runtime.display(self.panel))
        original = self.panel.to_dict()
        for action, expected in (("start-button", "Running"), ("complete-button", "Completed"), ("reset-button", "Idle")):
            self.assertTrue(self.runtime.invoke(self.panel, action).ok)
            result = self.runtime.display(self.panel)
            self.assertEqual(result["phase-field"].value, expected)
            self.assertEqual(list(result), expected_ids)
            self.assertEqual(self.panel.to_dict(), original)
        self.assertEqual(self.runtime.display(self.panel)["runs-field"].value, "1")

    def test_unavailable_action_rejected(self):
        self.assertFalse(self.runtime.invoke(self.panel, "complete-button").ok)
        self.assertEqual(self.sim.phase, "Idle")

    def test_disconnect_keeps_controls(self):
        ids = list(self.runtime.display(self.panel))
        self.sim.connected = False
        state = self.runtime.display(self.panel)
        self.assertEqual(list(state), ids)
        self.assertFalse(state["start-button"].enabled)
        self.assertEqual(state["phase-field"].value, "Unavailable")
        self.assertFalse(self.runtime.invoke(self.panel, "start-button").ok)
        self.sim.connected = True
        self.assertTrue(self.runtime.display(self.panel)["start-button"].enabled)

    def test_mismatch_adapter_is_disabled(self):
        unknown = replace(self.panel, adapter_id="external")
        self.assertFalse(self.runtime.display(unknown)["start-button"].enabled)
        self.assertFalse(self.runtime.invoke(unknown, "start-button").ok)

    def test_unknown_binding_is_disabled(self):
        edited = self.panel.edit_control("operation", Control("start-button", "Missing", "action", "unknown"))
        self.assertFalse(self.runtime.display(edited)["start-button"].enabled)
        self.assertFalse(self.runtime.invoke(edited, "start-button").ok)

    def test_indicator_never_executes(self):
        self.assertFalse(self.runtime.invoke(self.panel, "phase-field").ok)
        self.assertFalse(self.runtime.invoke(self.panel, "missing").ok)

    def test_simulator_checks_its_own_state(self):
        self.assertFalse(self.sim.invoke("complete").ok)
        self.sim.connected = False
        self.assertFalse(self.sim.invoke("start").ok)

    def test_multiple_buttons_can_bind_one_action(self):
        duplicated = self.panel.add_control("status", "Start too", "action", "start")
        control = duplicated.group("status").controls[-1]
        self.assertTrue(self.runtime.display(duplicated)[control.id].enabled)
        self.assertTrue(self.runtime.invoke(duplicated, control.id).ok)
        self.assertFalse(self.runtime.display(duplicated)["start-button"].enabled)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "nested" / "panel.json"

    def test_atomic_save_and_read(self):
        original = demo_panel()
        save_panel(self.path, original)
        changed = original.add_group("More")
        save_panel(self.path, changed)
        self.assertEqual(load_panel(self.path), changed)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_invalid_save_preserves_previous_file(self):
        original = demo_panel()
        save_panel(self.path, original)
        with self.assertRaises(DocumentError):
            save_panel(self.path, replace(original, columns=0))
        self.assertEqual(load_panel(self.path), original)

    def test_bad_json_rejected(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b'{"broken":')
        with self.assertRaises(DocumentError):
            load_panel(self.path)

    def test_size_limit(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b' ' * (512 * 1024 + 1))
        with self.assertRaises(DocumentError):
            load_panel(self.path)

    def test_xdg_config(self):
        with patch.dict("os.environ", {"XDG_CONFIG_HOME": self.tmp.name}):
            self.assertEqual(default_path(), Path(self.tmp.name) / "menumenu" / "panel.json")

    def test_relative_xdg_ignored(self):
        with patch.dict("os.environ", {"XDG_CONFIG_HOME": "relative"}):
            self.assertEqual(default_path(), Path.home() / ".config" / "menumenu" / "panel.json")


if __name__ == "__main__":
    unittest.main()
