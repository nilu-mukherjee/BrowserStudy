# Playwright Workspaces remote MCP with LangGraph: working notes

Dec 22, 2026 · Nilu Mukherjee

Background for the code in this folder: what the Microsoft docs confirm about the remote MCP server, why the code is built the way it is, and what the study found. How to set up and run it is in `README.md`.

Items the docs don't confirm are marked **\[Not in docs\]**.

## 1. What the docs confirm

- **Preview.** The remote MCP server is in preview, with no SLA. The workspace must be *enabled for the remote MCP preview*. \[Quickstart\]
- **Endpoint:** `https://<region>.mcp.playwright.microsoft.com/playwrightworkspaces/<workspace-id>/mcp`. Use the workspace's own region, not the nearest one. Copy it from the workspace Overview page. East Asia is a supported region. \[How-to\]
- **Transport:** streamable HTTP. \[Quickstart\]
- **Auth (recommended):** Microsoft Entra ID. Resource `https://mcp.playwright.microsoft.com`, scope `https://mcp.playwright.microsoft.com/Playwright.Mcp.Tools`. The signed-in identity needs access to the workspace through Azure RBAC. \[Quickstart\]
- **Auth (fallback):** workspace access token in the `x-api-key` header, raw value with no `Bearer` prefix. Disabled by default, less secure, needs Contributor or Owner to create. This project does not use it. \[How-to, Access tokens\]
- **Session model:** `create_browser_session` takes **no parameters** and returns `browserSessionId`, and sometimes a `liveViewUrl`. Every browser tool needs that ID. Calls on one session run in order, so don't send concurrent actions. Idle sessions are cleaned up after **15 minutes**, but an explicit `close_browser_session` is still required. Closed or expired sessions can't be reopened. A session belongs to its creator. \[How-to\]
- **Browser, OS, viewport, locale and user agent can't be set** when a session is created. \[How-to\]
- **Tools.** The docs list 22 tools. The study's workspace offered 24: the same 22 plus `browser_list_secrets` and `browser_fill_secrets`, which fill passwords from the workspace secret store. \[How-to, and the Day 2 check\]
- **Limits:** service command timeout 3 min 30 s, max wait 180 s, inline response 1 MiB, snapshot text 64 KiB (truncated and marked), inline screenshot 768 KiB, uploads 10 MiB per file. \[How-to\]
- **Security guidance:** allow only the tools a task needs, treat page content as untrusted (prompt injection), keep `browser_evaluate` and `browser_run_code` off unless reviewed, never put tokens in prompts, source or `mcp.json`. \[How-to\]

## 2. How the code connects

- **Sign-in.** `lib/auth.py` gets Entra ID tokens from the `azd` login: one scope for the MCP server, one for Azure OpenAI. Tokens last about an hour; `EntraBearerAuth` caches the token, renews it 5 minutes before it expires, and retries once on a `401`.
- **The code opens and closes the browser session, not the model.** The model only gets the tools a task needs (`lib/agent.py` lists the tool sets). Closing in a `finally` block means the session is closed even when the agent fails, which the docs ask for.
- **One MCP connection for the whole run** (`client.session(...)` in `lib/browser.py`). With `get_tools()`, the LangChain adapter opens a new MCP connection for every tool call. Whether a browser session survives across MCP connections isn't stated. \[Not in docs\] Holding one connection avoids the question.
- **One tool call at a time.** Many models call several tools at once, but the service wants one action at a time per session. The standing instructions ask for that, and the Day 5 `repeat-serial` mode also turns off parallel tool calls in the model.
- **The exact format of the create result** (JSON text or structured content) isn't documented. \[Not in docs\] `read_session_details` in `lib/browser.py` handles both.
- **Settings** come from `.env`, read by `lib/config.py`. Nothing is hard-coded.

## 3. Headed or headless?

The docs don't say. \[Not in docs\] The Day 2 check (`uv run main.py day2-check`) measures it with a small script run in the page. How to read its result:

| Signal | Points to headless | Points to headed |
| --- | --- | --- |
| `userAgent` | contains `HeadlessChrome` | normal `Chrome/` or `Edg/` |
| `outerSize` | `[0, 0]` or equal to `innerSize` | larger than `innerSize` (window frame) |
| `pluginCount` | `0` | above `0` |
| `webdriver` | `true` either way under automation, so it doesn't settle it | |
| Live View | no `liveViewUrl` | a working Live View |

**Study result:** user agent `HeadlessChrome/159` on Linux, outer size equal to inner size (1280×720), 0 plugins, `webdriver` true. The sessions run headless, even though Live View works.

## 4. Known limits and gotchas

- **Preview enablement.** If every call fails with `Forbidden` or `Unauthorized` even with a good token, check that the workspace is enabled for the remote MCP preview.
- **Region in the URL.** It must match the workspace region exactly. Copy the address from the Overview page into `.env`, don't type it.
- **Account type.** If your Azure subscription sits under a personal Microsoft account, signing in picks that account's default directory. Sign in with the tenant that holds the workspace. \[Not in docs\]
- **15-minute idle cleanup.** A long model pause can lose the session. Keep each run short and close explicitly.
- **No session options.** You can't pick Chromium or Edge, the viewport or the user agent.
- **Big pages.** Snapshots over 64 KiB get truncated. Use `browser_snapshot` with `target` or `depth`, or `browser_find`, to stay small. Screenshots over 768 KiB fail with `OutputTooLarge`, so use JPEG or a smaller target.
- **Timeouts.** Service commands time out at 3 min 30 s, so the client timeout is 240 s.
- **Errors to expect:** `Unauthorized` (token or workspace ID), `Forbidden` (RBAC, or not the session owner), `SessionExpired`/`SessionClosed` (create a new one), `QuotaExceeded` (close unused sessions), `RateLimited` (back off), `BrowserUnavailable` (retry if `retryable` is true). Errors include a correlation ID, which is useful in notes.
- **Prompt injection.** Pages are untrusted input to the model. Read-only tools by default; `browser_click` and the secret tools only for the sign-in step, with the password filled by the service from Key Vault, never by the model.
- **Package status.** `langchain-mcp-adapters` is no longer actively developed. LangChain points to `langchain[mcp]>=1.4.0` (`from langchain.mcp import MCPAdapter`), which is in beta. The code works with the pinned versions in `requirements.txt`. \[Not in docs: migration path\]

## 5. Session recording

The remote MCP server records a session only when the client sends the header `x-ms-enable-sessionartifacts: Enabled` ([Save and view browser session recordings](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/capabilities/session-recording)). With it, each session is saved as a Playwright trace in the workspace's storage account and plays back under **Browser sessions > Browser activity log**, with the actions, before and after views, and billable time. `lib/recording.py` adds the header to every MCP request and notes each session ID in `out\sessions.log`.

Viewing a trace needed two one-time additions on the storage account (README section 3.5, step 3): the Storage Blob Data Reader role for your account and a CORS rule for `https://trace.playwright.dev`.

Other findings:

- The remote MCP server has **no video tool**. **Live View** shows the session in real time; to capture video of it, screen-record the screen while Live View is open. The Day 2 check can do this with ffmpeg (`lib/screen_recorder.py`).
- `browser_take_screenshot` returns screenshots inline, so the code saves one per step.
- The **Browser activity log** lists each session with start, end, billable time, status, browser type, OS and creator.

## Sources

- [Quickstart: automate browser tasks with the remote MCP server](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/quickstart-automate-browser-tasks-remote-mcp) (Microsoft Learn)
- [Automate browsers with the Playwright Workspaces remote MCP server](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/how-to-playwright-workspaces-remote-mcp) (Microsoft Learn: tools, limits, errors, regions)
- [Save and view browser session recordings](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/capabilities/session-recording) (Microsoft Learn)
- [Manage workspace access tokens](https://learn.microsoft.com/en-us/azure/app-testing/playwright-workspaces/how-to-manage-access-tokens) (Microsoft Learn)
- [What is Playwright Workspaces?](https://learn.microsoft.com/azure/app-testing/playwright-workspaces/overview-what-is-microsoft-playwright-workspaces) (Microsoft Learn: Live View, Take Control, regions)
- [StreamableHttpConnection reference](https://reference.langchain.com/python/langchain-mcp-adapters/sessions/StreamableHttpConnection) (LangChain: `auth` and `headers` fields)
- [langchain-mcp-adapters README](https://github.com/langchain-ai/langchain-mcp-adapters) (LangChain: sessions, deprecation notice)
- [LangChain MCP docs](https://docs.langchain.com/oss/python/langchain/mcp) (LangChain: `langchain[mcp]` successor)
