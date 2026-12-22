"""Recording the whole screen with ffmpeg (optional, used for the Day 2 video).

This is separate from session recording: session recording saves what the remote browser did
(as a Playwright trace in Azure); this saves what was on this PC's screen, terminal included.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time


class ScreenRecorder:
    """Records the desktop to an MP4 file while a run is going.

    Args:
        video_file: Where to save the recording.
        frames_per_second: 15 is plenty for terminal and browser text and keeps files small.
    """

    def __init__(self, video_file: str, frames_per_second: int = 15):
        self.video_file = video_file
        self.frames_per_second = frames_per_second
        self.ffmpeg = None

    @staticmethod
    def find_ffmpeg() -> str | None:
        """Find ffmpeg.exe: on PATH, or where winget installs it. None if it isn't installed."""
        on_path = shutil.which("ffmpeg")
        if on_path:
            return on_path
        winget_folder = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet")
        link = os.path.join(winget_folder, "Links", "ffmpeg.exe")
        if os.path.exists(link):
            return link
        for folder, _subfolders, files in os.walk(os.path.join(winget_folder, "Packages")):
            if "ffmpeg.exe" in files:
                return os.path.join(folder, "ffmpeg.exe")
        return None

    def start(self) -> bool:
        """Start recording. Returns False (and records nothing) if ffmpeg isn't installed."""
        ffmpeg_path = self.find_ffmpeg()
        if not ffmpeg_path:
            return False
        self.ffmpeg = subprocess.Popen(
            [ffmpeg_path, "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", str(self.frames_per_second),
             "-i", "desktop", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", self.video_file],
            stdin=subprocess.PIPE)
        time.sleep(2)  # give ffmpeg a moment so the start of the run is in the video
        return True

    def stop(self) -> None:
        """Stop recording and wait for ffmpeg to finish writing the file."""
        if not self.ffmpeg:
            return
        time.sleep(3)  # keep the last lines on screen in the video
        try:
            # Typing "q" is ffmpeg's own way to stop cleanly, so the MP4 is not left broken.
            self.ffmpeg.stdin.write(b"q")
            self.ffmpeg.stdin.flush()
        except Exception:
            pass
        self.ffmpeg.wait(timeout=30)
        self.ffmpeg = None
