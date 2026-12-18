<div align="center">

<img src="docs/media/hero.svg" alt="Zuvo: a voice-first agent that operates your Windows PC" width="100%">

# Zuvo

**A voice-first desktop agent that operates your Windows PC, checks its own work, and shows you proof.**

English, Urdu and Roman Urdu · Local-first · Bring your own model

[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6)](#install)
[![Python](https://img.shields.io/badge/backend-Python%203.11%2B%20%C2%B7%20FastAPI-3776AB)](backend/)
[![Electron](https://img.shields.io/badge/HUD-Electron%20%C2%B7%20TypeScript-47848F)](frontend/)
[![Tests](https://img.shields.io/badge/tests-2%2C300%2B%20backend%20%C2%B7%20HUD%20suites-2ea44f)](#quality)
[![Status](https://img.shields.io/badge/status-public%20beta%204.0-orange)](https://github.com/muneeb12011/zuvo/releases/latest)

[Download](https://github.com/muneeb12011/zuvo/releases/latest) ·
[User guide](GUIDE.md) ·
[Architecture](docs/engineering/OVERVIEW.md) ·
[Security](SECURITY.md) ·
[Privacy](PRIVACY.md) ·
[Changelog](CHANGELOG.md)

</div>

---

## Overview

Zuvo is an agent that works on the desktop the way a person does. It uses real applications through UI Automation,
OCR and Chrome, plus the file system and shell. On top of that it adds the guarantees a person can't give at scale:
every risky action needs approval, every claim of "done" is checked by an independent verifier, and every change
lands in an undo journal.

It is built for real work, not demos:

| Area | What it does |
|---|---|
| **Office automation** | Invoices and quotations (Word + PDF with exact totals and tax), Excel and Google Sheets with formats and charts, mail merge, PDF tools, payroll from attendance exports, bank reconciliation, sales reports. |
| **Data entry** | Learns a company's line-of-business application once (`scan_app_form`), then enters records from sheets, PDFs or email with read-back verification. |
| **Leads and outreach** | Finds leads that fit the user's profile, exports a designed PDF, Excel or Google Sheet, and tracks applied, in review and replied. |
| **Reverse engineering lab** | Links [palimpsest](docs/engineering/REVERSE.md) as an MCP server (35 tools): triage, decompile, disassemble, emulate, data-storage mapping and version diffs, plus its graph UI embedded in the HUD. |
| **AI Accounts** | Uses the user's own ChatGPT, Claude and Gemini web accounts. It can ask all of them in parallel and compare the answers, and it can act as a backup brain when API keys fail. |
| **Learning** | Repeated work compiles into skills ("48 s → 6 s"). Teach mode records a task once. A habit detector offers to take over manual routines. |
| **Remote control** | A paired phone PWA (LAN or Tailscale) and WhatsApp self-chat commands, with approvals still enforced on trusted devices. |
| **Offline answers** | Time, arithmetic, conversions and system status answered instantly with no model and no network. |

## Demo

<img src="docs/media/zuvo-promo-preview.gif" alt="Zuvo completing an office task end to end" width="100%">

## Architecture

```mermaid
flowchart LR
    subgraph PC["User's PC (all execution is local)"]
      HUD["Electron HUD<br/>TypeScript"] <-->|"WebSocket · token auth<br/>127.0.0.1 only"| API["FastAPI backend"]
      API --> Loop["Agent loop<br/>plan · act · observe"]
      Loop --> Fast["Fast path · instant answers<br/>compiled skills"]
      Loop --> Tools["260+ tools in 27 groups<br/>UIA · OCR · Chrome · Office · shell"]
      Loop --> Gate{"Policy engine<br/>capabilities · provenance · scope"}
      Gate -->|needs approval| Card["Approval card<br/>HUD or phone"]
      Loop --> Proof["Independent verifier<br/>separate process"]
      Loop --> Store[("memory · traces · replay log<br/>audit chain · undo journal")]
      Tools <-->|stdio MCP| Lab["re-lab (palimpsest)"]
    end
    Loop <-->|failover| LLM["Gemini · Claude · OpenAI · DeepSeek · Groq<br/>Mistral · Cerebras · xAI · Together · OpenRouter · Ollama"]
    Tools <--> SaaS["Gmail · Outlook · Calendar · Slack · GitHub<br/>Notion · HubSpot · any MCP server"]
    Phone["Phone PWA"] <-->|paired device| API
```

| Layer | Implementation |
|---|---|
| HUD | Electron 44, TypeScript (strict), no framework. Plain modules, a CSP-locked renderer, an IPC allowlist and no `webview`. |
| Backend | Python 3.11+, FastAPI and uvicorn. 165 modules and about 82k lines, with a supervised task model and a watchdog. |
| Model layer | 11 providers behind one native tool-calling interface, with automatic failover, model rotation, dynamic toolsets and prompt caching. |
| Desktop control | Windows UI Automation (pywinauto/comtypes), Windows OCR with a RapidOCR fallback, a CDP-driven background Chrome, and window-state repair before every click. |
| Voice | Wake word, local Whisper STT, neural TTS and a native Rust audio front end (`native/`). |
| Extensibility | MCP servers (stdio and remote), HTTP actions, Python plugins, `.zuvopack` skill bundles and an inbound API. |
| Distribution | NSIS installer and signed hot patches (Ed25519, SHA-256 per file, allowlisted paths). These ship fixes the same day without a reinstall. |

A deeper walkthrough, with one document per subsystem, is in [docs/engineering/](docs/engineering/OVERVIEW.md).

## Safety model

An agent that operates a computer needs limits it can't argue its way out of. Zuvo enforces them in code, not in
prompts.

- **Capability tokens.** Each request gets an HMAC-scoped grant, derived from the user's own words, that says which
  apps, sites and files it may touch. Content the agent reads can't widen that grant.
- **Provenance tracking.** Every value is tagged with its source (the user, a file, a web page, an email, another AI).
  Instructions found in data stay data. The internal red-team corpus is fully blocked (66 of 66 attacks).
- **Mandatory approval.** Sending, posting, paying, deleting and installing always show an approval card with the
  exact recipients and text, even in autonomous mode.
- **Proof of work.** A separate verifier process judges results against strict evidence. A "sent" claim needs an API
  receipt or a cleared compose box.
- **Undo and audit.** Reversible changes are journaled. Every action, approval and refusal is written to a
  hash-chained, HMAC-signed log.
- **Secrets.** Keys are sealed with Windows DPAPI and scrubbed from logs, tool results and crash reports.
- **No telemetry.** There are no accounts and no Zuvo server. See [PRIVACY.md](PRIVACY.md).

Details: [Injection defense](docs/engineering/INJECTION-DEFENSE.md) · [Scope lock](docs/engineering/SCOPE-LOCK.md) ·
[Screen safety](docs/engineering/SCREEN-SAFETY.md) · [Contracts](docs/engineering/CONTRACTS.md).

## Install

1. Download `Zuvo-Setup-<version>.exe` from the [latest release](https://github.com/muneeb12011/zuvo/releases/latest).
   The beta isn't code-signed yet, so Windows SmartScreen may ask you to confirm (**More info → Run anyway**).
2. On first start, Zuvo provisions its own isolated Python runtime. This takes a few minutes and needs internet once.
3. Pick a model provider. A free Gemini key is enough, and Ollama runs fully local.
4. Say **"Hey Zuvo"**, or press the hotkey and type.

Requirements: Windows 10 or 11, about 3 GB of disk. macOS and Linux builds exist and are experimental. The
[user guide](GUIDE.md) covers the first ten minutes.

## Development

```powershell
# Backend
cd backend
python -m venv venv; .\venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000

# HUD (second terminal)
cd frontend
npm ci
npm start
```

### Quality

| Check | Command |
|---|---|
| Backend tests (2,300+) | `cd backend; python -m pytest -q -p no:cacheprovider` |
| HUD tests (jsdom) | `cd frontend; npm run build; cd ui-test; npm test` |
| Lint | `cd backend; ruff check .` (config in `backend/pyproject.toml`, also a pre-commit hook) |
| Privacy gate | `python tools/privacy_scan.py` |

CI runs the backend suite on `windows-latest` and the privacy gate on every push and pull request
([ci.yml](.github/workflows/ci.yml)). The live model benchmarks (`test_bench`, `test_evals`) need real providers and
run locally.

### Releasing

Two channels, both signed with the maintainer's Ed25519 key:

- **Hot patches** carry backend and HUD files: `python tools/make_patch.py --notes "..."`, then upload to the
  `hotpatches` release. Installed clients verify the signature, each file's hash and an allowlist of paths before
  they apply anything. [`ship-zuvo.ps1`](ship-zuvo.ps1) runs the whole flow.
- **The re-lab package** (palimpsest) uses `python tools/make_relab_pack.py --src <path>` and the `re-lab` release.

See [CONTRIBUTING.md](CONTRIBUTING.md) for conventions and the review checklist.

## Repository layout

```
backend/            FastAPI service, agent loop, tools, policy engine, tests
  app/tools/        tool implementations (one module per domain)
  app/mobile_web/   phone PWA served by the backend
frontend/           Electron main process, preload and HUD (TypeScript)
  ui-test/          jsdom test suites for every HUD surface
native/             Rust audio front end (wake word, capture)
installer/          NSIS installer assets and the first-run bootstrap
tools/              release tooling: hot patches, re-lab package, privacy scan
docs/engineering/   one design document per subsystem
```

## Project status

Zuvo is in public beta (4.0). It is used daily on real office workloads. Known limits are documented honestly in
[OVERVIEW.md § Honest limits](docs/engineering/OVERVIEW.md#honest-limits), and planned work is in
[ROADMAP.md](ROADMAP.md). Bugs and feature requests go to [issues](https://github.com/muneeb12011/zuvo/issues).
Security reports go through [SECURITY.md](SECURITY.md).

## License

Proprietary. Copyright © 2026 Muneeb. All rights reserved. See [LICENSE](LICENSE).
