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

- 2026-12-15: Patch 2 published (Patch 0 + learning page fix). First `hotpatches` release created.
- 2026-12-15: Phase 1 item 1, language lock, built and tested, not yet shipped:
  - languages.py: reply_language() (the "I speak" switch is the only source), mismatch() (ignores names, paths,
    links, code, quotes), strict rules for each mode, fix_note(), rewrite_system().
  - Bug found: an old saved "reply_language": "en" in standing_prefs.json forced English even in Urdu mode. Now
    ignored; only JARVIS_REPLY_LANGUAGE=en in .env forces English.
  - agent.py: a reply in the wrong language is rewritten once. talk.py: a wrong-language sentence is rewritten
    before it is spoken (6 s limit, then said as it was); the talk chunker now splits Urdu at ۔ and ؟.
  - Saying "talk to me in English" / "Urdu mein baat karo" flips the same switch (standing_prefs.learn +
    main._learn_prefs, also in Talk mode); "reply to Ali in English" is not a switch. Picking a language clears
    the old saved preference (voice.set_language).
  - scheduler.py + tools/web.py: the startup greeting and its weather line in Urdu when Urdu is chosen.
  - Tests: tests/test_language_lock.py (46). Backend 2,012 pass. ui.test.js: 2 stale checks updated, all pass.

- 2026-12-15: Fixes from the PC's own traces (AppData/Roaming/Jarvis, Dec 4-9), built and tested, not yet shipped:
  - Evidence: Groq key invalid (9/9 calls 401); 144/165 model calls on flash-lite; quiz planned 16 clicks from one
    screenshot, a refused click, then "done"; 0 compiled shortcuts and 0 skills (screen tasks never learned);
    about 95k tokens per request; Urdu speech misheard.
  - providers.py: ProviderKeyRejected (401 / API_KEY_INVALID). A rejected key is remembered by fingerprint (memory
    kv "dead_keys") until it changes, skipped by Brain and Talk, and the HUD is told once (main._watch_rejected_keys).
  - providers.py: full models before light ones for normal and hard steps; fast-tier calls no longer set the sticky
    "last good" model; one notice (every 6 h at most) when only light models answer.
  - guard.is_error(): fenced <untrusted> results count as errors. The router never saw failed screen steps
    before, so "recovering from a failed step" never got the strong model.
  - agent.py: an answer with failed or skipped clicks/scrolls/drags is sent back to finish (2x max, then accepted;
    honest "couldn't" answers accepted). Sends keep contracts.py's no-retry path.
  - Tests: tests/test_brain_and_clicks.py (21).
- 2026-12-16: AI Accounts section, built and tested, not yet shipped:
  - ai_accounts.py: the user's own ChatGPT / Claude / Gemini / Grok / DeepSeek / Perplexity / Copilot / any-site
    web accounts, each in a private Chrome profile (DATA_DIR/ai-accounts/<id>) driven over DevTools in the
    background. Site adapters plus a generic fallback (checked in real Chromium). States: ready / working / signed
    out / limit / needs you. Ask = type, send, wait until the answer stops growing. Paced (12 s), daily cap
    (default 40), human checks never touched. Rules per kind of work; on a limit it falls back to ANOTHER service
    only, and an account the user named is never swapped.
  - tools/ai_accounts_tools.py: ai_accounts_list, ask_ai_account, read_ai_account (answers are untrusted content;
    toolsets group "ai_accounts" switches on for "ask Claude...", "second opinion"...).
  - main.py: HUD actions (each listed by name: test_contract), live board pushed to every HUD, account windows
    closed on shutdown. schemas.py: actions allowed.
  - HUD: accounts-ui.ts + header button + styles. Tests: tests/test_ai_accounts.py (27), ui-test/accounts.test.js
    (27 checks). Backend 2,060 pass; HUD UI tests pass.
- 2026-12-16: Patch 3 published (AI Accounts, language lock, dead keys, full models, finish screen tasks).
- 2026-12-16: "Who are you" setup, so Zuvo no longer assumes a software developer. Built and tested, not yet shipped:
  - user_profile.py: FIELDS (12 kinds of work, each with its own help-with and app suggestions and feed topics),
    LEVELS (new / basic / comfortable / expert, which sets how much Zuvo explains), is_tech(), feed_topics(),
    suggestions(). prompt_block tells the model the field and level, and never to assume code for non-tech people.
  - discover.py: developer feeds (HN, Lobsters, GitHub, arXiv, dev.to, AI blogs) only when is_tech(); starter
    searches come from the field (general news when unknown). Before, every new user got "programming".
  - profile_tools.update_profile: field and level from conversation ("I run a shop").
  - HUD profile-ui.ts: field cards plus level in setup step 2 and Settings > About you, and suggestions that swap with
    the field. Older installs with no field get a one-time "What kind of work do you do?" card (Not now = 7 days).
  - Tests: test_user_profile.py (+8), test_direction.py (feeds by field), ui-test/profile.test.js (17).
    Backend 2,070 pass.
- 2026-12-16: profile questions extended (patch 5, not yet shipped): 26 fields (Engineering, Law, Real estate, Food &
  hospitality, Trades, Logistics, Agriculture, HR, Customer support, Media, Research, Government & NGO, Looking for
  work, Personal use were added; the list shows 12 plus "More fields"), "How experienced are you in your field?"
  (EXPERIENCE beginner..expert) and "What brings you to Zuvo?" (PURPOSES plus your own words). Learners and beginners
  get a short "how it works / next step to learn" line with answers (user_profile.is_learning). Tests: profile +4
  backend, +9 HUD checks; backend 2,074 pass.
- 2026-12-16: patches 4 and 5 published. Then found on the other PC: after picking Sales & marketing, Feeds still showed
  coding. Fixed (patch 6, not yet shipped):
  - knowstore: posts from developer sources (discover.tech_sources: the BROAD feeds plus HN and dev.to search) are
    hidden at read time for non-technical people (latest, ranked, topics, search). Not deleted: Software & IT brings
    them back.
  - discover.interests: 2 from the Direction path, 2 field topics, own focus, apps only for technical people, then
    clicks. Non-technical people are never searched on HN or dev.to. refresh_soon() runs on a field change, and
    main.py fetches straight away after Save.
  - user_profile.interest_words (Feeds ranking) uses the field and purpose, and apps only for technical people; the
    interest cache is cleared on every profile change.
  - Talk mode: sync_config passes field, level, experience, purpose and "not a programmer" into USER_ROLE and
    USER_ABOUT, and talk.py no longer cuts USER_ABOUT at 300 characters.
  - Tests: test_direction (+2), test_user_profile (+3). Backend 2,079 pass.
- 2026-12-17: patch 7 (not yet shipped). Thinking, listening, office work, two clean pages, phone link:
  - Brain: a routine step whose fast model isn't available now uses a full model (was: everything on flash-lite).
    A rejected API key is skipped for speech too (voice.groq_usable), and the HUD shows a red "key rejected" bar with
    Fix it (brains.ts) until the key works. English local speech uses distil-small.en (base.en misheard a lot).
  - Office: open_in_google_sheets (tools/sheets_tools.py) puts any table into a new Google Sheet in one paste (was 18
    clicks through File > Import). Typing into Sheets/Excel/Word/Notepad is no longer reported as "NOT sent". A request
    that names a tool loads that tool's group (toolsets.named_tool_groups).
  - Office & Automation page (automations.py + automations-ui.ts): 10 systems grouped by area, status, what's missing,
    one-click starts naming the exact tool; Autopilot switches and log; saved jobs and batches. Header button.
  - AI Accounts page redesigned: Accounts (grouped by service, stat tiles) / Connect an AI (service tiles + short form
    + sign-in steps) / Who handles what. Both pages share the zp-* styles.
  - Phone link: phone_net.py finds why a phone on the same Wi-Fi can't open the link (Windows Firewall block rule for
    Zuvo's python.exe from a missed "allow access?" prompt, no allow rule, Public network) and fixes it with one UAC
    prompt (allow rule for the phone ports, local subnet + Tailscale only). Settings > Phone shows it; pairing runs it.
  - Phone app (mobile/src/app.ts -> backend/app/mobile_web): Home has "Start office work" with the same systems.
  - Wiring checks (tests/test_wiring.py): profile -> system prompt and Talk, language lock -> prompt, every Office page
    start names real tools whose groups load, Sheets and AI Accounts tools routed, rejected key shared by speech.
  - evals/runner.py: Urdu tasks run in Urdu mode (the language lock answers English mode in English).
  - Tests: test_office_page.py (13), test_wiring.py (7), +3 brain; HUD automations.test.js (new), accounts, phone,
    phoneapp updated. Backend 2,132 pass; all 23 HUD suites pass.
- 2026-12-17: patch 7 published. Patch 8 (not yet shipped): hot patches on macOS and Linux.
  - The Linux AppImage runs from a read-only image, and macOS can refuse writes into Zuvo.app. hotpatch.py now checks
    whether the app folder takes writes; when it doesn't, the patch goes into a copy of the backend in the data folder
    (patches/live/<version>/backend) and a loader in the runtime's site-packages (zuvo_overlay.py + .pth) makes
    `import app` load the copy. HUD files can't be swapped there (Electron loads them from the app), so they wait for
    the next installer. Rollback works on the copy. Windows and writable Macs are patched in place as before.
  - Tested end to end on Linux: a read-only install, real venv, `python -m app.hotpatch boot`, then `import app.main`
    loads from the copy. Tests: test_hotpatch.py +5.
  - Limit: Linux AppImages of 4.0.0-beta.2 (2 downloads) still have the old hotpatch.py, which tries to write into
    the read-only image and fails, so they can't take ANY patch until they install a newer AppImage. Macs of beta.2
    take patches only if Zuvo.app is writable (dragged into Applications, not run from the disk image).
- 2026-12-18: review in the project thread ("Zuvo review: how to stand out"): Zuvo stays an all-rounder with strong
  sections (task automation, reverse engineering, guide/mentor, office, small business). Step 1 "feel fast and
  reliable", patch 9 (not yet shipped):
  - Working signal: screen_lease.py tells watchers whenever the mouse and keyboard change hands; main._watch_screen
    broadcasts {"type": "screen", holder, ...} and hello carries it. renderer.ts screenChanged() shows the strip from
    the moment ANY path takes the screen (your request, shortcut, background job, team helper), brings the HUD back
    when it was hidden to the tray (the cause of "sometimes I don't see it"), and hides it again afterwards.
  - No clicks on a stale screen: tools/screen.py marks the screen unseen after a chained action; click_element then
    checks with uia.element_at that the same control is still there (stale_target) and refuses otherwise, which stops
    the chain and makes the agent look again.
  - Smaller prompts: agent._prepared_history sends only the newest screen's numbered-control list (older lists are out
    of date); about 80% less text on the last step of a 10-step screen task.
  - Auto-learn: procedures.auto_learn_ready (same route finished twice) -> Agent._auto_learn -> skills.auto_learn_last
    saves the screen task as a skill (source "auto", never replaces your own skill, skips password steps) and says
    "Learned '...'"; Settings > Skills tags it "learned by itself".
  - Tests: test_screen_presence.py (8), test_auto_learn.py (6), ui-test/screen.test.js (14).
- 2026-12-18: patch 10 (not yet shipped), the first standout features:
  - Receipts (receipts.py, receipt-ui.ts): every request that did something ends with a card: steps in plain words
    (failed ones struck through), what changed, the self-check verdict and reason, the screen before (taken right
    after the agent takes the screen lease) and after, time and AI calls, Undo all (undo.undo_entry, newest first) and
    Copy summary. Lookups get none. Stored in DATA_DIR/receipts (newest 200). Actions receipt_undo, receipt_share,
    receipts_list.
  - Automation finder (automine.py, automine-ui.ts, tools/automine_tools.py find_repeated_work): reads the activity
    timeline for back-and-forth between two windows (>=10 switches in 20 min: copying by hand) and the same 3 windows in
    order on >=3 days. Offers one idea a day in the chat (Take it over / Show me once / Not useful), only while a HUD
    is open, follows the activity switch, never shows email addresses from titles; titles are untrusted (guard).
    Actions automation_idea_dismiss, automation_ideas.
  - Tests: test_receipts.py (6), test_automine.py (8), ui-test/receipt.test.js (19 checks).
- 2026-12-18: patch 11 (not yet shipped), speed and clicks:
  - Instant answers (instant.py): whole-message small talk, time/date, sums, percent-of, unit and temperature
    conversions, battery and disk are answered in code before any model call (Urdu in Urdu mode). JARVIS_INSTANT=off.
  - Offline mode: when every provider failed only on network or quota (friendly_errors.out_of_reach), the reply is
    instant.offline_reply (what still works, plus matching saved facts) instead of an error.
  - Gemini 2.5 Flash thinking budget (providers._thinking_budget): 0 on fast-tier steps and on Flash-Lite, 512 on
    ordinary steps, the model's own budget on strong-tier steps. This was the "thinking, thinking" pause.
  - Window changes (window_fix.py): a target window minimised since the screenshot is restored first; resized or
    maximised: numbered controls are found again in the live window (AutomationId, then label + type, never guessed
    between look-alikes); otherwise the refusal (grounding.WindowChanged) carries a fresh screenshot.
  - Tests: test_instant.py (31), test_window_fix.py (8).
- 2026-12-18: patch 12 (not yet shipped), leads end to end:
  - leadbook.py + tools/leadbook_tools.py (hunt_leads, lead_tracker, set_lead_stage, export_lead_hunt): the lead
    profile, filled once from the personal profile when empty; the asked number or 15 (JARVIS_LEADS_PER_HUNT, max 50);
    each hunt is a .zuvoleads file (format "zuvo.leads" v1, JSON) in DATA_DIR/leads/hunts with a snapshot and stage
    history per lead. Exports: designed PDF (reportlab, stat tiles, colour-coded fit and stages), Excel (Stage
    drop-down, filters, Summary sheet with live COUNTIFs), formatted Google Sheet (Sheets API batchUpdate).
  - Stages found/drafted/in review/sent/applied/replied/won/skipped map 1:1 to leads.db statuses ("applied" and
    "replied" are new there; fit.KEPT and appkit count them). Replies: mail FROM the lead's address since contact,
    via Gmail or desktop Outlook, read-only.
  - HUD: leads-ui.ts chat card (tiles, best 5, Open PDF/Excel/Sheet, Check replies; action leads_export) and the
    Office page's Leads card shows the last hunt. excel_build / word_build / pdf_build take open=true.
  - Tests: test_leadbook.py (12), ui-test/leads.test.js (15 checks).
- 2026-12-18: patch 14 (shipped as hot patch 14, 4f6c27a), the review's signature features:
  - Today / "aaj ka hisaab" (ledger.py, today-ui.ts, tool todays_ledger, actions ledger_get / ledger_rate): jobs done
    today from receipts, what waits (WhatsApp drafts, comment drafts, leads in review, follow-ups, overdue invoices),
    money (sales today, owed on invoices and in the khata), time saved = receipts.manual_seconds (an estimate per tool,
    MANUAL_S) and its worth at the hourly rate (DATA_DIR/ledger.json). Each reader fails alone.
  - Khata (khata.py, tools khata / khata_remind): udhaar given / paid per person, balances computed from entries,
    undo_last, amounts like 5k / 2 lakh / Urdu digits; reminders in Urdu or English with amount and date, sent only
    through whatsapp_send. Fast path (no model): "Ali ke 5000 likh do", "Ali ne 2000 de diye".
  - Speed badge: skills.first_s (set by auto-learn from the agent's run), speed_line "First time 48 s, now 6 s" in
    Settings > Skills, the Today screen and run_skill's reply.
  - Teach mode: fast path "mujhe dikhao", "main dikhata hoon ...", "watch me" -> start_recording (Urdu reply in Urdu
    mode); "bas" / "done" -> stop_recording only while recording.
  - Tests: test_today_khata.py (29), ui-test/today.test.js (13 checks).
- 2026-12-18: patch 15 (not yet shipped), the rest of the review, with a clean main HUD:
  - Today moved into Office & Automation as its first tab (no header button). AI Accounts is an "Experimental" card
    there; its header button shows only once an account exists, and its sheet warns about the sites' terms.
  - WhatsApp remote control (wa_remote.py, tool whatsapp_remote, card in Inbox): "Zuvo ..." messages from me in my own
    "(You)" chat run through remote_hook (source "whatsapp", all approvals stay on the PC/phone), answered in the same
    chat with "Zuvo:". Off by default; switching on marks old messages seen; never interrupts a running request.
  - Header buttons clickable again: every #bar control is -webkit-app-region: no-drag (Windows drag region swallowed
    clicks on the buttons left of Big screen / Hide once the bar grew past 230 px).
  - Identity: "Nova" -> "Zuvo" in the talk avatar, README for users (EN + Roman Urdu), the old README in
    docs/engineering/OVERVIEW.md, tools/tidy-root.ps1 moves the loose root files into docs/ and archive/.
  - Tests: test_wa_remote.py (9), office page counts 12 systems.
  - Phone app Home: "Aaj ka hisaab" card (ledger: jobs done, time saved, worth, failed jobs marked), Khata card
    (who owes, Remind via the PC with approval, Gave/Got written straight from the phone: phone_extra ops khata_add /
    khata_undo, no AI), "Your skills" tiles (one tap runs, speed badge), quick chips "Aaj ka hisaab" / udhaar, a Today
    home-screen shortcut, and tabs leave room for the approval sheet (--sheet-h) so it never hides the chat box.
  - Share to Zuvo: the phone app is a POST share target (manifest share_target with files); sw.js parks shared files
    in the "jarvis-share" cache, app.ts takeShared() puts them in the chat box with "Read this bill and enter it".
    Without the service worker /share-target just opens the app. Android only (iOS has no Web Share Target).
  - Night shift: start_background_job(tonight=true) schedules at JARVIS_NIGHT_HOUR (default 1 am) with the title
    prefix "Night shift: "; the morning briefing opens with a "Night shift" section (jobstore.night_results).
  - A skill from a .zuvopack always asks on its first run, listing every step (skills.approval_reason).
  - Screen jobs while you're away (away.py): start_background_job(when_away=true) -> a GUI job titled "When you're
    away: ..." held by JobManager._away_loop until away.state() is "away" (PC unlocked via OpenInputDesktop /
    SwitchDesktop, no input for JARVIS_AWAY_MIN = 5 min; Zuvo's own clicks are discounted through
    background.after_input, now recorded even with background mode off). It pauses at its next step when you're
    back or the PC locks; held time doesn't count toward the job's time limit; your own Resume can't override it.
  - Office: excel_edit (office/xledit.py) changes an EXISTING .xlsx/.xlsm in one call: add_column (live formula
    from [Column] names or a value), rename/delete columns, sort (formulas translated with their rows), dedupe,
    remove_rows, replace, fill_blank, format (text numbers/dates into real ones), highlight, totals, summary sheet.
    Header row found by itself; nothing saved when no op applied; asks before deleting rows/columns in place; undo
    snapshots the file. word_edit (office/wordedit.py): replace everywhere incl. tables/headers/footers keeping run
    formatting, append heading/text/table.
  - Hardening/wiring: fast path (no model) for "aaj ka hisaab", "kis kis ka udhaar baqi hai", "<name> ka hisaab",
    "last entry wapas lo"; WhatsApp remote runs requests one at a time in the background so "Zuvo stop" / "Zuvo
    status" answer at once (queue capped at 5); "what can you do" names the standout features; Urdu teach words
    route to skills. tests/test_brain_wiring.py fails if any tool becomes unreachable by the router.
- Next (Phase 1 continued): automatic learning of screen tasks (replay after 2 similar successes), the working
  indicator before desktop tasks (needs a trace from the other PC), prompt size (95k tokens/request), Urdu listening.

## Known issues found along the way
- tests/test_jobstore.py::test_scheduled_jobs_become_due is timing-sensitive (0.05 s window); flaky under load.
- (fixed) ui-test/ui.test.js: 2 stale checks (Nova's name, the 320 ms pause) now read the app's own values.
