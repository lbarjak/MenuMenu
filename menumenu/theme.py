"""Optional local theme playback. No recording is distributed with MenuMenu."""

from pathlib import Path
import os
import shutil
import subprocess
import tempfile


class ThemePlayer:
    def __init__(self, path: Path):
        self.path = path
        self.process: subprocess.Popen | None = None

    def install(self, source: Path):
        """Copy a user-selected MP3 to private application configuration."""
        if source.suffix.lower() != ".mp3" or not source.is_file():
            raise ValueError("Select an existing MP3 file.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as out:
                name = Path(out.name)
                with source.open("rb") as stream:
                    shutil.copyfileobj(stream, out)
            os.replace(name, self.path)
        finally:
            if name is not None:
                name.unlink(missing_ok=True)

    @property
    def playing(self):
        return self.process is not None and self.process.poll() is None

    def play(self):
        if self.playing:
            return
        if not self.path.is_file():
            raise FileNotFoundError("Choose an MP3 file first.")
        ffplay = shutil.which("ffplay")
        mpv = shutil.which("mpv")
        if ffplay:
            command = [ffplay, "-nodisp", "-autoexit", "-loglevel", "error", "-i", str(self.path)]
        elif mpv:
            command = [mpv, "--no-video", "--really-quiet", "--", str(self.path)]
        else:
            raise RuntimeError("Install FFmpeg (ffplay) or mpv to play the theme.")
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self):
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            except ProcessLookupError:
                process.wait()
