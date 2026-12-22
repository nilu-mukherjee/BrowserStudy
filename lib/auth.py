"""Signing in to Azure with Entra ID, using the Azure Developer CLI (azd) login.

No keys or passwords are used anywhere in the study. Both services take Entra ID tokens:
    - the Playwright remote MCP server (scope .../Playwright.Mcp.Tools)
    - Azure OpenAI (scope https://cognitiveservices.azure.com/.default)

Run `azd auth login` once on this PC; every study day reuses that login. The scopes come
from .env (PLAYWRIGHT_MCP_SCOPE and AZURE_OPENAI_SCOPE).
"""
from __future__ import annotations

import time

import httpx
from azure.identity import AzureDeveloperCliCredential, get_bearer_token_provider


class EntraBearerAuth(httpx.Auth):
    """Puts a current Entra ID token on every request to the MCP server.

    httpx calls this for each request, so the token is always attached without the rest of
    the code having to think about it. The token is cached and renewed shortly before it
    expires (tokens last about an hour). If the server still answers 401, the token is
    renewed once and the request is sent again.

    Args:
        credential: Any azure.identity credential, here AzureDeveloperCliCredential.
        scope: The scope to ask the token for.
        renew_seconds_before_expiry: How early to renew a cached token.
    """

    def __init__(self, credential, scope: str, renew_seconds_before_expiry: int = 300):
        self.credential = credential
        self.scope = scope
        self.renew_seconds_before_expiry = renew_seconds_before_expiry
        self.cached_token = None

    def current_token(self) -> str:
        """Return a token that is valid for at least a few more minutes."""
        token_is_old = (self.cached_token is None or
                        self.cached_token.expires_on - time.time() < self.renew_seconds_before_expiry)
        if token_is_old:
            self.cached_token = self.credential.get_token(self.scope)
        return self.cached_token.token

    def auth_flow(self, request):
        """Called by httpx: add the token, and retry once with a new token on 401."""
        request.headers["Authorization"] = f"Bearer {self.current_token()}"
        response = yield request
        if response.status_code == 401:
            self.cached_token = None
            request.headers["Authorization"] = f"Bearer {self.current_token()}"
            yield request


class AzureSignIn:
    """The study's one Azure login, shared by the MCP connection and the model.

    It wraps AzureDeveloperCliCredential, which asks the azd tool for tokens. Creating one
    AzureSignIn per run means azd is asked once per scope, not once per request.

    Args:
        mcp_scope: Scope for the remote MCP server.
        azure_openai_scope: Scope for Azure OpenAI.
    """

    def __init__(self, mcp_scope: str, azure_openai_scope: str):
        # azd can take a while on its first call of the day, so allow up to a minute.
        self.credential = AzureDeveloperCliCredential(process_timeout=60)
        self.mcp_scope = mcp_scope
        self.azure_openai_scope = azure_openai_scope

    def mcp_server_auth(self) -> EntraBearerAuth:
        """Return the httpx auth object to use on the MCP connection."""
        return EntraBearerAuth(self.credential, self.mcp_scope)

    def azure_openai_token_provider(self):
        """Return the token function that langchain-openai calls before each model request."""
        return get_bearer_token_provider(self.credential, self.azure_openai_scope)
