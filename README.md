# Bytos Helper

Bytos Helper 0.1 is a Windows desktop assistant from [Bytosis Consulting](https://bytosbots.com). It is built for SAP work: SAP GUI for Windows and SAP Fiori in the browser. With the user's approval it can read the screen, drive the UI, read and write Excel, Word, and PDF files, and look up Jira Cloud issues and ServiceNow incidents.

The language-provider credential stays on the Bytos Helper service. The desktop window never ships with it.

## Architecture

Python is the whole product. SAP GUI Scripting, Windows UI Automation (`pywinauto`), screenshots (`mss`), and the Office libraries are Python-native, so the chat window and the agent share one process. A separate FastAPI service holds the provider credential, rate limits, and usage records. PySide6 draws a native Windows window, and PyInstaller packages that window as an onedir build so the Qt libraries stay in their own files.

```mermaid
flowchart TB
  subgraph desktop [Windows desktop]
    UI[Bytos Helper window]
    Loop[Agent loop: observe, plan, act, verify]
    Observe[Screenshot, OCR, UI Automation]
    SAP[SAP GUI Scripting adapter]
    Docs[Excel, Word, PDF tools]
    Creds[Credential store]
    UI --> Loop
    Loop --> Observe
    Loop --> SAP
    Loop --> Docs
    Loop --> Creds
  end
  subgraph service [Bytos Helper service]
    API[HTTP API]
    Guard[Per-user tokens, rate limit, usage meter]
    Provider[Provider interface]
    API --> Guard
    API --> Provider
  end
  Loop -->|chat turns| API
  Provider -->|credential configured| Upstream[Upstream language API]
  Provider -->|credential missing| Demo[Demonstration mode]
  Creds --> Jira[Jira Cloud]
  Creds --> Snow[ServiceNow]
```

The agent prefers SAP GUI Scripting, then the UI Automation tree, and uses mouse coordinates only when those cannot reach a control. Every tool that can change data stops for an approval dialog. A red Stop button stays above other windows, and Ctrl+Alt+X requests the same stop. Screenshots are downscaled to at most 1024×768 JPEG before a vision turn.

Public model names are **Bytos Standard** and **Bytos Vision**. The service maps those names to the upstream model ids in `.env`. Clients cannot pass an arbitrary upstream model id.

## What works in 0.1

- Chat window branded Bytos Helper, with an action log, an approval dialog, and the Stop control.
- Agent loop with a SAP-specific system prompt: transaction codes, status-bar message types, F4 value help, Fiori tiles, and a refusal to type SAP passwords.
- SAP GUI Scripting adapter for the first session (Windows, scripting enabled). Elsewhere it reports that scripting is unavailable.
- Screenshot, OCR, and UI Automation adapters that explain themselves when the desktop libraries are missing.
- Excel, Word, and PDF tools. PDF creation is a plain Latin-text page. Reading uses pypdf and pdfplumber.
- Read-only Jira Cloud search and issue fetch, and read-only ServiceNow incident search and fetch.
- Credentials in Windows Credential Manager via `keyring`, with an encrypted file fallback when Credential Manager is unavailable.
- Service that streams chat completions, issues per-user access tokens, rate-limits each user, and stores token usage in SQLite for later billing.
- Demonstration mode when `XAI_API_KEY` is empty: the service stays up and says that planning is limited.

## Limits in 0.1

- Usage is recorded and ready for billing. There is no invoice integration.
- The desktop loop calls the non-streaming endpoint so tool calls stay atomic. The service still exposes a streaming response, and the client includes a parser for it.
- Windows OCR runs when the WinRT bindings are present; Tesseract is the engine that returns text today. Install Tesseract to enable OCR.
- SAP GUI Scripting, UI Automation, global hotkeys, and real mouse or keyboard input run on Windows. On other systems the same code reports that those capabilities are unavailable.
- Fiori is driven through the browser's UI Automation tree and the keyboard. There is no private Fiori API.
- The assistant does not store or type SAP passwords. The user signs in to SAP Logon.
- PDF writing creates a simple text page or copies existing pages. It is not a full PDF editor.
- The service binds to localhost. Put it behind TLS before anyone outside the machine can reach it.

## Windows setup

Install Python 3.11 or newer, then from this directory:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -e ".[desktop,dev]"
copy .env.example .env
```

Edit `.env`:

- `XAI_API_KEY` — leave empty to run in demonstration mode, or set the upstream credential on the service.
- `BOOTSTRAP_USER_TOKEN` — the access token the window will send. The sample value is `dev-user-token`.
- `ADMIN_TOKEN` — required before `POST /v1/admin/users` will mint further tokens.

Start the service and the window in two terminals:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_backend.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_client.ps1
```

Equivalent commands:

```powershell
python -m bytoshelper.backend
python -m bytoshelper.client
```

In the window, open **Settings**, set the service URL to `http://127.0.0.1:8787`, and paste the access token (`dev-user-token` unless you changed it). Jira and ServiceNow credentials are saved there too. They stay on this computer.

Health check: [http://127.0.0.1:8787/health](http://127.0.0.1:8787/health). `llm` is `ready` when a provider key is configured and `degraded` in demonstration mode.

A capability report that does not open the window:

```powershell
python -m bytoshelper.doctor
```

### SAP GUI Scripting

On the SAP system, set `sapgui/user_scripting` to `TRUE`. In SAP GUI, enable scripting in Options. Open a session and sign in yourself. Bytos Helper attaches to the first session and will not type the logon password.

### OCR

Install [Tesseract](https://github.com/tesseract-ocr/tesseract) and keep `tesseract.exe` on `PATH`. The `pytesseract` package is included in the desktop extra.

## Tests

The unit tests cover the service, the agent loop, documents, connectors, SAP recognition, and the desktop adapters' fallbacks. They do not open a window or call the upstream API.

```powershell
pytest
```

## Windows package

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

This writes:

- `dist\BytosHelper\BytosHelper.exe` — the chat window
- `dist\BytosHelperService\BytosHelperService.exe` — the local service

Copy `.env` next to `BytosHelperService.exe` before starting the packaged service. The build uses PyInstaller `--onedir`. If [Inno Setup](https://jrsoftware.org/isinfo.php) is installed (`ISCC` on `PATH`), the script also compiles `packaging\bytoshelper.iss` into `dist\BytosHelper-Setup-0.1.0.exe`.

## Service API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness and whether the language service is configured |
| POST | `/v1/chat/completions` | Chat turn. `stream: true` returns server-sent events. Bearer user token. |
| GET | `/v1/usage` | Token totals for the calling user, including a per-model breakdown for billing |
| POST | `/v1/admin/users` | Mint a user token. Bearer `ADMIN_TOKEN`. |

`model` on a chat request is `standard` or `vision`.

## Project layout

```
src/bytoshelper/
  agent/        loop, approval policy, SAP system prompt, action log
  backend/      FastAPI service
  client/       PySide6 window and the HTTP planner
  connectors/   keyring store, Jira, ServiceNow
  desktop/      screenshots, OCR, UI Automation, input, stop hotkey
  documents/    Excel, Word, PDF
  llm/          provider interface, upstream client, demonstration provider
  sap/          screen recognition and the scripting adapter
packaging/      PyInstaller entries and the Inno Setup script
scripts/        Windows run and build scripts
tests/          unit tests for the non-GUI behaviour
```

## Licence

Proprietary. Bytosis Consulting. All rights reserved.

PySide6 is used under the LGPL. The Windows build keeps Qt in separate files next to `BytosHelper.exe` (`--onedir`) so those libraries are not folded into one executable. Confirm the packaging with counsel before you ship.
