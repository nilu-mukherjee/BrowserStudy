"""Shared code for the Playwright Workspaces remote MCP browser automation study.

main.py in the project folder starts a day. The work itself lives in this package, one file
per job:

    config.py           StudyConfig: reads every setting from the .env file.
    console.py          Console prints progress and copies it to a log file.
                        EventLog writes timed events, one JSON object per line.
    auth.py             AzureSignIn and EntraBearerAuth: Entra ID tokens from azd, no keys anywhere.
    recording.py        SessionRecorder turns on session recording for every remote browser
                        session, so each one can be replayed in the Browser activity log.
    browser.py          McpConnection opens a connection to the workspace's MCP server.
                        BrowserSession creates, uses and closes one remote browser.
    agent.py            Builds the Azure OpenAI model and BrowserAgent, the LangGraph agent
                        that drives one browser session.
    prompts.py          Every instruction given to the agent, kept in one place.
    quotes.py           QuoteParser and SeenQuotes: read quotes from a page snapshot and
                        remember which ones were already reported.
    live_view.py        LiveView opens a session's Live View, in the default browser or in a
                        pinned Chrome window for recordings.
    screen_recorder.py  ScreenRecorder: optional ffmpeg recording of the whole screen.
    days/               One class per study day: HeadlessCheck, AgentDemo, ChangeTracking,
                        SignedInReport and Day5Experiments.

No file in this package prints or saves a token or a password. The practice site's password
is filled by the service straight from Key Vault (browser_fill_secrets); the model only ever
sees the names of the secrets.
"""
