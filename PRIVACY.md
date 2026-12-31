# Zuvo privacy policy

_Last updated: 31 December 2026_

Zuvo is a desktop app that runs on your Windows PC. You don't need an account. The services Zuvo's makers run are optional and described below: the free brain, the skill library and the Zuvo account. This page says
plainly what stays on your PC, what leaves it, and where it goes.

## What stays on your PC

Everything Zuvo stores is kept in its data folder, and only there unless you turn on saving to a Zuvo account (`%APPDATA%\Zuvo` for installed copies, `%APPDATA%\Jarvis` if you installed it before the rename):

- your settings, profile, long-term memories, saved skills and routines
- your chats with Zuvo, typed and spoken, with the pictures you sent. They stay until you delete them. Deleting a chat (Chats > Delete) also removes it from search, the request logs
  and Zuvo's own backups (which don't hold the pictures). Memories, skills, diary and files made from it stay, and so does the signed security log of
  actions taken
- the action log, undo history, request traces and crash reports
- copies of documents an app had open before Zuvo typed or clicked in it (so "undo" can put them back), kept
  for a week and dropped at once when the document did not change
- the live coach (off by default) keeps only counts: tips shown and shortcuts learned. What you type is looked at in
  memory for at most an hour, never stored, and never at all in password boxes or password managers
- what your voice sounds like, as a set of numbers. Zuvo works this out while you use him, over 2 to 3 days, so he can
  ignore other people talking in the room. No sound is kept for it. The numbers are encrypted with Windows, never leave
  your PC and are never in a backup. While he is learning, he also keeps such numbers for other voices that speak to
  him, so a second regular user can be learned too; those are deleted when they stop coming back (after 10 days, or 4
  days once he knows your voice). Turn it off in Settings > Listening ("Only listen to
  me"), which deletes them
- leads, saved CVs and portfolio links, the knowledge store and feeds
- the list of people you've messaged or emailed (so nobody gets the same message twice)
- API keys and connection sign-ins, encrypted with Windows (DPAPI) so they only open for your Windows user

Zuvo doesn't collect analytics, usage statistics or telemetry, and it doesn't send any of this to its makers unless you turn on saving to a Zuvo account (below).

## What leaves your PC, and only when you use it

| When you... | What is sent | Sent to |
|---|---|---|
| ask Zuvo anything | your request, recent conversation, and screenshots or screen text it needs for the task | the AI provider **you chose** in Settings (for example Google Gemini, Anthropic Claude, OpenAI, Groq, Mistral, OpenRouter, Together). With Ollama, nothing leaves your PC. |
| ask Zuvo anything, when none of your own AI keys work | the same request, conversation and screenshots, plus a random install id (no name, no account) | **Zuvo's free brain**: a relay on Cloudflare that passes the request to a free AI tier (Google Gemini, Groq, Cerebras, OpenRouter or Cloudflare Workers AI) and keeps nothing. Free tiers may use requests to improve their models. Your own key is always used first; switch "Zuvo free brain" off in Settings > Brain to never use it. |
| have a picture drawn, or changed by the AI | your description, a random install id, and for a change a small copy of that picture (inside 512x512) | **Zuvo's free pictures**: the same Cloudflare relay, drawn by Cloudflare Workers AI. The relay counts how many you made that day and stores no descriptions or pictures. If you chose your own OpenAI or Gemini key on the Pictures page, it goes to them instead (inside 1536x1536). Words, size, crop, light and the other touch-ups never leave your PC. |
| talk to Zuvo | your voice recording, for speech-to-text | the speech provider you chose (or on-device Whisper, where nothing leaves) |
| use Zuvo's listening for the first time | nothing about you: one 28 MB voice model file is downloaded | GitHub |
| hear Zuvo speak | the reply text | Microsoft Edge's online voices (edge-tts) |
| connect Gmail, Calendar, Slack, GitHub, Notion, Telegram, WhatsApp, HubSpot... | the calls needed for what you ask (read today's email, send an approved email) | that service, signed in with **your** account and your own app keys |
| post from the Social page | the post you approved, or its text in the address of the site's own post window | that site only |
| use Feeds, research or lessons | search words and page requests | public sites such as Hacker News, dev.to, arXiv, GitHub, Google News and the pages being read |
| use the phone app | your requests and replies | your own PC, over your Wi-Fi or your Tailscale network. Push alerts go through your phone browser's push service, encrypted end to end. |
| share a skill (off by default, asks each time) | the skill's screen steps (app, button names, keys) and its parameter names, shown to you first. No window titles, typed text, example values or anything that looks like an e-mail or phone number. | **Zuvo's skill library**, a Cloudflare Worker, with a random install id |
| use shared skills (off by default) | the app name and what you want done, plus whether an installed shared skill worked (once a day) | Zuvo's skill library, with a random install id |
| sign in to a Zuvo account (optional) | your email address, your name and your id there, as Google or GitHub gives them, and your PC's name | **Zuvo accounts**, a Cloudflare Worker and database run by Zuvo's makers |
| say yes to saving to your account (asked separately) | your chats, profile, memories, notes, khata, business details, Direction answers and voice choices, encrypted on your PC first. See "Your Zuvo account". | Zuvo accounts |
| turn on Sentry crash reports (off by default) | the error and the code location, with keys, message text and local variables removed | your own Sentry project |

Each provider handles that data under its own terms. Read the terms of the AI provider you pick, especially for
screenshots of private screens.

## Your Zuvo account

The account is optional. Signing in alone saves nothing: Zuvo shows what would be saved and asks first.

- **Never saved:** AI keys, passwords and other sign-ins, approval and safety settings, pictures, files, leads,
  screenshots, skills and routines.
- **How it is protected:** your data is encrypted on your PC before it is sent, and stored that way. Zuvo's makers run
  the service and hold its keys, so they could technically open it. Don't save anything there that nobody else may
  ever see.
- **How long:** until you delete it. A chat you delete on one PC is deleted from the account and your other PCs. "Delete
  saved data" and "Delete account" on the account page remove it at once; Cloudflare's own database backups can hold
  it for up to 30 more days.
- **Google and GitHub** only tell Zuvo who you are. Signing in this way gives Zuvo no access to your mail, files or code.

## What Zuvo will not do without asking

Sending messages or emails, posting, buying, deleting files and installing software always show an approval
card first, even in "work without asking" mode. Text that Zuvo reads from emails, web pages and chats is treated
as information and never as orders.

## Your control

- **See everything:** the Trace view and the action log show every step Zuvo took.
- **Delete everything:** quit Zuvo and delete the `Zuvo` (or older `Jarvis`) folder in both `%APPDATA%` and `%LOCALAPPDATA%`. Uninstalling keeps
  them unless you delete them.
- **Disconnect a service:** Settings > Connections > Disconnect. Zuvo also asks the service to cancel its sign-in.
- **Local only:** choose Ollama for the AI and on-device Whisper for speech, and nothing about your requests
  leaves the PC.

## Children

Zuvo isn't made for children under 13.

## Changes and contact

If this policy changes, the new version ships with the app and its date changes at the top of this page.
For questions, open an issue on the project's GitHub page.
