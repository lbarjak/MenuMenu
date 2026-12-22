"""Release-candidate metadata consistency checks."""

import json
from pathlib import Path
import unittest

from menumenu import __version__


class ReleaseMetadataTests(unittest.TestCase):
    def test_desktop_and_bridge_release_candidate_versions_match(self):
        root = Path(__file__).resolve().parents[1]
        manifest = json.loads(
            (root / "menumenu_vscode" / "extension" / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(__version__, "0.3.0")
        self.assertEqual(manifest["version"], __version__)
        self.assertEqual(manifest["publisher"], "menumenu")
        self.assertEqual(manifest["name"], "menumenu-bridge")


if __name__ == "__main__":
    unittest.main()
