# Zuvo work plan (started 2026-12-15)

Read this first in every new thread about Zuvo. It holds the rules and the current state.

## Rules
- **Ship by hot patch, never a new installer.** Every change goes out with `tools/make_patch.py`, is signed, uploaded
  to the `hotpatches` release, and reaches installed PCs by itself.
- What a patch **can** change: `backend/app/**`, `backend/evals/**` (py, json, txt, js, css, html, svg, png, md) and
  the HUD page files in `app/dist/` (renderer, styles, index.html).
- What a patch **cannot** change (needs an installer, so avoid it or plan around it):
  - Electron main-process files: main.js, preload.js, runtime.js, setup-page.js
  - requirements*.txt, so no new pip packages
  - native modules (.pyd/.dll), e.g. the Rust denoiser `jarvis_audio`
  - Files with other extensions (.onnx models etc.). Patch `hotpatch.py` itself first to allow them, or download
    them at first use with a pinned SHA-256.
- Big models (Whisper) are downloaded by the app at first use. They are not shipped in patches.
- Every patch: full test suite green, ruff clean, then `make_patch.py`. One patch per finished piece of work.

## Patch 0: "Updating Zuvo, one moment" screen (do first)
Today a staged patch applies silently at the next start (`runtime.ts` runs `python -m app.hotpatch boot`).
Plan, all patchable:
1. At startup the backend sees a staged patch and tells the HUD "updating".
2. The HUD shows a full-screen "Updating Zuvo, one moment..." overlay and remembers it in sessionStorage, so it
   survives the backend going offline.
3. The backend exits. The watchdog in runtime.ts restarts it in about 2 s, and that restart runs
   `hotpatch boot`, which swaps the files in.
4. The new backend comes up. The HUD sees the new patch number, shows "Updated: what's new" for a few seconds,
   then closes the overlay. If the patch fails, the existing rollback runs, and the overlay says it went back to
   the previous version.
5. Also: when a patch arrives while Zuvo is open, show "Update ready, apply now (about 30 s)" next to "later".
The first patch carrying this applies the old silent way. Every patch after it shows the screen.

## Phase 1: Language and voice
1. Language lock. English mode means English only (replies, recognition, voice), and Urdu mode means Urdu only.
   Fix `languages.rules()`: English mode currently tells the AI to answer in Urdu when the user speaks Urdu. Add a
   code check that redoes a reply in the wrong language once.
2. Clearer listening:
   - Offline Urdu model `small` -> `large-v3-turbo` (int8). This is a config change, downloaded at first use.
   - Silero VAD in place of the RMS loudness VAD (renderer.ts about lines 1038-1090). It needs onnxruntime: check
     the installed runtime has it (rapidocr_onnxruntime brings it on Python < 3.13), otherwise keep the RMS VAD.
   - The Rust denoiser is not in the installer. This can't ship by patch, so leave it for the next installer.
3. Clearer Urdu voice: a text normaliser before TTS (numbers, money and dates as Urdu words, no markdown or
   emoji), pauses at ۔, one voice per reply. Open question: allow a paid TTS engine when a key is set?

## Phase 2: Screen control (GUI)
4. Act through UI Automation patterns (Invoke, Value, Toggle, SelectionItem, ExpandCollapse) before the mouse.
5. Fast tree reads with UIAutomationCore and a CacheRequest (comtypes is already a dependency), for any window.
6. Background screen work on other windows through the patterns. Real input waits until the user is idle.
7. Read back after every action before the next step.

## Phase 3: Small-business autopilot
8. Stock: quantities from sales and purchases, low-stock alerts, a supplier reorder drafted on WhatsApp.
9. Udhaar collection: weekly reminders in Urdu or English, one approval, marked paid on a bank match.
10. Daily close: one phone notification with sales, money in, dues and low stock.

## Phase 4: Hardening
11. Run the GitHub CI for the first time and fix it. asar on at the next installer.
12. Benchmarks before and after each phase (bench/latency tools).

## Threads
One thread per item: "Zuvo: Patch 0 update screen", "Zuvo: Phase 1 language lock", "Zuvo: Phase 1 listening", ...
Start each one with: "Read ZUVO-WORKPLAN.md in screen-agent, then do <item>."

## Done
- 2026-12-15: fixed `/api/learning` crash (compiler not imported, main.py); fixed outreach test failing across
  midnight (test_outreach.py).
- 2026-12-15: Patch 0 built and tested, not yet shipped. Files: backend/app/hotpatch.py (update_view,
  can_apply_now, restart_backend; loop sends update events), backend/app/main.py (update state on connect, action
  hotpatch_apply_now), backend/app/schemas.py (action allowed), frontend/src/update-ui.ts (new), renderer.ts (2
  hooks), index.html (script tag), style.css (screen styles), tests/test_hotpatch.py (+8),
  ui-test/update.test.js (30 checks). Backend 1,966 pass; HUD UI tests pass.
  Ship: commit (update-ui.ts is new, so make_patch's git diff only sees it once committed), then
  `cd frontend && npm run build`, `python tools\make_patch.py --notes "..."`, upload the 3 files.

## Known issues found along the way
- ui-test/ui.test.js: 2 checks fail on the original code too ("the one-on-one character has a name",
  "a short pause is enough when the sentence sounds finished"). Talk mode, so look at them in Phase 1.
