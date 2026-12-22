"""Session recording for every remote browser session.

The remote MCP server only records a session when the client asks for it, by sending the header
x-ms-enable-sessionartifacts: Enabled. With that header, each session is saved as a Playwright
trace in the workspace's storage account and can be replayed under
Browser sessions > Browser activity log in the Azure portal.

Rather than passing the header through every connection by hand, SessionRecorder adds it to
every request that goes to the MCP server, whichever library sends it (the MCP SDK and the
LangGraph adapters both use httpx underneath). It also notes each new session ID in
out\\sessions.log, so a run's sessions are easy to find in the portal.
"""
from __future__ import annotations

import datetime
import json
import os
import sys

import httpx
import mcp

from lib.config import StudyConfig


class SessionRecorder:
    """Turns on recording for all remote browser sessions in this Python process.

    Call SessionRecorder.turn_on() once, at the start of a script, before any connection is
    opened. Calling it again does nothing.
    """

    RECORDING_HEADER = "x-ms-enable-sessionartifacts"
    RECORDING_ON = "Enabled"
    MCP_HOST_ENDING = ".mcp.playwright.microsoft.com"

    is_on = False
    session_log_file = StudyConfig().output_path("sessions.log")

    @classmethod
    def turn_on(cls) -> None:
        """Add the recording header to MCP requests and start logging new session IDs."""
        if cls.is_on:
            return
        cls._add_header_to_mcp_requests()
        cls._log_each_new_session()
        cls.is_on = True
        print("Session recording on: each browser session is saved to the Browser activity log.", flush=True)

    @classmethod
    def _add_header_to_mcp_requests(cls) -> None:
        """Wrap httpx's send methods so requests to the MCP server carry the recording header.

        Requests to any other host (Azure OpenAI, azd) are left exactly as they were.
        """
        original_async_send = httpx.AsyncClient.send
        original_send = httpx.Client.send

        def add_header(request: httpx.Request) -> None:
            if request.url.host.endswith(cls.MCP_HOST_ENDING):
                request.headers[cls.RECORDING_HEADER] = cls.RECORDING_ON

        async def async_send_with_header(client, request, *args, **kwargs):
            add_header(request)
            return await original_async_send(client, request, *args, **kwargs)

        def send_with_header(client, request, *args, **kwargs):
            add_header(request)
            return original_send(client, request, *args, **kwargs)

        httpx.AsyncClient.send = async_send_with_header
        httpx.Client.send = send_with_header

    @classmethod
    def _log_each_new_session(cls) -> None:
        """Wrap the MCP client's call_tool so every create_browser_session is noted in sessions.log."""
        original_call_tool = mcp.ClientSession.call_tool

        async def call_tool_and_log(session, name, arguments=None, *args, **kwargs):
            result = await original_call_tool(session, name, arguments, *args, **kwargs)
            if name == "create_browser_session":
                # Imported here so turning recording on doesn't load the LangGraph libraries early.
                from lib.browser import read_session_details
                session_id = read_session_details(result).get("browserSessionId")
                cls.note_session(session_id)
            return result

        mcp.ClientSession.call_tool = call_tool_and_log

    @classmethod
    def note_session(cls, session_id: str | None) -> None:
        """Add one line to out\\sessions.log: which script made which session, and when."""
        os.makedirs(os.path.dirname(cls.session_log_file), exist_ok=True)
        entry = {"script": " ".join(sys.argv), "session": session_id,
                 "at": f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"}
        with open(cls.session_log_file, "a", encoding="utf-8") as file:
            file.write(json.dumps(entry) + "\n")
