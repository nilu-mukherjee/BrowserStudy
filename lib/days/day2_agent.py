"""Day 2 agent: the LangGraph agent picks its own browser steps on two public pages.

The model (gpt-4.1-mini on Azure OpenAI) only gets read-only tools. For each task the code
opens a fresh remote browser, lets the agent work, and closes the browser afterwards.
Day 2 finding: on example.com the agent found the URL and the link but missed the main
heading; on playwright.dev it found the Installation heading.

Output: out\\agent-session.log (added to on every run).

Run:  uv run main.py day2-agent
"""
from __future__ import annotations

import asyncio
import traceback

from lib.agent import READ_ONLY_TOOLS, BrowserAgent, load_allowed_tools, make_azure_openai_model
from lib.auth import AzureSignIn
from lib.browser import BrowserSession, McpConnection
from lib.config import StudyConfig
from lib.console import Console
from lib.live_view import LiveView
from lib.prompts import DAY2_TASKS


class AgentDemo:
    """Runs each Day 2 task in its own browser session and logs the agent's answers.

    Args:
        config: The study settings.
    """

    def __init__(self, config: StudyConfig):
        self.config = config
        self.console = Console(log_file=config.output_path("agent-session.log"))
        self.sign_in = AzureSignIn(config.mcp_scope, config.azure_openai_scope)
        self.model = make_azure_openai_model(config, self.sign_in)

    async def run(self) -> None:
        """Run every task; one failed task is logged and the next one still runs."""
        say = self.console.say
        say(f"\n[1] Running the LangGraph agent. The model ({self.config.model_deployment} on Azure OpenAI) "
            "picks the browser tools itself.")
        say("    Allowed tools: " + ", ".join(sorted(READ_ONLY_TOOLS)))
        for task_number, task in enumerate(DAY2_TASKS, 1):
            say(f"\n  Task {task_number}: {task}")
            try:
                answer = await self.run_task(task)
                say(f"  Agent answer {task_number}:\n{answer}")
            except BaseException as error:
                for single_error in getattr(error, "exceptions", None) or [error]:
                    say("  ERROR:\n" + "".join(traceback.format_exception(single_error))[-2000:])
            await asyncio.sleep(5)  # a short gap so the two sessions are easy to tell apart
        say("\n[2] Agent run finished.")

    async def run_task(self, task: str) -> str:
        """Open a browser, let the agent do one task, and always close the browser."""
        connection = McpConnection(self.config, self.sign_in.mcp_server_auth())
        async with connection.open_for_agent() as mcp_session:
            tools = await load_allowed_tools(mcp_session, READ_ONLY_TOOLS)
            browser = await BrowserSession(mcp_session).create()
            self.console.say("    browser session created" + ("; opening Live View" if browser.live_view_url else ""))
            if browser.live_view_url:
                LiveView.open_in_default_browser(browser.live_view_url)
            print(f"browserSessionId={browser.session_id}")
            try:
                return await BrowserAgent(self.model, tools, browser.session_id).ask(task)
            finally:
                closed = await browser.close()
                print("close_browser_session:", "ok" if closed else "error")


def run() -> None:
    """Start the Day 2 agent run (called by main.py)."""
    asyncio.run(AgentDemo(StudyConfig()).run())
