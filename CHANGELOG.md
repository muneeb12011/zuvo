# Changelog

All notable changes to Zuvo. Installed clients receive most of these as signed hot patches, with no reinstall.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## 4.0.0-beta.2 hot patches, 2026-12-19

### Added
- **AI Accounts: Ask all.** One question goes to every connected ChatGPT, Claude and Gemini account in parallel, and
  the answers appear side by side with timings. "Compare and merge" hands them to Zuvo for one combined answer. The
  `ask_ai_council` tool does the same from chat.
- **Backup brain.** When API keys fail for non-network reasons (quota, a rejected key, a retired model), the user's
  default AI account answers instead. On by default, with a switch in AI Accounts.
- **Reverse engineering lab for every user.** palimpsest ships as a signed package (`re-lab` release) with its own
  isolated environment and a daily update check. Its graph and pseudocode UI is embedded in the HUD. Zuvo loads
  programs into it (`open_re_lab path=...`) and reopens the last five.
- Office & Automation redesign: status rails, numbered groups, a ledger-style Today view and a responsive narrow
  layout.

### Changed
- Triage, decompile and diff requests route to the lab's `re_lab_*` tools whenever the lab is linked.
- Building the system prompt is about 3.5× faster (schema setup runs once per store, and the habit scan is cached).
- The greeting follows the PC's clock ("up late?" after 10 pm).

### Fixed
- Buttons in the top 44 px of full pages (the lab's Close, the tabs) were not clickable because the header's drag
  region sat underneath them.

## 4.0.0-beta.2 hot patches, 2026-12-18

### Added
- WhatsApp remote control from the user's own self-chat, with approvals still enforced at the PC or the paired phone.
- Phone app: a Home screen (today, khata, skills), a share target for bills and files from any Android app, night
  shift and screen jobs while away.
- Today (aaj ka hisaab), a voice khata (udhaar ledger), skill speed badges and Urdu teach mode.
- End-to-end lead hunts: the `.zuvoleads` file, PDF, Excel and Google Sheets exports, and stage and reply tracking.
- Task receipts with Undo all, and an automation finder for repeated manual work.
- Instant answers with no model or network for common questions, plus an offline reply.
- `excel_edit` and `word_edit` change existing workbooks and documents in one call.

### Fixed
- Clicks are refused on a screen that changed since the last look, and minimised or resized windows are restored
  before acting.
- The header window controls are clickable again.

## 4.0.0-beta.2, 2026-12-03

- Installers for Windows, plus experimental macOS and Linux builds. The executable is renamed to `Zuvo.exe`, and
  settings are kept.
- Office and sales work: Excel, Word and PDF, invoices and quotations, company-software data entry, Outlook without
  screen clicking, and CRM import files.

## 4.0.0-beta.1, 2026-11-29

- First public beta under the Zuvo name (formerly Jarvis 3.x).
