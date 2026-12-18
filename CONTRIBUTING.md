# Contributing

Thanks for helping improve Zuvo. This page covers how the code is organised and what a change needs before it merges.

## Setup

See [README § Development](README.md#development). The backend targets Python 3.11+ and the HUD targets Electron 44
with strict TypeScript.

## Conventions

- **Tools** live in `backend/app/tools/<domain>_tools.py` and register with `@tool(name, description, schema)`. Every
  tool belongs to a group in `toolsets.BUILTIN_GROUPS`. Route new groups from the user's words with `_KEYWORDS`.
- **Untrusted output.** A tool that returns text written by someone else (web pages, email, another AI) goes in
  `guard.UNTRUSTED_TOOLS`, so provenance treats it as data.
- **Risky actions** (send, post, pay, delete, install) must go through the approval card. Never add a bypass, including
  for autonomous mode.
- **The HUD** is plain TypeScript with no imports or exports. Each surface is one file with prefixed function names
  (`oa*`, `acct*`, `tdy*`). New features go inside existing pages (for example Office & Automation), not into the main
  HUD header.
- **Hot-patchable files:** backend files ending in `.py .json .txt .js .css .html .svg .png .md`, and HUD `dist/` files
  except `main`, `preload`, `runtime` and `setup-page`. A change outside that set needs a new installer, so call it
  out in the PR.
- **Line endings:** keep each file's existing line endings (several core files are CRLF).
- **Never commit user data:** `backend/procedures.json`, `standing_prefs.json`, `intel_bench.json`, `backups/`, any
  database or vault. The privacy gate in CI enforces part of this.

## Before you open a pull request

- [ ] `cd backend; python -m pytest -q -p no:cacheprovider` passes.
- [ ] `cd frontend; npm run build; cd ui-test; npm test` passes when the HUD changed.
- [ ] `cd backend; ruff check .` shows nothing new.
- [ ] New behaviour has tests: backend tests in `backend/tests/`, HUD tests in `frontend/ui-test/`.
- [ ] User-visible changes are listed under *Unreleased* in [CHANGELOG.md](CHANGELOG.md).
- [ ] If you touched safety code (`guard`, `policy`, `provenance`, approvals), say how you checked it.
