# Security policy

Zuvo operates a user's desktop, so security reports get priority over feature work.

## Reporting a vulnerability

Please **don't open a public issue**. Report privately through
[GitHub Security Advisories](https://github.com/muneeb12011/zuvo/security/advisories/new) and include:

- the affected version (Settings → About, or the hot patch number),
- steps to reproduce, or a proof of concept,
- the impact you expect (for example "a web page can make Zuvo send an email without approval").

You'll get an acknowledgement within 72 hours. Fixes normally ship as a signed hot patch, which reaches installed
clients the same day.

## Scope

In scope:

- **Bypassing approval or scope:** any way for content Zuvo reads (web pages, email, documents, another AI's answer)
  to trigger an action the user didn't ask for, or to widen a capability grant.
- **The update channel:** hot patch or re-lab package verification (Ed25519 signature, per-file SHA-256, path
  allowlist).
- **The local API:** the WebSocket and HTTP backend on 127.0.0.1, including token handling and phone pairing.
- **Secret handling:** keys leaking into logs, tool results, traces or crash reports.
- **The HUD renderer:** CSP, IPC allowlist and navigation guards.

Out of scope: issues that need an attacker who already controls the user's Windows account, and terms-of-service
limits on third-party sites used through AI Accounts.

## Design references

[Injection defense](docs/engineering/INJECTION-DEFENSE.md) · [Scope lock](docs/engineering/SCOPE-LOCK.md) ·
[Screen safety](docs/engineering/SCREEN-SAFETY.md) · [Privacy audit](docs/engineering/PRIVACY-AUDIT.md)
