"""Day 3: sign in with passwords from Key Vault, then report only quotes not seen before.

The agent signs in to the practice site. It never sees the password: it asks the service to
fill the fields from the workspace secret store (Key Vault) by secret name. After sign-in the
code reads the listing pages from the snapshot and compares them with the saved list.

Two runs back to back show the change tracking:
    run 1  starts from an empty list, reads page 1, so all 10 quotes are new
    run 2  reads pages 1 and 2, skips the 10 it already saw, reports the 10 new ones

Output in out\\: day3-state.json (quotes seen so far), day3-report-run1.md and day3-report-run2.md.

Run:  uv run main.py day3
"""
from __future__ import annotations

import asyncio

from lib.agent import (SIGN_IN_AND_CLICK_TOOLS, BrowserAgent, load_allowed_tools,
                         make_azure_openai_model, short_arguments)
from lib.auth import AzureSignIn
from lib.browser import BrowserSession, McpConnection
from lib.config import StudyConfig
from lib.console import Console
from lib.live_view import LiveView
from lib.prompts import SIGN_IN
from lib.quotes import QuoteParser, SeenQuotes


class ChangeTracking:
    """Signs in, reads listing pages, and reports what is new since the last run.

    Args:
        config: The study settings.
    """

    def __init__(self, config: StudyConfig):
        self.config = config
        self.console = Console()
        self.sign_in = AzureSignIn(config.mcp_scope, config.azure_openai_scope)
        self.model = make_azure_openai_model(config, self.sign_in)
        self.secret_store_id = config.read_secret_store_id()
        self.seen_quotes = SeenQuotes(config.output_path("day3-state.json"))
        self.parser = QuoteParser()

    async def run(self) -> None:
        """Clear the saved list, then do run 1 (page 1) and run 2 (pages 1 and 2)."""
        self.seen_quotes.forget_all()
        self.console.say("Saved state cleared, so run 1 starts fresh.", Console.YELLOW)
        await self.track_changes(run_number=1, pages=[1])
        await self.track_changes(run_number=2, pages=[1, 2])
        self.console.say("\nDone. Run 2 skipped the quotes it had already seen and reported only the new ones.",
                         Console.CYAN)

    async def track_changes(self, run_number: int, pages: list[int]) -> None:
        """One run: sign in, read the pages, compare with the saved list, save and report."""
        say = self.console.say
        say(f"\n=== Run {run_number}: sign in, read page(s) {', '.join(map(str, pages))}, "
            "compare with saved state ===", Console.CYAN)
        signed_in, quotes_read = await self.sign_in_and_read(pages)

        quotes_seen_before = self.seen_quotes.load()
        new_quotes = SeenQuotes.only_new(quotes_read, quotes_seen_before)
        say(f"    quotes read: {len(quotes_read)}   already seen: {len(quotes_read) - len(new_quotes)}   "
            f"NEW: {len(new_quotes)}", Console.GREEN)
        for quote in new_quotes[:12]:
            say(f"      + {quote['author']}: {quote['text'][:60]}")
        if len(new_quotes) > 12:
            say(f"      ... and {len(new_quotes) - 12} more")

        self.seen_quotes.save(quotes_seen_before + new_quotes)
        self.write_report(run_number, signed_in, quotes_read, new_quotes)
        say(f"    state saved ({len(quotes_seen_before) + len(new_quotes)} quotes) and report written: "
            f"{self.config.shown_path(self.config.output_path(f'day3-report-run{run_number}.md'))}")

    async def sign_in_and_read(self, pages: list[int]) -> tuple[bool, list[dict]]:
        """Open a browser, let the agent sign in, read the pages, and always close the browser.

        Returns:
            (signed_in, quotes_read). If sign-in fails, no pages are read.
        """
        say = self.console.say
        connection = McpConnection(self.config, self.sign_in.mcp_server_auth(), timeout_seconds=120,
                                   secret_store_id=self.secret_store_id)
        signed_in, quotes_read = False, []
        async with connection.open_for_agent() as mcp_session:
            tools = await load_allowed_tools(mcp_session, SIGN_IN_AND_CLICK_TOOLS)
            browser = await BrowserSession(mcp_session).create()
            say("    remote browser session created" + ("; opening Live View" if browser.live_view_url else ""))
            if browser.live_view_url:
                LiveView.open_in_default_browser(browser.live_view_url)
            await asyncio.sleep(8)  # time for Live View to load before the agent starts
            try:
                say(f"    agent signing in (model: {self.config.model_deployment} on Azure OpenAI, password from Key Vault)...")
                agent = BrowserAgent(self.model, tools, browser.session_id)
                answer = await agent.work_on(
                    SIGN_IN, time_limit_seconds=300,
                    on_tool_call=lambda name, arguments: say(f"    agent -> {name} {short_arguments(arguments)}"))
                # The agent answers {"signed_in": true} or false; allow single quotes too.
                signed_in = '"signed_in": true' in answer.replace("'", '"').lower()
                say(f"    signed in: {signed_in}", Console.GREEN if signed_in else Console.YELLOW)
                if signed_in:
                    quotes_read = await self.read_pages(browser, pages)
                await asyncio.sleep(4)
            finally:
                closed = await browser.close()
                say("    browser session closed: " + ("ok" if closed else "error"))
        return signed_in, quotes_read

    async def read_pages(self, browser: BrowserSession, pages: list[int]) -> list[dict]:
        """Read the quotes on each listing page, by code, from the page snapshot."""
        quotes_read = []
        for page_number in pages:
            page_url = f"{self.config.practice_site}/page/{page_number}/"
            await browser.call("browser_navigate", url=page_url)
            page_text = await browser.page_text()
            quotes_on_page = self.parser.quotes_on_page(page_text)
            still_signed_in = "Logout" in page_text
            self.console.say(f"    read {page_url}  ({len(quotes_on_page)} quotes, still signed in: {still_signed_in})")
            quotes_read += quotes_on_page
            await asyncio.sleep(3)
        return quotes_read

    def write_report(self, run_number: int, signed_in: bool, quotes_read: list[dict],
                     new_quotes: list[dict]) -> None:
        """Write out\\day3-report-run<N>.md with the counts and every new quote."""
        report_path = self.config.output_path(f"day3-report-run{run_number}.md")
        with open(report_path, "w", encoding="utf-8") as report:
            report.write(f"# Run {run_number}\n\nSigned in: {signed_in}\n\n"
                         f"Quotes read: {len(quotes_read)}, new: {len(new_quotes)}\n\n")
            report.writelines(f"- {quote['author']}: {quote['text']}\n" for quote in new_quotes)


def run() -> None:
    """Start the Day 3 runs (called by main.py)."""
    asyncio.run(ChangeTracking(StudyConfig()).run())
