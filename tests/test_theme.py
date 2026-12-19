"""Local optional playback without an audio device or copyrighted recording."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from menumenu.theme import ThemePlayer


class ThemeTests(unittest.TestCase):
    def test_install_and_play_file(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.mp3"
            source.write_bytes(b"test fixture")
            player = ThemePlayer(Path(temp) / "config" / "menu-menu.mp3")
            player.install(source)
            self.assertEqual(player.path.read_bytes(), source.read_bytes())
            with patch("menumenu.theme.shutil.which", side_effect=lambda name: "/usr/bin/ffplay" if name == "ffplay" else None), \
                 patch("menumenu.theme.subprocess.Popen") as launch:
                child = Mock()
                child.poll.return_value = None
                launch.return_value = child
                player.play()
                self.assertTrue(player.playing)
                player.play()
                launch.assert_called_once()
                self.assertEqual(launch.call_args.args[0][-1], str(player.path))
                player.stop()
                child.terminate.assert_called_once()
                self.assertFalse(player.playing)

    def test_missing_file_and_player_do_not_launch(self):
        with tempfile.TemporaryDirectory() as temp:
            player = ThemePlayer(Path(temp) / "menu-menu.mp3")
            with patch("menumenu.theme.shutil.which", return_value=None), \
                 patch("menumenu.theme.subprocess.Popen") as launch:
                with self.assertRaises(FileNotFoundError):
                    player.play()
                player.path.write_bytes(b"fixture")
                with self.assertRaises(RuntimeError):
                    player.play()
                launch.assert_not_called()
