"""Opening a session's Live View, to watch the remote browser or take control of it.

The browser itself runs in Azure (Playwright Workspaces). Live View is a web link to it, opened
here in the default browser.

Note: once the session closes, its Live View page shows "Connection failed". That is expected.
"""
from __future__ import annotations

import webbrowser


class LiveView:
    """Opens Live View pages."""

    @staticmethod
    def open_in_default_browser(url: str) -> None:
        """Open the Live View link in a new tab of the default browser."""
        webbrowser.open(url)
