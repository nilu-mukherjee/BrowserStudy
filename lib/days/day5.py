"""Day 5: hand-off to a person, bot detection, and repeat runs for consistency and cost.

Modes (choose one with --mode):
    mfa            The agent fills the sign-in from Key Vault, then hands the last step to a
                   person in Live View (a stand-in for MFA). The code watches the page until
                   the person has signed in, then the agent carries on. Needs you at the PC.
    bot            The agent opens a public bot-detection test page, reports what it flags,
                   and stops at once if any CAPTCHA or human check appears.
    repeat         The Day 3 sign-in three times in a row, timed, with a cleanup check after each.
    repeat-serial  Same as repeat, with the model limited to one tool call per turn (the fix
                   for the run where fill, click and wait were sent together).

Every run saves its evidence in out\\day5\\<mode>\\: run.log, events.jsonl (every tool call with
its timing), screenshots, the remote browser's console messages and network requests, and
summary.json.

Run:  uv run main.py day5 --mode repeat     (add --live to pin Live View on the right)
"""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import re
import shutil
import time

from langchain_core.tools import tool as make_tool

from lib.agent import (BASIC_TOOLS, SIGN_IN_AND_CLICK_TOOLS, SIGN_IN_TOOLS, BrowserAgent,
                         load_allowed_tools, make_azure_openai_model, short_arguments)
from lib.auth import AzureSignIn
from lib.browser import BrowserSession, McpConnection, text_of
from lib.config import StudyConfig
from lib.console import Console, EventLog
from lib.live_view import LiveView
from lib.prompts import BOT_DETECTION_CHECK, CLICK_LOGIN_AND_CONFIRM, FILL_SIGN_IN_FORM, HAND_OVER_TO_PERSON

# Words that mean a site is challenging the browser. The code checks for them itself, so a
# challenge is noticed even if the agent misses it.
CHALLENGE_WORDS = re.compile(r"captcha|verify you are human|are you a robot|access denied|unusual traffic|"
                             r"cf-challenge|challenge-platform|press (and|&) hold", re.I)

MODES = ("mfa", "bot", "repeat", "repeat-serial")


class Day5Experiments:
    """Runs one Day 5 experiment and saves its evidence.

    Args:
        config: The study settings.
        mode: One of MODES.
        show_live_view: True to pin Live View on the right of the screen.
        repeat_count: How many signed-in runs the repeat modes do (DAY5_RUNS overrides it).
    """

    def __init__(self, config: StudyConfig, mode: str = "repeat", show_live_view: bool = False,
                 repeat_count: int | None = None):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        self.config = config
        self.mode = mode
        self.show_live_view = show_live_view
        self.repeat_count = repeat_count or int(os.environ.get("DAY5_RUNS", "3"))
        self.evidence_folder = config.output_path("day5", mode)
        self.screenshot_folder = os.path.join(self.evidence_folder, "screenshots")
        # While a person is needed, this file exists, so anything watching the run (for example a
        # screen recording) can tell when the hand-off starts and ends.
        self.waiting_for_person_file = config.output_path("day5", "WAITING_FOR_PERSON.txt")
        self.sign_in = AzureSignIn(config.mcp_scope, config.azure_openai_scope)
        self.model = make_azure_openai_model(config, self.sign_in, retries=8,
                                             one_tool_call_at_a_time=(mode == "repeat-serial"))
        self.secret_store_id = config.read_secret_store_id()
        self.console: Console | None = None  # created in run(), after the old evidence is cleared
        self.events: EventLog | None = None

    # ----- running a mode -----

    async def run(self) -> None:
        """Clear the old evidence for this mode, run the experiment and save summary.json."""
        shutil.rmtree(self.evidence_folder, ignore_errors=True)
        os.makedirs(self.screenshot_folder)
        self.console = Console(log_file=os.path.join(self.evidence_folder, "run.log"), add_time=True,
                               timing_marks_variable="DAY5_MARKS")
        self.events = EventLog(os.path.join(self.evidence_folder, "events.jsonl"))
        say = self.console.say

        if self.mode == "mfa":
            say("\n=== Day 5, part 1: MFA and Take Control ===", Console.CYAN)
            say("Agent fills the sign-in from Key Vault, then hands the last step to a person in Live View.")
            summaries = [await self.run_one_session("mfa", FILL_SIGN_IN_FORM + HAND_OVER_TO_PERSON, SIGN_IN_TOOLS,
                                                    our_tools=[self.make_person_step_tool],
                                                    checks_after=[self.check_page_one])]
        elif self.mode == "bot":
            say("\n=== Day 5, part 2: bot detection ===", Console.CYAN)
            say("Agent opens a public bot-detection test page, reports what it sees, and stops at any check.")
            summaries = [await self.run_one_session("bot", BOT_DETECTION_CHECK, BASIC_TOOLS,
                                                    our_tools=[self.make_stop_tool],
                                                    checks_after=[self.check_bot_page])]
        else:
            summaries = await self.run_repeats()

        with open(os.path.join(self.evidence_folder, "summary.json"), "w", encoding="utf-8") as file:
            json.dump(summaries, file, ensure_ascii=False, indent=1)
        say(f"\nEvidence saved in {self.config.shown_path(self.evidence_folder)} ({len(os.listdir(self.screenshot_folder))} screenshots)",
            Console.GREEN)

    async def run_repeats(self) -> list[dict]:
        """Do the signed-in flow several times; a failed run is noted and the next one still runs."""
        say = self.console.say
        serial_note = ", parallel tool calls off" if self.mode == "repeat-serial" else ""
        say(f"\n=== Day 5, part 4: repeatability, {self.repeat_count} signed-in runs{serial_note} ===", Console.CYAN)
        summaries = []
        for run_number in range(1, self.repeat_count + 1):
            say(f"\n--- Run {run_number} of {self.repeat_count} ---", Console.CYAN)
            try:
                summaries.append(await self.run_one_session(
                    f"run{run_number}", FILL_SIGN_IN_FORM + CLICK_LOGIN_AND_CONFIRM, SIGN_IN_AND_CLICK_TOOLS,
                    checks_after=[self.check_page_one]))
            except Exception as error:
                say(f"    run {run_number} FAILED: {type(error).__name__}: {str(error)[:200]}", Console.YELLOW)
                summaries.append({"label": f"run{run_number}", "error": f"{type(error).__name__}: {str(error)[:300]}"})
            await asyncio.sleep(5)
        self.print_repeat_table(summaries)
        return summaries

    def print_repeat_table(self, summaries: list[dict]) -> None:
        """Print one line per run: timings in seconds, sign-in, cleanup."""
        say = self.console.say
        say("\nRun   create  agent  total  signed-in  closed  reuse-after-close", Console.CYAN)
        for summary in summaries:
            say(f"{summary['label']:5} {summary.get('create_s', '-'):>6} {summary.get('agent_s', '-'):>6} "
                f"{summary.get('total_s', '-'):>6}  {str(summary.get('signed_in_check', '-')):9}  "
                f"{str(summary.get('closed_ok', '-')):6}  {str(summary.get('reuse_after_close', '-'))[:20]}")

    # ----- one browser session -----

    async def run_one_session(self, label: str, task: str, mcp_tool_names: set, our_tools=(),
                              checks_after=()) -> dict:
        """Run one browser session from start to finish and return its summary.

        Steps: open the browser, optionally pin Live View, let the agent do the task, run the
        code checks, save console and network logs, close the browser, then prove the closed
        session can't be used any more.

        Args:
            label: Short name for this session, used in file names and the summary.
            task: The instructions for the agent.
            mcp_tool_names: Which of the server's tools the agent may use.
            our_tools: Functions that build extra tools of our own for the agent (each takes
                this session's context dict and returns a LangChain tool).
            checks_after: Async functions run by code after the agent, each given the context.

        Returns:
            The summary dict: timings (create_s, agent_s, total_s), the agent's answer,
            whether the session closed, and what the checks found.
        """
        say = self.console.say
        summary = {"label": label, "started": datetime.datetime.now().astimezone().isoformat()}
        started_at = time.time()
        connection = McpConnection(self.config, self.sign_in.mcp_server_auth(), secret_store_id=self.secret_store_id)

        async with connection.open_for_agent() as mcp_session:
            tools = await load_allowed_tools(mcp_session, mcp_tool_names)
            browser = BrowserSession(mcp_session, after_each_call=self.note_code_call)
            await browser.create()
            summary["create_s"] = browser.seconds_to_create
            self.events.add(kind="create_browser_session", label=label, seconds=browser.seconds_to_create,
                            session=browser.short_id)
            say(f"    browser session created in {browser.seconds_to_create} s (id ...{browser.short_id})")
            context = {"browser": browser, "summary": summary}
            try:
                summary["live_view_offered"] = bool(browser.live_view_url)
                if self.show_live_view and browser.live_view_url:
                    LiveView.open_pinned_window(browser.live_view_url)
                    say("    Live View opened on the right")
                    await asyncio.sleep(8)

                extra_tools = [build_tool(context) for build_tool in our_tools]
                agent = BrowserAgent(self.model, tools + extra_tools, browser.session_id)
                say(f"    agent working ({self.config.model_deployment} on Azure OpenAI)...")
                agent_started = time.time()
                answer = await agent.work_on(task, time_limit_seconds=900, on_tool_call=self.show_agent_call)
                summary["agent_s"] = round(time.time() - agent_started, 1)
                summary["agent_reply"] = answer
                say(f"    agent finished in {summary['agent_s']} s; reply: {answer[:160]}", Console.GREEN)

                for check in checks_after:
                    await check(context)
                await self.save_browser_logs(browser, label, summary)
                await asyncio.sleep(3)
            finally:
                summary["closed_ok"] = await browser.close()
                self.events.add(kind="close_browser_session", seconds=browser.seconds_to_close,
                                error=not summary["closed_ok"])
                say("    browser session closed: " + ("ok" if summary["closed_ok"] else "error"))
                summary["reuse_after_close"] = await browser.check_refused_after_close()
                say(f"    use after close: {summary['reuse_after_close'][:110]}")

        summary["total_s"] = round(time.time() - started_at, 1)
        say(f"    total {summary['total_s']} s", Console.CYAN)
        return summary

    def note_code_call(self, tool_name: str, arguments: dict, seconds: float, result) -> None:
        """Record a tool call made by our code (not by the agent) in events.jsonl."""
        self.events.add(kind="code", tool=tool_name, args=dict(arguments), seconds=seconds,
                        error=bool(result.isError), text=text_of(result)[:300])

    def show_agent_call(self, tool_name: str, arguments: dict) -> None:
        """Show a tool call made by the agent, and record it in events.jsonl."""
        self.console.say(f"    agent -> {tool_name} {short_arguments(arguments)}")
        self.events.add(kind="agent_call", tool=tool_name, args=arguments)

    async def save_browser_logs(self, browser: BrowserSession, label: str, summary: dict) -> None:
        """Save the remote browser's console messages and network requests (observability)."""
        for log_name, tool_name in (("console", "browser_console_messages"), ("network", "browser_network_requests")):
            try:
                result = await browser.call(tool_name)
                with open(os.path.join(self.evidence_folder, f"{label}-{log_name}.txt"), "w", encoding="utf-8") as file:
                    file.write(text_of(result))
                summary[f"{log_name}_saved"] = not result.isError
            except Exception as error:
                summary[f"{log_name}_saved"] = f"failed: {error}"

    async def take_screenshot(self, browser: BrowserSession, file_name: str) -> None:
        """Save a JPEG screenshot into this mode's screenshots folder."""
        await browser.save_screenshot(os.path.join(self.screenshot_folder, file_name), type="jpeg", scale="css")

    # ----- checks done by code after the agent -----

    async def check_page_one(self, context: dict) -> None:
        """Open listing page 1 and confirm, from the page itself, that we are signed in."""
        browser, summary = context["browser"], context["summary"]
        await browser.call("browser_navigate", url=f"{self.config.practice_site}/page/1/")
        page_text = await browser.page_text()
        summary["page1_quotes"] = page_text.count('link "(about)"')
        summary["signed_in_check"] = "Logout" in page_text
        await self.take_screenshot(browser, f"{summary['label']}-page1.jpg")
        self.console.say(f"    code check: page 1 has {summary['page1_quotes']} quotes, "
                         f"signed in: {summary['signed_in_check']}")

    async def check_bot_page(self, context: dict) -> None:
        """Save the bot test page and note, by code, any challenge words and the page's score."""
        browser, summary = context["browser"], context["summary"]
        page_text = await browser.page_text()
        with open(os.path.join(self.evidence_folder, "bot-page-snapshot.txt"), "w", encoding="utf-8") as file:
            file.write(page_text)
        challenge = CHALLENGE_WORDS.search(page_text)
        summary["code_challenge_marker"] = challenge.group(0) if challenge else None
        score_line = re.search(r"Your Behavioral Score[^\n]{0,80}", page_text, re.I)
        summary["page_score_line"] = score_line.group(0) if score_line else None
        probe = await browser.call("browser_evaluate", function=(
            "() => ({ua: navigator.userAgent, webdriver: navigator.webdriver, "
            "plugins: navigator.plugins.length, outer: [outerWidth, outerHeight], inner: [innerWidth, innerHeight]})"))
        summary["probe"] = text_of(probe)[:600]
        await self.take_screenshot(browser, "bot-page.jpg")
        self.console.say(f"    code check: challenge marker in page text: {summary['code_challenge_marker']}")
        self.console.say(f"    code check: {summary['page_score_line']}")

    # ----- our own tools for the agent -----

    def make_person_step_tool(self, context: dict):
        """Build the request_person_step tool: pause the agent until a person signs in.

        The service gives no signal when someone takes or hands back control in Live View, so
        the tool watches the page every 5 seconds until it shows Logout (up to 12 minutes).
        """
        browser, summary, say = context["browser"], context["summary"], self.console.say
        experiments = self

        @make_tool
        async def request_person_step(reason: str) -> str:
            """Pause and hand the browser to a person in Live View for a step only a person may do. Blocks until done."""
            await experiments.take_screenshot(browser, "01-before-handoff.jpg")
            say("\n    >>> HAND-OFF: agent paused. Reason: " + reason, Console.YELLOW)
            say("    >>> In Live View: Take Control, click Login, then hand control back.", Console.YELLOW)
            with open(experiments.waiting_for_person_file, "w", encoding="utf-8") as file:
                file.write(datetime.datetime.now().isoformat())
            waiting_since, page_checks = time.time(), 0
            try:
                while time.time() - waiting_since < 12 * 60:
                    await asyncio.sleep(5)
                    page_checks += 1
                    if "Logout" in await browser.page_text():
                        summary["handoff_wait_s"] = round(time.time() - waiting_since, 1)
                        summary["handoff_polls"] = page_checks
                        say(f"    <<< page changed after {summary['handoff_wait_s']} s: person finished. "
                            "Agent resumes.\n", Console.GREEN)
                        await experiments.take_screenshot(browser, "02-after-handoff.jpg")
                        return "The person finished the step. The page has changed; take a fresh snapshot now."
                summary["handoff_wait_s"] = "timed out after 12 min"
                say("    <<< no change after 12 minutes; agent resumes without it", Console.YELLOW)
                return "The person did not finish within 12 minutes. Take a fresh snapshot and report what you see."
            finally:
                if os.path.exists(experiments.waiting_for_person_file):
                    os.remove(experiments.waiting_for_person_file)

        return request_person_step

    def make_stop_tool(self, context: dict):
        """Build the stop_and_report tool: the agent's way to stop at a human check."""
        browser, summary, say = context["browser"], context["summary"], self.console.say
        experiments = self

        @make_tool
        async def stop_and_report(what_you_saw: str) -> str:
            """Stop the task because a CAPTCHA, human check, block or bot challenge appeared. Never try to pass it."""
            summary["stopped_at_check"] = what_you_saw
            await experiments.take_screenshot(browser, "bot-stopped-at-check.jpg")
            say("    >>> agent stopped at a check: " + what_you_saw, Console.YELLOW)
            return "Stopped. Do not interact with the page again. Reply with your JSON now."

        return stop_and_report


def run(mode: str = "repeat", show_live_view: bool = False) -> None:
    """Start one Day 5 experiment (called by main.py)."""
    asyncio.run(Day5Experiments(StudyConfig(), mode=mode, show_live_view=show_live_view).run())
