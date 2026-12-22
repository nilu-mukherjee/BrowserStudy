# Browser automation study: Playwright Workspaces remote MCP + LangGraph on Azure

A LangGraph agent drives cloud browsers in an Azure **Playwright Workspace** through its **remote MCP server**, using a **gpt-4.1-mini** model on **Azure OpenAI**, and signs in to a website with a password the service reads from **Azure Key Vault** (the workspace *secret store*), so the model never sees it.

The project was built for a five-day browser automation research study (December 2026). Each day tests one question:

| Day | Command | What it tests |
| --- | --- | --- |
| 2 | `day2-check` | Connect with an Entra ID token, list the tools, check whether the browser runs headed or headless (no model involved) |
| 2 | `day2-agent` | The agent picks its own steps on public pages |
| 3 | `day3` | Sign-in with Key Vault secrets, then track which quotes are new since the last run |
| 4 | `day4` | One long signed-in run: read 10 pages, summarise each new author, write a report |
| 5 | `day5 --mode ...` | Break it on purpose: bot-detection page, repeated runs, hand-off to a person in Live View |

The practice website is the public demo site [quotes.toscrape.com](https://quotes.toscrape.com). No keys or passwords are stored in the code: every Azure call uses an Entra ID token from the Azure Developer CLI (`azd`) login.

---

## Contents

1. [Project layout](#1-project-layout)
2. [Installation](#2-installation)
3. [How to do: Azure setup](#3-how-to-do-azure-setup)
   - [3.1 Sign in and set your names](#31-sign-in-and-set-your-names)
   - [3.2 Playwright Workspace](#32-playwright-workspace)
   - [3.3 Azure OpenAI](#33-azure-openai)
   - [3.4 Key Vault and the workspace secret store](#34-key-vault-and-the-workspace-secret-store)
   - [3.5 Session recording and the trace viewer](#35-session-recording-and-the-trace-viewer)
   - [3.6 The settings file (.env)](#36-the-settings-file-env)
   - [3.7 Cost and clean-up](#37-cost-and-clean-up)
4. [Usage](#4-usage)
5. [Example output](#5-example-output)
6. [Troubleshooting](#6-troubleshooting)
7. [License](#7-license)
8. [Contributors and contact](#8-contributors-and-contact)

---

## 1. Project layout

```text
BrowserStudy/
├── .env.example              Settings with placeholders: copy it to .env
├── .gitignore                Keeps .env, out/, .venv and .vscode off GitHub
├── GUIDE.md                  Background: what the Microsoft docs confirm, design choices, findings
├── README.md                 This file
├── main.py                   Starts any day:  uv run main.py <day> [options]
├── pyproject.toml            The libraries for uv
├── requirements.txt          Exact library versions for pip
├── uv.lock                   uv's lock file (exact versions)
└── lib/                      All the study code
    ├── __init__.py           Short map of the package
    ├── agent.py              Azure OpenAI model, allowed tool sets, BrowserAgent (LangGraph)
    ├── auth.py               AzureSignIn, EntraBearerAuth: Entra ID tokens from azd
    ├── browser.py            McpConnection, BrowserSession: open, use and close one remote browser
    ├── config.py             StudyConfig: reads every setting from .env
    ├── console.py            Console (progress + log file), EventLog (timed JSON lines)
    ├── live_view.py          LiveView: opens a session's Live View
    ├── prompts.py            Every instruction given to the agent
    ├── quotes.py             QuoteParser, SeenQuotes: change tracking on the practice site
    ├── recording.py          SessionRecorder: records every browser session (see 3.5)
    └── days/
        ├── __init__.py
        ├── day2_agent.py     Day 2: the agent picks its own steps
        ├── day2_check.py     Day 2: headless check
        ├── day3.py           Day 3: sign-in and change tracking
        ├── day4.py           Day 4: long signed-in run with a report
        └── day5.py           Day 5: bot detection, repeat runs, hand-off
```

Two more appear on your PC and are not in the repository: `.env`, your own settings (copied from
`.env.example`), and `out\`, which holds everything a run produces, including the saved quote lists
the code reads on later runs (`day3-state.json`, `day4\state.json`).

---

## 2. Installation

### Requirements

| What | Version used in the study | Why |
| --- | --- | --- |
| Windows, macOS or Linux | Windows 11 | The study ran on Windows 11; macOS and Linux have not been tried |
| PowerShell | any recent | The setup commands in section 3 are PowerShell; on macOS and Linux, install PowerShell 7 and use `pwsh` |
| Git | any recent | To clone the repository |
| Python | CPython 3.14.11 | `pyproject.toml` asks for 3.14 or newer |
| uv (recommended) | 0.13.15 | Creates `.venv` and installs the exact versions from `uv.lock` |
| Azure Developer CLI (`azd`) | any recent | The code gets its Entra ID tokens from this login |
| Azure CLI (`az`) | 2.94.1 checked | The one-time Azure setup commands in section 3 |
| Google Chrome | any recent | Optional, for `--live` (the pinned Live View window on Windows); set its path in `CHROME_PATH` (3.6) |
| Azure subscription | with Owner rights | To create resources and give roles (section 3) |

### Get the code

Clone the repository and open the new folder in PowerShell:

```powershell
git clone https://github.com/nilu-mukherjee/BrowserStudy.git
cd BrowserStudy
```

Run the commands in this README from that folder.

### Install the Python libraries

**Option A, uv (recommended).** Nothing to install by hand: the first `uv run` creates `.venv` and installs every library at the version in `uv.lock`.
```powershell
uv sync
```

**Option B, pip.**

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On macOS and Linux, use `.venv/bin/python` in place of `.venv\Scripts\python.exe`:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

`requirements.txt` holds the same 68 pinned versions as `uv.lock`. The eight libraries the code imports directly are at the top: `mcp`, `httpx`, `azure-identity`, `langchain`, `langchain-core`, `langchain-openai`, `langchain-mcp-adapters` and `langgraph`. Keep `mcp` at **1.30.0**: newer releases renamed the client API this code uses.

---

### Run it with your own account

The repository holds no credentials. Each person uses their own Azure account and settings:

1. Set up your own Azure resources (section 3).
2. Copy `.env.example` to `.env` and fill in your own addresses and IDs (section 3.6). Git ignores `.env`, so it stays on your PC.
3. Sign in with your own account: `azd auth login --tenant-id <your-tenant-id>`.
4. Save your own test login in your own Key Vault (section 3.4).

The names shown in this README, such as `nilu-browser-study` and `kv-nilu-study-8579`, are the ones used in the study. Replace them with yours.

---

## 3. How to do: Azure setup

Every step is written out here with its commands; the project has no setup scripts. Run the commands in **PowerShell**, in the project folder. You do this once. Most of the 20 to 30 minutes is waiting for Azure.

```text
              Entra ID token (azd)                      Entra ID token (azd)
  main.py  ───────────────────────►  Playwright Workspace  ◄──── remote MCP server
     │                                 │  (East Asia)          https://<region>.mcp.playwright.microsoft.com/...
     │                                 │
     │                                 ├── managed identity ──► Key Vault (secrets)    "Key Vault Secrets User"
     │                                 └── managed identity ──► Storage account (traces) "Storage Blob Data Contributor"
     │
     └────────────────────────────────►  Azure OpenAI (gpt-4.1-mini)          your account: "Cognitive Services OpenAI User"
```

Values used in the study, for reference:

| Item | Value in the study |
| --- | --- |
| Resource group | `rg-browser-study` |
| Playwright Workspace | `nilu-browser-study`, region **East Asia** (`eastasia`) |
| Azure OpenAI | `aoai-nilu-study-1207`, region **East US 2** (`eastus2`), deployment `gpt-4.1-mini` |
| Key Vault | `kv-nilu-study-8579`, region East Asia |
| Practice site | `quotes.toscrape.com` |

### 3.1 Sign in and set your names

Both CLIs must be signed in to the directory (tenant) that holds your subscription. The code uses the `azd` login; the setup commands below use `az`.

```powershell
azd auth login --tenant-id <your-tenant-id>
az login --tenant <your-tenant-id>
```

Set the names once. The later steps reuse these variables, so keep the same PowerShell window open (or run this block again):

```powershell
$sub       = "<your-subscription-id>"
$rg        = "rg-browser-study"
$workspace = "nilu-browser-study"          # your Playwright Workspace name
$aoai      = "aoai-<yourname>-study-1234"  # Azure OpenAI name, must be unique across Azure
$kv        = "kv-<yourname>-study-1234"    # Key Vault name, 3 to 24 characters, unique across Azure

az account set --subscription $sub
$me   = az ad signed-in-user show --query id -o tsv
$wsId = "/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.LoadTestService/playwrightWorkspaces/$workspace"
```

Start your `.env` from the example (first time only), and define a small helper that fills in one line of it. The steps below use it to save each value where the code reads it:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
function Set-EnvValue($name, $value) { (Get-Content .env) -replace "^$name=.*", "$name=$value" | Set-Content .env }
```

Check that a token for the MCP server can be issued, printing only its expiry so the token itself never shows:

```powershell
az account get-access-token --scope https://mcp.playwright.microsoft.com/Playwright.Mcp.Tools --query expiresOn -o tsv
```

> If your subscription sits under a personal Microsoft account, always sign in with `--tenant-id` / `--tenant`, or the CLIs pick that account's default directory and the workspace isn't found.

### 3.2 Playwright Workspace

Create it in the Azure portal, following Microsoft's [quickstart for the remote MCP server](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/quickstart-automate-browser-tasks-remote-mcp):

1. Create the resource group if you don't have it:

   ```powershell
   az group create --name $rg --location eastasia
   ```

2. Create a **Playwright Workspace** in that resource group, with the name you put in `$workspace`. Pick a region that supports the remote MCP server; the study used **East Asia**.
3. Make sure the workspace is **enabled for the remote MCP preview**. If every call fails with `Unauthorized` or `Forbidden` even with a good token, this is the first thing to check.
4. Turn on the workspace's **system-assigned managed identity**. Step 3.4 gives it read access to Key Vault, and session recording (3.5) uses it to write traces. Check it is on:

   ```powershell
   az resource show --ids $wsId --api-version 2026-11-10-preview --query identity.type -o tsv
   ```

   It should print `SystemAssigned`.
5. Open the workspace **Overview** page and copy the **MCP endpoint**. It looks like:

   ```text
   https://<region>.mcp.playwright.microsoft.com/playwrightworkspaces/<workspace-id>/mcp
   ```

   The region in the address must be the workspace's own region. Copy it, don't type it, and save it in `.env`:

   ```powershell
   Set-EnvValue PLAYWRIGHT_MCP_URL "<the MCP endpoint you copied>"
   ```

**Access.** The code signs in with Entra ID, scope `https://mcp.playwright.microsoft.com/Playwright.Mcp.Tools`. Your account needs access to the workspace through Azure RBAC; as Owner of the subscription you already have it. Workspace access tokens (`x-api-key` header) are a fallback that this project does not use.

### 3.3 Azure OpenAI

The agent's model, with key sign-in turned off so only Entra ID works.

**1. Register the resource provider** (free, one time per subscription, a few minutes; does nothing if already registered):

```powershell
az provider register --namespace Microsoft.CognitiveServices --wait
```

**2. Create the Azure OpenAI resource** (kind `OpenAI`, SKU `S0`) and turn off key sign-in:

```powershell
az cognitiveservices account create --name $aoai --resource-group $rg --location eastus2 `
  --kind OpenAI --sku S0 --custom-domain $aoai --yes
$aoaiId = az cognitiveservices account show --name $aoai --resource-group $rg --query id -o tsv
az resource update --ids $aoaiId --set properties.disableLocalAuth=true --output none
```

**3. Deploy the model** (`gpt-4.1-mini`, version `2025-04-14`, Global Standard, capacity 30). If you pick another deployment name, put it in `AZURE_OPENAI_DEPLOYMENT` in `.env`:

```powershell
az cognitiveservices account deployment create --name $aoai --resource-group $rg `
  --deployment-name gpt-4.1-mini --model-name gpt-4.1-mini --model-version 2025-04-14 `
  --model-format OpenAI --sku-name GlobalStandard --sku-capacity 30
```

**4. Give your own account access** to this resource only:

```powershell
az role assignment create --assignee $me --role "Cognitive Services OpenAI User" --scope $aoaiId
```

**5. Save the endpoint in `.env`**, where the code reads it:

```powershell
$endpoint = az cognitiveservices account show --name $aoai --resource-group $rg --query properties.endpoint -o tsv
Set-EnvValue AZURE_OPENAI_ENDPOINT $endpoint
```

**How the code uses it** (`lib/agent.py`): `AzureChatOpenAI` with `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT` (`gpt-4.1-mini`) and `AZURE_OPENAI_API_VERSION` (`2024-10-21`) from `.env`, temperature 0, and an Entra ID token for `AZURE_OPENAI_SCOPE` (`https://cognitiveservices.azure.com/.default`) instead of an API key.

**Notes from the study**

- A new role can take a few minutes to start working. A `401` or `PermissionDenied` straight after step 4 usually clears on its own.
- Azure OpenAI's content filter refused requests to copy long quoted text from pages. The code therefore reads quotes from the page snapshot itself and only asks the model for summaries.
- Long runs hit rate limits; Days 4 and 5 retry model calls up to 8 times.

### 3.4 Key Vault and the workspace secret store

This lets the agent sign in to the practice site without the password ever reaching the model or the code. The password lives in Key Vault; the workspace reads it and types it into the page when the agent calls `browser_fill_secrets`.

**1. Register the resource provider** (does nothing if already registered):

```powershell
az provider register --namespace Microsoft.KeyVault --wait
```

**2. Create the vault** with the Azure RBAC permission model (no access policies) and soft delete kept for 7 days:

```powershell
az keyvault create --name $kv --resource-group $rg --location eastasia `
  --enable-rbac-authorization true --retention-days 7
$kvId  = az keyvault show --name $kv --query id -o tsv
$kvUri = (az keyvault show --name $kv --query properties.vaultUri -o tsv).TrimEnd('/')
```

**3. Give access.** Your account can write secrets; the workspace's managed identity can only read them:

```powershell
az role assignment create --assignee $me --role "Key Vault Secrets Officer" --scope $kvId

$wsPrincipal = az resource show --ids $wsId --api-version 2026-11-10-preview --query identity.principalId -o tsv
az role assignment create --assignee-object-id $wsPrincipal --assignee-principal-type ServicePrincipal `
  --role "Key Vault Secrets User" --scope $kvId
```

**4. Save the test login.** The user name is `study-test-user`. The password is a random 20-character throwaway made here and never printed (`--output none` stops `az` from echoing the value back):

```powershell
az keyvault secret set --vault-name $kv --name portal-username --value study-test-user --output none

$chars = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'.ToCharArray()
$pw = -join (1..20 | ForEach-Object { $chars | Get-Random })
az keyvault secret set --vault-name $kv --name portal-password --value $pw --output none
Remove-Variable pw
```

If either command answers `Forbidden`, the role from step 3 is still starting: wait a minute and run it again.

**5. Show the secret URIs** for the portal form, and note the vault in `.env`:

```powershell
"$kvUri/secrets/portal-username"
"$kvUri/secrets/portal-password"
Set-EnvValue KEY_VAULT_NAME $kv
```

**6. Create the secret store in the portal** (by hand):

1. Open the workspace in the Azure portal, then **Settings > Secret stores**, and create a new secret store.
2. Fill it in with the domain `quotes.toscrape.com` and the two secret URIs from step 5, for the user name and the password. (Form field names may differ slightly from these words.)
3. Save, and copy the new secret store's **ID**.

**7. Save the secret store ID in `.env`**, where the code reads it:

```powershell
Set-EnvValue PLAYWRIGHT_SECRET_STORE_ID "<paste the secret store ID>"
```

**How the code uses it**

- `lib/browser.py` sends the ID in the header `x-ms-secret-store-id` on every MCP request (Day 3 onwards).
- The agent gets two extra tools: `browser_list_secrets` (returns secret **names** only) and `browser_fill_secrets` (the service types the value into the page). The model never sees a password.
- On Day 3, filling the form sometimes needed more than one try; the sign-in prompt in `lib/prompts.py` tells the agent to click the Login control by the target `input[type="submit"]` (it is not a button element) and wait for the text `Logout`.

### 3.5 Session recording and the trace viewer

Every browser session the code opens is recorded as a Playwright trace and can be replayed in the portal under **Browser sessions > Browser activity log** (source type `Mcp`), with each action, before and after views, and billable time.

**1. Workspace side (portal, one time).** Session artifacts must be on, with a storage account linked and the workspace's managed identity holding **Storage Blob Data Contributor** on that storage account. Microsoft's guide: [Save and view browser session recordings](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/capabilities/session-recording). In the study the workspace already had this; check under the storage account's **Access control (IAM)**.

**2. Client side (already in the code).** The server records a session only when the client sends the header `x-ms-enable-sessionartifacts: Enabled`. `lib/recording.py` adds it to every request to `*.mcp.playwright.microsoft.com` and writes each new session ID to `out\sessions.log`. `main.py` turns it on before anything connects.

**3. Viewing traces (one time).** To open a trace in the portal, your account needs read access to the blobs, and the storage account needs a CORS rule for the trace viewer. Put in the name of the storage account linked in step 1 (`pwstrgrgbrowserstudybcc9` in the study):

```powershell
$storage   = "<storage account name>"
$storageId = az storage account show --name $storage --query id -o tsv

az role assignment create --assignee $me --role "Storage Blob Data Reader" --scope $storageId

az storage account blob-service-properties cors-rule add --account-name $storage `
  --allowed-origins https://trace.playwright.dev --allowed-methods GET OPTIONS `
  --allowed-headers "*" --exposed-headers "*" --max-age 3600
```

The role is on that storage account only. It can take a few minutes to start working. Check the CORS rule with `az storage account blob-service-properties show --account-name $storage --query cors`.

### 3.6 The settings file (.env)

Every setting lives in `.env` in the project folder; nothing is written in the code. `lib/config.py` reads it with python-dotenv when a day starts. If a value the run needs is missing, the run stops with a message that names it. A value set in the environment wins over the file.

| Setting | Study value | Where it comes from |
| --- | --- | --- |
| `PLAYWRIGHT_MCP_URL` | `https://eastasia.mcp.playwright.microsoft.com/playwrightworkspaces/<workspace-id>/mcp` | Workspace Overview page (3.2) |
| `PLAYWRIGHT_MCP_SCOPE` | `https://mcp.playwright.microsoft.com/Playwright.Mcp.Tools` | Fixed by the service |
| `PLAYWRIGHT_SECRET_STORE_ID` | the secret store's ID | Portal, 3.4 step 6 |
| `AZURE_OPENAI_ENDPOINT` | `https://aoai-nilu-study-1207.openai.azure.com/` | 3.3 step 5 |
| `AZURE_OPENAI_DEPLOYMENT` | `gpt-4.1-mini` | 3.3 step 3 |
| `AZURE_OPENAI_API_VERSION` | `2024-10-21` | Leave unless you need another |
| `AZURE_OPENAI_SCOPE` | `https://cognitiveservices.azure.com/.default` | Fixed by the service |
| `KEY_VAULT_NAME` | `kv-nilu-study-8579` | 3.4; the code doesn't read it |
| `PRACTICE_SITE` | `https://quotes.toscrape.com` | Leave for the study days |
| `OUTPUT_FOLDER` | `out` | Results folder, inside the project folder |
| `CHROME_PATH` | `C:\<your-chrome-folder>\chrome.exe` | Only for `--live`: put where `chrome.exe` is on your PC |
| `STEP_PAUSE` | not set (4 seconds) | Optional: pause between Day 2 check steps |
| `DAY5_RUNS` | not set (3 runs) | Optional: how many Day 5 repeat runs |

`.env` holds IDs and addresses, never a password or key: sign-in uses the `azd` login, and the practice site's login stays in Key Vault. `.env.example` has the same lines with placeholders.

VS Code reads its own copy of the MCP address in `.vscode\mcp.json`, which Git ignores. To use the server there, create that file with the content below and set its `url`. Change it too if you change `PLAYWRIGHT_MCP_URL`. VS Code signs in with Entra ID itself when you start the server.

```json
{
  "servers": {
    "playwrightWorkspace": {
      "type": "http",
      "url": "https://<region>.mcp.playwright.microsoft.com/playwrightworkspaces/<workspace-id>/mcp",
      "headers": {
        "x-ms-enable-sessionartifacts": "Enabled"
      }
    }
  }
}
```

### 3.7 Cost and clean-up

- **Playwright Workspace:** billed by browser session time. The study's trial had 100 test minutes; each session's billable time shows in the Browser activity log. The code always closes its sessions in a `finally` block; idle sessions are otherwise only cleaned up after 15 minutes.
- **Azure OpenAI (S0):** pay per token.
- **Key Vault (Standard):** charged per operation; the study used very few.

When the study is over, delete what you no longer need, for example:

```powershell
az cognitiveservices account delete --name $aoai --resource-group $rg
az keyvault delete --name $kv
az keyvault purge  --name $kv      # otherwise soft delete keeps it for 7 days
```

Or delete the whole resource group, which removes the workspace too:

```powershell
az group delete --name $rg
```

---

## 4. Usage

Run from the project folder. With uv:

```powershell
uv run main.py day2-check                  # headless check on two public pages, about 1 min
uv run main.py day2-agent                  # the agent picks its own steps, about 1.5 min
uv run main.py day3                        # Key Vault sign-in and change tracking, about 2 min
uv run main.py day4                        # long signed-in run with a report, about 3.5 min
uv run main.py day5 --mode bot             # bot-detection page, under 1 min
uv run main.py day5 --mode repeat          # three timed signed-in runs, about 4 to 5 min
uv run main.py day5 --mode repeat-serial   # the same, one tool call per model turn
uv run main.py day5 --mode mfa --live      # hand-off: you click Login in Live View
```

With pip, replace `uv run` with `.venv\Scripts\python.exe`, for example `.venv\Scripts\python.exe main.py day3` (on macOS and Linux, `.venv/bin/python main.py day3`).

| Option | Works on | Effect |
| --- | --- | --- |
| `--live` | day4, day5 | Pins Live View on the right of the screen. On macOS and Linux it opens in the default browser instead |
| `--mode` | day5 | `mfa`, `bot`, `repeat` (default) or `repeat-serial` |

`uv run main.py --help` lists them. Days 3 to 5 need sections 3.3 and 3.4 done; `day2-agent` needs 3.3; `day2-check` needs only 3.2. Every day reads its settings from `.env` (3.6).

**What each day writes to `out\`**

| Day | Files |
| --- | --- |
| every day | `sessions.log`: one line per browser session (script, session ID, time) |
| day2-check | `results-<time>.md`, `example_com-<time>.png`, `playwright_dev-<time>.png` |
| day2-agent | `agent-session.log` |
| day3 | `day3-state.json` (quotes already seen), `day3-report-run<N>.md` |
| day4 | `day4\` folder: `report.md`, `state.json` (quotes seen), `screenshots\` |
| day5 | `day5\<mode>\` folder: `run.log`, `events.jsonl` (every tool call, timed), `summary.json`, screenshots |

Running a day again replaces its reports and saved state. A Live View tab that shows "Connection failed" after a run is normal: the session has closed.

---

## 5. Example output

From the study runs in December 2026.

**Day 2 check** (`out\results-<time>.md`, 22 Dec 2026), shortened:

```text
# Playwright Workspaces remote MCP check, 22 Dec 2026 14:08
Endpoint: eastasia workspace (ID left out). Sign-in: Entra token from azd.

## Connected
Server: PlaywrightMcpService 1.0.0.0
Tools: 24
- browser_type
  ...
- browser_fill_secrets
  ...
- browser_list_secrets

## Session created
- liveViewUrl: (link)
- recordingUrl: (link)
Live View link offered: yes
```

Headless check result in the study: user agent `HeadlessChrome/159` on Linux, window outer size equal to inner size (1280×720), 0 plugins, `navigator.webdriver` true. The sessions run **headless**.

**Day 4 report** (`out\day4\report.md`, 17 Dec 2026), top of the file:

```text
# Day 4 report: new quotes

Run started 2026-12-17 04:37 +0530, took 2.8 minutes.

- Signed in: True
- Pages read: 10
- Quotes read: 100, already seen: 20, new: 80
- Author pages summarized: 43 of 43
- Browser session closed: True
- Errors: 0
```

Below that, the report has one section per author: a model-written summary of the author page, the new quotes, and a screenshot.

---

## 6. Troubleshooting

| Problem | Likely cause and fix |
| --- | --- |
| `MissingSetting: <NAME> is not set` | Add that line to `.env` (see 3.6 and `.env.example`) |
| `Unauthorized` / `Forbidden` on every MCP call | Workspace not enabled for the remote MCP preview, wrong `PLAYWRIGHT_MCP_URL` in `.env`, or signed in to the wrong tenant (3.1) |
| `401` from Azure OpenAI right after setup | The role is still starting; wait a few minutes |
| `Forbidden` when saving a Key Vault secret | The Key Vault Secrets Officer role is still starting; wait a minute and run the command again |
| Agent signs in but the page still shows the login form | `browser_fill_secrets` sometimes needs another try; it happened in Day 3 and Day 5 runs |
| No recording in the Browser activity log | The header is only sent when `main.py` runs (`lib/recording.py`); also check 3.5 step 1 |
| Trace won't open in the portal | Do section 3.5, step 3, then wait a few minutes for the role |
| Live View tab says "Connection failed" | The session already closed; not an error |
| `ImportError` from `mcp` | A newer `mcp` was installed; reinstall from `requirements.txt` (pins 1.30.0) |

More detail on the service limits and error codes is in `GUIDE.md`, section 4.

---

## 7. License

No license has been chosen for this project yet. Until one is added, please ask the author before reusing or changing the code.

---

## 8. Contributors and contact

- **Nilu Mukherjee**: design, code, Azure setup and study runs.

Questions about the code or the study: contact Nilu Mukherjee.

### Sources

- [Quickstart: automate browser tasks with the remote MCP server](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/quickstart-automate-browser-tasks-remote-mcp) (Microsoft Learn)
- [Automate browsers with the Playwright Workspaces remote MCP server](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/how-to-playwright-workspaces-remote-mcp) (Microsoft Learn)
- [Save and view browser session recordings](https://learn.microsoft.com/en-us/azure/app-testing/playwright-cloud-browsers/capabilities/session-recording) (Microsoft Learn)
- README structure follows [Utrecht University: README files](https://utrechtuniversity.github.io/workshop-computational-reproducibility/chapters/readme-files.html)
