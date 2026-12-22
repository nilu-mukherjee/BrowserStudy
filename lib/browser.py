"""Connecting to the remote MCP server and driving one remote browser.

Two classes:
    McpConnection   opens a connection to the workspace's MCP server, either through the
                    LangGraph adapters (when an agent will use the tools) or through the plain
                    MCP SDK (when only code calls the tools).
    BrowserSession  one remote browser: create it, call tools on it, take screenshots,
                    close it, and check that it really is closed.

The code, not the model, always creates and closes the browser session. That way the session
is closed even when the agent fails, which the service asks for (idle sessions are only cleaned
up after 15 minutes, and they are billed while open).
"""
from __future__ import annotations

import base64
import json
import time
from contextlib import asynccontextmanager

import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from lib.config import StudyConfig


def text_of(result) -> str:
    """Join the text parts of an MCP tool result (images and other parts are skipped)."""
    return "\n".join(part.text for part in result.content if getattr(part, "text", None) is not None)


def read_session_details(result) -> dict:
    """Return the details that create_browser_session sent back, as a dict.

    The service sends them as structured content or as JSON text, so both are checked.
    The dict holds browserSessionId and, when the service offers one, liveViewUrl.
    An empty dict means neither form was found.
    """
    structured = getattr(result, "structuredContent", None) or {}
    if "browserSessionId" in structured:
        return dict(structured)
    for part in result.content:
        text = getattr(part, "text", None)
        if not text:
            continue
        try:
            details = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(details, dict) and "browserSessionId" in details:
            return details
    return {}


class McpConnection:
    """Opens connections to the workspace's remote MCP server.

    Args:
        config: The study settings (for the server address).
        auth: The httpx auth object that adds the Entra ID token (AzureSignIn.mcp_server_auth()).
        timeout_seconds: How long to wait for one tool call. The service itself gives up after
            3 minutes 30 seconds, so 240 leaves room for that answer to arrive.
        secret_store_id: The workspace secret store ID, when the agent needs passwords from
            Key Vault (Day 3 on). Without it, browser_fill_secrets has nothing to fill.
    """

    def __init__(self, config: StudyConfig, auth: httpx.Auth, timeout_seconds: int = 240,
                 secret_store_id: str | None = None):
        self.config = config
        self.auth = auth
        self.timeout_seconds = timeout_seconds
        self.extra_headers = {"x-ms-secret-store-id": secret_store_id} if secret_store_id else {}

    def open_for_agent(self):
        """Open one connection through the LangGraph MCP adapters.

        Use it as `async with connection.open_for_agent() as mcp_session:`. One connection is
        kept for the whole run; without it the adapters would open a new MCP connection for
        every tool call.
        """
        server_settings = {
            "transport": "streamable_http",
            "url": self.config.mcp_server_url,
            "timeout": self.timeout_seconds,
            "auth": self.auth,
        }
        if self.extra_headers:
            server_settings["headers"] = self.extra_headers
        client = MultiServerMCPClient({"playwright": server_settings})
        return client.session("playwright")

    @asynccontextmanager
    async def open_for_code(self):
        """Open one connection with the plain MCP SDK, for scripts with no agent.

        Yields:
            (mcp_session, server_info): the open session, and what the server said about
            itself when the connection started (its name and version).
        """
        async with streamablehttp_client(self.config.mcp_server_url, headers=self.extra_headers or None,
                                         timeout=60, sse_read_timeout=self.timeout_seconds,
                                         auth=self.auth) as (reader, writer, _):
            async with ClientSession(reader, writer) as mcp_session:
                server_hello = await mcp_session.initialize()
                yield mcp_session, server_hello.serverInfo


class BrowserSession:
    """One remote browser in the workspace.

    Typical use:
        browser = BrowserSession(mcp_session)
        await browser.create()
        try:
            await browser.call("browser_navigate", url="https://example.com")
        finally:
            await browser.close()

    Args:
        mcp_session: An open MCP session from McpConnection.
        after_each_call: Optional function called after every call() with
            (tool_name, arguments, seconds_taken, result). Day 5 uses it to time every call.
    """

    def __init__(self, mcp_session, after_each_call=None):
        self.mcp_session = mcp_session
        self.after_each_call = after_each_call
        self.session_id: str | None = None
        self.live_view_url: str | None = None
        self.details: dict = {}
        self.seconds_to_create: float | None = None
        self.seconds_to_close: float | None = None

    @property
    def short_id(self) -> str:
        """The last six characters of the session ID, enough to tell sessions apart in logs."""
        return (self.session_id or "")[-6:]

    async def create(self) -> "BrowserSession":
        """Start a new remote browser and remember its ID and Live View link.

        Raises:
            RuntimeError: If the service refuses, or sends back no session ID.
        """
        started = time.time()
        result = await self.mcp_session.call_tool("create_browser_session", {})
        self.seconds_to_create = round(time.time() - started, 1)
        if result.isError:
            raise RuntimeError("create_browser_session failed: " + text_of(result)[:1000])
        self.details = read_session_details(result)
        if "browserSessionId" not in self.details:
            raise RuntimeError(f"No browserSessionId in the result: {result.content!r}")
        self.session_id = self.details["browserSessionId"]
        self.live_view_url = self.details.get("liveViewUrl")
        return self

    async def call(self, tool_name: str, **arguments):
        """Call one browser tool on this session and return the raw MCP result.

        The session ID is added for you. A refused call is returned, not raised, so the
        caller can decide what a failure means (use call_or_fail to raise instead).
        """
        started = time.time()
        result = await self.mcp_session.call_tool(tool_name, {"browserSessionId": self.session_id, **arguments})
        if self.after_each_call:
            self.after_each_call(tool_name, arguments, round(time.time() - started, 2), result)
        return result

    async def call_or_fail(self, tool_name: str, **arguments):
        """Like call(), but raise RuntimeError when the service reports an error."""
        result = await self.call(tool_name, **arguments)
        if result.isError:
            raise RuntimeError(f"{tool_name} failed: {text_of(result)[:300]}")
        return result

    async def page_text(self) -> str:
        """Take an accessibility snapshot of the current page and return it as text."""
        return text_of(await self.call("browser_snapshot"))

    async def save_screenshot(self, file_path: str, **screenshot_options) -> bool:
        """Save a screenshot of the visible page.

        Args:
            file_path: Where to write the image.
            **screenshot_options: Passed to browser_take_screenshot, for example
                type="jpeg", scale="css".

        Returns:
            True if an image came back and was saved, False otherwise.
        """
        result = await self.call("browser_take_screenshot", **screenshot_options)
        for part in result.content:
            if getattr(part, "type", "") == "image":
                with open(file_path, "wb") as file:
                    file.write(base64.b64decode(part.data))
                return True
        return False

    async def close(self) -> bool:
        """Close the remote browser. Returns True if the service confirmed it.

        This goes straight to the MCP session (not through call()), so closing still works
        when a timing hook or logging step has failed.
        """
        started = time.time()
        result = await self.mcp_session.call_tool("close_browser_session", {"browserSessionId": self.session_id})
        self.seconds_to_close = round(time.time() - started, 2)
        return not result.isError

    async def check_refused_after_close(self) -> str:
        """Try to use the session after closing it, to prove nothing was left running.

        Returns:
            A short line starting "refused:" (what should happen) or "ALLOWED:" (a leak),
            followed by what the service said.
        """
        try:
            result = await self.mcp_session.call_tool("browser_snapshot", {"browserSessionId": self.session_id})
            return ("refused: " if result.isError else "ALLOWED: ") + text_of(result)[:160]
        except Exception as error:
            return f"refused: {type(error).__name__}: {str(error)[:160]}"
