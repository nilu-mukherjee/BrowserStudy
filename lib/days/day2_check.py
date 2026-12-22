"""Day 2 check: connect to the remote MCP server and find out whether its browsers are headless.

No model is involved; the code calls every tool itself. For two public pages it takes a
snapshot, runs a small JavaScript probe (user agent, window sizes, plugins) and saves a
screenshot. The Day 2 finding: the sessions run HeadlessChrome on Linux at 1280 x 720.

Output in out\\: results-<date-time>.md, one screenshot per page, and an optional screen
recording (recording-<date-time>.mp4) when ffmpeg is installed.

Run:  uv run main.py day2-check   (add --no-screen-recording to skip the ffmpeg video)
"""
from __future__ import annotations

import asyncio
import datetime
import os
import traceback
from urllib.parse import urlparse

from lib.auth import AzureSignIn
from lib.browser import BrowserSession, McpConnection, text_of
from lib.config import StudyConfig
from lib.console import Console
from lib.live_view import LiveView
from lib.screen_recorder import ScreenRecorder

# Runs inside the remote page. A headless browser shows HeadlessChrome in the user agent,
# has no window frame (outer size equals inner size) and reports no plugins.
BROWSER_PROBE = """() => ({
  userAgent: navigator.userAgent,
  webdriver: navigator.webdriver,
  outerSize: [window.outerWidth, window.outerHeight],
  innerSize: [window.innerWidth, window.innerHeight],
  screen: [screen.width, screen.height],
  pluginCount: navigator.plugins.length,
  languages: navigator.languages,
  visibility: document.visibilityState,
})"""


class HeadlessCheck:
    """Opens one remote browser, visits two public pages and records what it finds.

    Args:
        config: The study settings.
        record_screen: True to record the desktop with ffmpeg while the check runs.
    """

    PAGES_TO_CHECK = ["https://example.com", "https://playwright.dev"]

    def __init__(self, config: StudyConfig, record_screen: bool = True):
        self.config = config
        self.record_screen = record_screen
        self.run_label = datetime.datetime.now().strftime("%Y%m%d-%H%M")
        self.console = Console(log_file=config.output_path(f"results-{self.run_label}.md"), start_empty=True)
        # Short pauses between steps make the screen recording easier to follow.
        self.pause_seconds = float(os.environ.get("STEP_PAUSE", "4"))

    def run(self) -> None:
        """Run the check, with the screen recording around it if asked for."""
        screen_recorder = None
        if self.record_screen:
            screen_recorder = ScreenRecorder(self.config.output_path(f"recording-{self.run_label}.mp4"))
            if not screen_recorder.start():
                screen_recorder = None
        try:
            asyncio.run(self.check_browser())
        except BaseException as error:
            # Show every underlying error (connection problems arrive grouped together).
            for single_error in getattr(error, "exceptions", None) or [error]:
                details = "".join(traceback.format_exception(single_error))[-2500:]
                self.console.say("\nRUN ERROR:\n```\n" + details + "\n```")
        finally:
            if screen_recorder:
                screen_recorder.stop()
                self.console.say(f"\nRecording: {self.config.shown_path(screen_recorder.video_file)}")
            else:
                self.console.say("\nRecording: none (screen recording off or ffmpeg not found)")
            print("RUN DONE", flush=True)

    async def check_browser(self) -> None:
        """Connect, list the tools, open a browser, check each page, and always close the browser."""
        say = self.console.say
        sign_in = AzureSignIn(self.config.mcp_scope, self.config.azure_openai_scope)
        connection = McpConnection(self.config, sign_in.mcp_server_auth())
        say(f"# Playwright Workspaces remote MCP check, {datetime.datetime.now():%d %b %Y %H:%M}")
        region = urlparse(self.config.mcp_server_url).hostname.split(".")[0]
        say(f"Endpoint: {region} workspace (ID left out). Sign-in: Entra token from azd.")

        async with connection.open_for_code() as (mcp_session, server_info):
            say(f"\n## Connected\nServer: {server_info.name} {server_info.version}")
            tools = (await mcp_session.list_tools()).tools
            say(f"Tools: {len(tools)}")
            for tool in tools:
                say(f"- {tool.name}")
            await asyncio.sleep(self.pause_seconds)

            browser = BrowserSession(mcp_session)
            try:
                await browser.create()
            except RuntimeError as error:
                say(f"\ncreate_browser_session ERROR: {error}")
                return
            self.describe_new_session(browser)
            if browser.live_view_url:
                LiveView.open_in_default_browser(browser.live_view_url)
                await asyncio.sleep(self.pause_seconds * 2)
            try:
                for page_url in self.PAGES_TO_CHECK:
                    await self.check_page(browser, page_url)
            finally:
                closed = await browser.close()
                say("\n## Session closed: " + ("ok" if closed else "error"))

    def describe_new_session(self, browser: BrowserSession) -> None:
        """Note what came back with the new session. Links are not written out, since a
        Live View link lets anyone watch the session while it is open."""
        say = self.console.say
        say("\n## Session created")
        for name, value in browser.details.items():
            if name != "browserSessionId":
                say(f"- {name}: {'(link)' if 'url' in name.lower() else str(value)[:200]}")
        say("Live View link offered: " + ("yes" if browser.live_view_url else "no"))

    async def check_page(self, browser: BrowserSession, page_url: str) -> None:
        """Open one page, then save its snapshot start, the probe result and a screenshot."""
        say = self.console.say
        navigation = await browser.call("browser_navigate", url=page_url)
        say(f"\n## {page_url}\nnavigate: " +
            ("error " + text_of(navigation)[:300] if navigation.isError else "ok"))
        await asyncio.sleep(self.pause_seconds)

        page_text = await browser.page_text()
        say("snapshot (first lines):\n```\n" + "\n".join(page_text.splitlines()[:15]) + "\n```")
        await asyncio.sleep(self.pause_seconds)

        probe = await browser.call("browser_evaluate", function=BROWSER_PROBE)
        say("probe:\n```\n" + text_of(probe)[:1500] + "\n```")

        # example.com -> example_com-<date-time>.png
        image_name = page_url.split("//")[1].replace(".", "_") + f"-{self.run_label}.png"
        if await browser.save_screenshot(self.config.output_path(image_name), type="png"):
            say(f"screenshot saved: {self.config.shown_path(self.config.output_path(image_name))}")
        await asyncio.sleep(self.pause_seconds)


def run(record_screen: bool = True) -> None:
    """Start the Day 2 check (called by main.py)."""
    HeadlessCheck(StudyConfig(), record_screen=record_screen).run()
