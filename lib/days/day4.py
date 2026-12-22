"""Day 4: a longer signed-in run that ends in a report with summaries and screenshots.

Steps:
    1. The agent signs in with passwords from Key Vault, as on Day 3.
    2. The code reads every listing page (following "Next") and finds quotes not seen before.
       The starting point is Day 4's own saved list, or Day 3's list on the first run.
    3. For each new quote's author, the code opens the author page and the model writes a
       2 to 3 sentence summary from that page only.
    4. The code writes out\\day4\\report.md with the summaries, quotes and screenshots.

Day 4 finding: one run read 10 pages and 100 quotes, found 80 new ones, summarized 43 author
pages and saved 54 screenshots in 2.8 minutes, with no errors.

Output in out\\day4\\: report.md, state.json and screenshots\\.

Run:  uv run main.py day4   (add --live to pin Live View on the right, as in the recording)
"""
from __future__ import annotations

import asyncio
import datetime
import os
import re
import shutil
from dataclasses import dataclass, field

from lib.agent import (SIGN_IN_AND_CLICK_TOOLS, BrowserAgent, load_allowed_tools,
                         make_azure_openai_model, short_arguments)
from lib.auth import AzureSignIn
from lib.browser import BrowserSession, McpConnection, text_of
from lib.config import StudyConfig
from lib.console import Console
from lib.live_view import LiveView
from lib.prompts import SIGN_IN, SUMMARIZE_AUTHOR
from lib.quotes import QuoteParser, SeenQuotes


@dataclass
class Day4Results:
    """Everything the report needs, filled in as the run goes."""

    started_at: datetime.datetime
    signed_in: bool = False
    sign_in_screenshot: str = ""
    listing_screenshots: list = field(default_factory=list)
    quotes_read: list = field(default_factory=list)
    new_quotes: list = field(default_factory=list)
    author_pages: list = field(default_factory=list)
    author_summaries: dict = field(default_factory=dict)  # author page path -> name, summary, screenshot
    browser_closed: bool = False
    problems: list = field(default_factory=list)


class SignedInReport:
    """Runs the Day 4 flow and writes the report.

    Args:
        config: The study settings.
        show_live_view: True to pin Live View on the right of the screen (for recordings).
    """

    LAST_PAGE_TO_TRY = 50  # the site has 10 pages; this is only a safety stop

    def __init__(self, config: StudyConfig, show_live_view: bool = False):
        self.config = config
        self.show_live_view = show_live_view
        self.console = Console(timing_marks_variable="DAY4_MARKS")
        self.sign_in = AzureSignIn(config.mcp_scope, config.azure_openai_scope)
        # Many model calls in a row can hit rate limits, so allow more retries than Day 3.
        self.model = make_azure_openai_model(config, self.sign_in, retries=8)
        self.secret_store_id = config.read_secret_store_id()
        self.day4_folder = config.output_path("day4")
        self.screenshot_folder = os.path.join(self.day4_folder, "screenshots")
        self.seen_quotes = SeenQuotes(os.path.join(self.day4_folder, "state.json"))
        self.parser = QuoteParser()

    async def run(self) -> None:
        """Run all four steps. If sign-in fails, the run stops and no report is written."""
        say = self.console.say
        results = Day4Results(started_at=datetime.datetime.now().astimezone())
        shutil.rmtree(self.screenshot_folder, ignore_errors=True)
        os.makedirs(self.screenshot_folder)

        # Day 4 continues from its own list; the very first time it starts from Day 3's list.
        starting_list = self.seen_quotes if self.seen_quotes.exists() else SeenQuotes(
            self.config.output_path("day3-state.json"))
        quotes_seen_before = starting_list.load()
        say(f"Quotes already seen: {len(quotes_seen_before)} "
            f"(from {os.path.relpath(starting_list.file_path, self.config.project_folder)})", Console.YELLOW)

        connection = McpConnection(self.config, self.sign_in.mcp_server_auth(),
                                   secret_store_id=self.secret_store_id)
        async with connection.open_for_agent() as mcp_session:
            tools = await load_allowed_tools(mcp_session, SIGN_IN_AND_CLICK_TOOLS)
            browser = await BrowserSession(mcp_session).create()
            try:
                say("Remote browser session created")
                if self.show_live_view and browser.live_view_url:
                    LiveView.open_pinned_window(browser.live_view_url)
                    await asyncio.sleep(8)
                await self.sign_in_with_saved_secrets(browser, tools, results)
                await self.find_new_quotes(browser, quotes_seen_before, results)
                await self.summarize_authors(browser, results)
            finally:
                results.browser_closed = await browser.close()
                say("\nBrowser session closed: " + ("ok" if results.browser_closed else "error"))

        say("\n[4] Report", Console.CYAN)
        self.write_report(results)
        # Only quotes that made it into the report count as seen next time.
        reported = [quote for quote in results.new_quotes if quote["url"] in results.author_summaries]
        self.seen_quotes.save(quotes_seen_before +
                              [{"text": quote["text"], "author": quote["author"]} for quote in reported])
        say(f"    report: {self.config.shown_path(os.path.join(self.day4_folder, 'report.md'))}   screenshots: {len(os.listdir(self.screenshot_folder))}   "
            f"errors: {len(results.problems)}", Console.GREEN)

    async def take_screenshot(self, browser: BrowserSession, file_name: str) -> str:
        """Save a JPEG screenshot into out\\day4\\screenshots and return its file name."""
        saved = await browser.save_screenshot(os.path.join(self.screenshot_folder, file_name),
                                              type="jpeg", scale="css")
        if not saved:
            raise RuntimeError(f"no image returned for {file_name}")
        return file_name

    async def sign_in_with_saved_secrets(self, browser: BrowserSession, tools: list, results: Day4Results) -> None:
        """Step 1: the agent signs in; the code then checks the page really shows Logout."""
        say = self.console.say
        say(f"\n[1] Sign in (agent: {self.config.model_deployment}, password filled from Key Vault by the service)",
            Console.CYAN)
        agent = BrowserAgent(self.model, tools, browser.session_id)
        await agent.work_on(SIGN_IN, time_limit_seconds=300,
                            on_tool_call=lambda name, arguments: say(f"    agent -> {name} {short_arguments(arguments)}"))
        # Trust the page, not the agent's answer.
        results.signed_in = "Logout" in await self.page_text_or_fail(browser)
        say(f"    signed in: {results.signed_in}", Console.GREEN if results.signed_in else Console.YELLOW)
        if not results.signed_in:
            raise RuntimeError("sign-in failed, stopping")
        results.sign_in_screenshot = await self.take_screenshot(browser, "00-signed-in.jpg")

    async def find_new_quotes(self, browser: BrowserSession, quotes_seen_before: list, results: Day4Results) -> None:
        """Step 2: read every listing page and keep the quotes not seen before."""
        say = self.console.say
        say("\n[2] Find new quotes", Console.CYAN)
        for page_number in range(1, self.LAST_PAGE_TO_TRY + 1):
            await browser.call_or_fail("browser_navigate", url=f"{self.config.practice_site}/page/{page_number}/")
            page_text = await self.page_text_or_fail(browser)
            quotes_on_page = self.parser.quotes_with_author_links(page_text)
            # If the pattern missed a quote, say so rather than silently reporting fewer.
            quotes_shown = self.parser.count_author_links(page_text)
            if len(quotes_on_page) != quotes_shown:
                results.problems.append(f"page {page_number}: parsed {len(quotes_on_page)} of {quotes_shown} quotes")
            if "Logout" not in page_text:
                results.problems.append(f"page {page_number}: no longer signed in")
            results.quotes_read += quotes_on_page
            results.listing_screenshots.append(await self.take_screenshot(browser, f"page-{page_number:02d}.jpg"))
            say(f"    page {page_number}: {len(quotes_on_page)} quotes")
            if not re.search(r'link "Next', page_text):
                break  # last page
        results.new_quotes = SeenQuotes.only_new(results.quotes_read, quotes_seen_before,
                                                 drop_repeats_within_run=True)
        say(f"    read: {len(results.quotes_read)}   already seen: "
            f"{len(results.quotes_read) - len(results.new_quotes)}   NEW: {len(results.new_quotes)}", Console.GREEN)

    async def summarize_authors(self, browser: BrowserSession, results: Day4Results) -> None:
        """Step 3: open each new quote's author page once and ask the model for a short summary.

        A failure on one author is noted in the report and the run moves on to the next author.
        """
        say = self.console.say
        # Each author once, in the order they first appear.
        results.author_pages = list(dict.fromkeys(quote["url"] for quote in results.new_quotes))
        say(f"\n[3] Summarize: {len(results.author_pages)} author pages for {len(results.new_quotes)} new quotes",
            Console.CYAN)
        for number, author_path in enumerate(results.author_pages, 1):
            author_name = next(quote["author"] for quote in results.new_quotes if quote["url"] == author_path)
            try:
                await browser.call_or_fail("browser_navigate",
                                           url=f"{self.config.practice_site}{author_path.rstrip('/')}/")
                page_text = await self.page_text_or_fail(browser)
                if "Born:" not in page_text:
                    raise RuntimeError("not an author page")
                # /author/Albert-Einstein -> author-01-Albert-Einstein.jpg
                readable_name = re.sub(r"[^A-Za-z0-9]+", "-", author_path.split("/author/")[-1]).strip("-")
                screenshot = await self.take_screenshot(browser, f"author-{number:02d}-{readable_name}.jpg")
                reply = await self.model.ainvoke([("system", SUMMARIZE_AUTHOR), ("user", page_text[:12000])])
                results.author_summaries[author_path] = {"name": author_name, "summary": reply.content.strip(),
                                                         "screenshot": screenshot}
                say(f"    {number}/{len(results.author_pages)} {author_name}")
            except Exception as error:
                results.problems.append(f"{author_name}: {type(error).__name__}: {str(error)[:200]}")
                say(f"    {number}/{len(results.author_pages)} {author_name}: FAILED", Console.YELLOW)

    @staticmethod
    async def page_text_or_fail(browser: BrowserSession) -> str:
        """Snapshot the page as text, raising if the service refuses."""
        return text_of(await browser.call_or_fail("browser_snapshot"))

    def write_report(self, results: Day4Results) -> None:
        """Step 4: write out\\day4\\report.md."""
        reported = [quote for quote in results.new_quotes if quote["url"] in results.author_summaries]
        minutes = (datetime.datetime.now().astimezone() - results.started_at).total_seconds() / 60
        with open(os.path.join(self.day4_folder, "report.md"), "w", encoding="utf-8") as report:
            report.write(
                f"# Day 4 report: new quotes\n\nRun started {results.started_at:%Y-%m-%d %H:%M %z}, "
                f"took {minutes:.1f} minutes.\n\n"
                f"- Signed in: {results.signed_in}\n- Pages read: {len(results.listing_screenshots)}\n"
                f"- Quotes read: {len(results.quotes_read)}, already seen: "
                f"{len(results.quotes_read) - len(results.new_quotes)}, new: {len(results.new_quotes)}\n"
                f"- Author pages summarized: {len(results.author_summaries)} of {len(results.author_pages)}\n"
                f"- Browser session closed: {results.browser_closed}\n- Errors: {len(results.problems)}\n")
            report.writelines(f"  - {problem}\n" for problem in results.problems)
            report.write(f"\n![Signed in](screenshots/{results.sign_in_screenshot})\n\n## New quotes by author\n")
            for author_path, author in results.author_summaries.items():
                report.write(f"\n### {author['name']}\n\n{author['summary']}\n\n")
                report.writelines(f"> {quote['text']}\n\n" for quote in reported if quote["url"] == author_path)
                report.write(f"![{author['name']}](screenshots/{author['screenshot']})\n")
            report.write("\n## Listing pages read\n")
            report.writelines(f"\n![{image}](screenshots/{image})\n" for image in results.listing_screenshots)


def run(show_live_view: bool = False) -> None:
    """Start the Day 4 run (called by main.py)."""
    asyncio.run(SignedInReport(StudyConfig(), show_live_view=show_live_view).run())
