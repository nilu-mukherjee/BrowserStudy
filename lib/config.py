"""Settings for every study day, read from the .env file in the project folder.

No setting is written in the code. Copy .env.example to .env and fill it in (README section 3.6).
A value already set in the environment wins over the file, so one run can be pointed somewhere
else without editing .env.

The values are read when they are first used, not when this module is imported. So the Day 2
check runs even before Azure OpenAI or the secret store exists, and a missing value stops the
run with a message that names it.
"""
from __future__ import annotations

import os

from dotenv import load_dotenv

# The project folder is the folder above this package (lib\).
PROJECT_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_FILE = os.path.join(PROJECT_FOLDER, ".env")

load_dotenv(ENV_FILE)


class MissingSetting(RuntimeError):
    """A setting the run needs is not in .env (or the environment)."""


def read_setting(name: str) -> str:
    """Return one setting from .env, or raise MissingSetting with what to do about it."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise MissingSetting(f"{name} is not set. Add it to {ENV_FILE} "
                             "(see .env.example and README section 3.6).")
    return value


class StudyConfig:
    """What every study day needs to know: the workspace, the model and where results go.

    Each property reads one line of .env:

        mcp_server_url            PLAYWRIGHT_MCP_URL          the workspace's remote MCP address
        mcp_scope                 PLAYWRIGHT_MCP_SCOPE        Entra ID scope for the MCP server
        azure_openai_scope        AZURE_OPENAI_SCOPE          Entra ID scope for Azure OpenAI
        model_deployment          AZURE_OPENAI_DEPLOYMENT     model deployment name
        azure_openai_api_version  AZURE_OPENAI_API_VERSION    API version langchain-openai sends
        practice_site             PRACTICE_SITE               the practice site used from Day 3 on
        output_folder             OUTPUT_FOLDER               results folder, inside the project folder
        chrome_path               CHROME_PATH                 chrome.exe, only for --live

    read_secret_store_id() and read_azure_openai_endpoint() read PLAYWRIGHT_SECRET_STORE_ID and
    AZURE_OPENAI_ENDPOINT.
    """

    project_folder = PROJECT_FOLDER

    @property
    def mcp_server_url(self) -> str:
        return read_setting("PLAYWRIGHT_MCP_URL")

    @property
    def mcp_scope(self) -> str:
        return read_setting("PLAYWRIGHT_MCP_SCOPE")

    @property
    def azure_openai_scope(self) -> str:
        return read_setting("AZURE_OPENAI_SCOPE")

    @property
    def model_deployment(self) -> str:
        return read_setting("AZURE_OPENAI_DEPLOYMENT")

    @property
    def azure_openai_api_version(self) -> str:
        return read_setting("AZURE_OPENAI_API_VERSION")

    @property
    def practice_site(self) -> str:
        """The practice site's address, without a slash at the end."""
        return read_setting("PRACTICE_SITE").rstrip("/")

    @property
    def output_folder(self) -> str:
        """The results folder: logs, reports, screenshots and saved state."""
        return os.path.join(self.project_folder, read_setting("OUTPUT_FOLDER"))

    @property
    def chrome_path(self) -> str:
        """Google Chrome, used to pin Live View on the screen (--live on Days 4 and 5)."""
        return read_setting("CHROME_PATH")

    def output_path(self, *parts: str) -> str:
        """Build a path inside the results folder, for example output_path("day4", "report.md").

        The folders are not created here; the caller creates them when it writes.
        """
        return os.path.join(self.output_folder, *parts)

    def shown_path(self, path: str) -> str:
        """A path as it should appear in progress lines: relative to the project folder."""
        return os.path.relpath(path, self.project_folder)

    def read_secret_store_id(self) -> str:
        """Return the workspace secret store ID (Day 3 on).

        The MCP server needs it in the x-ms-secret-store-id header before it will fill
        passwords from Key Vault. See README section 3.4.
        """
        return read_setting("PLAYWRIGHT_SECRET_STORE_ID")

    def read_azure_openai_endpoint(self) -> str:
        """Return the Azure OpenAI endpoint, for example https://<name>.openai.azure.com/.

        See README section 3.3.
        """
        return read_setting("AZURE_OPENAI_ENDPOINT")
