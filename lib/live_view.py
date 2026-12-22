"""Opening a session's Live View, to watch the remote browser or take control of it.

Two ways:
    open_in_default_browser  a normal tab, good for watching.
    open_pinned_window       a separate Chrome window with no address bar, pinned on the right of
                             the screen and kept on top. Used for
                             the Day 5 Take Control step where a person clicks Login.

Note: once the session closes, its Live View page shows "Connection failed". That is expected.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import webbrowser

from lib.config import StudyConfig


class LiveView:
    """Opens Live View pages and closes the pinned windows it opened.

    Pinning uses Windows APIs. On macOS and Linux, open_pinned_window opens a normal tab in the
    default browser instead.
    """

    # Right-hand side of a 1920-wide screen. The top is above the screen edge so the title bar
    # is hidden.
    WINDOW_LEFT, WINDOW_TOP, WINDOW_WIDTH, WINDOW_HEIGHT = 1100, -48, 820, 1128
    # Chrome process IDs are noted here so close_pinned_windows() can find them later.
    OPEN_WINDOWS_FILE = StudyConfig().output_path("day4", "chrome.pid")

    @staticmethod
    def open_in_default_browser(url: str) -> None:
        """Open the Live View link in a new tab of the default browser."""
        webbrowser.open(url)

    @classmethod
    def open_pinned_window(cls, url: str) -> None:
        """Open the Live View link in a Chrome app window with a fresh profile, pinned on the right.

        Outside Windows the link opens in the default browser.
        """
        if sys.platform != "win32":
            webbrowser.open(url)
            return
        temporary_profile = tempfile.mkdtemp(prefix="day4live")
        chrome = subprocess.Popen([
            StudyConfig().chrome_path, f"--user-data-dir={temporary_profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", f"--app={url}",
            f"--window-position={cls.WINDOW_LEFT},{cls.WINDOW_TOP}",
            f"--window-size={cls.WINDOW_WIDTH},{cls.WINDOW_HEIGHT}",
        ])
        # Wait up to 10 seconds for Chrome to show its window, then pin it.
        for _ in range(40):
            time.sleep(0.25)
            if cls._visible_windows_of(chrome.pid):
                break
        for window in cls._visible_windows_of(chrome.pid):
            cls._keep_on_top(window)
        os.makedirs(os.path.dirname(cls.OPEN_WINDOWS_FILE), exist_ok=True)
        with open(cls.OPEN_WINDOWS_FILE, "a") as file:
            file.write(f"{chrome.pid}\n")

    @classmethod
    def close_pinned_windows(cls) -> None:
        """Close every Chrome window that open_pinned_window opened."""
        if not os.path.exists(cls.OPEN_WINDOWS_FILE):
            return
        with open(cls.OPEN_WINDOWS_FILE) as file:
            process_ids = file.read().split()
        for process_id in process_ids:
            subprocess.run(["taskkill", "/PID", process_id, "/T", "/F"], capture_output=True)
        os.remove(cls.OPEN_WINDOWS_FILE)

    @staticmethod
    def _windows_api():
        """Load the Windows user32 functions used to find and pin windows."""
        import ctypes
        import ctypes.wintypes as wintypes
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()  # use real pixels, not scaled ones
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        return ctypes, wintypes, user32

    @classmethod
    def _visible_windows_of(cls, process_id: int) -> list:
        """Return the visible browser windows that belong to one Chrome process."""
        ctypes, wintypes, user32 = cls._windows_api()
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def check_window(window, _unused):
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            class_name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(window, class_name, 64)
            if (owner.value == process_id and user32.IsWindowVisible(window)
                    and class_name.value.startswith("Chrome_WidgetWin")):
                found.append(window)
            return True

        user32.EnumWindows(check_window, 0)
        return found

    @classmethod
    def _keep_on_top(cls, window) -> None:
        """Move the window into place and keep it above the other windows."""
        _ctypes, wintypes, user32 = cls._windows_api()
        always_on_top, show_window = wintypes.HWND(-1), 0x0040
        user32.SetWindowPos(window, always_on_top, cls.WINDOW_LEFT, cls.WINDOW_TOP,
                            cls.WINDOW_WIDTH, cls.WINDOW_HEIGHT, show_window)
