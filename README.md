<div align="center">

<img src="docs/media/hero.svg" alt="Zuvo: runs your Windows PC for you. You talk, it does the work." width="100%">

**Zuvo runs your PC for you. You say it in English, Urdu or both, and it does the work, then shows you the proof.**

**Zuvo aap ka PC chalata hai. Aap bolein, kaam ho jata hai, aur saboot bhi milta hai.**

**[Download for Windows](https://github.com/muneeb12011/zuvo/releases/latest)** ·
**[What it does](#what-zuvo-does-for-you)** ·
**[Install](#install)** ·
**[Guide](GUIDE.md)** ·
**[Privacy](PRIVACY.md)**

</div>

---

> **Public beta (4.0).** Windows 10 and 11. It updates itself with small signed patches, usually the same day a fix is
> made. Something wrong? [Tell us](https://github.com/muneeb12011/zuvo/issues).

## What Zuvo does for you

**Office work, start to finish**
- "Make an invoice for Ali Traders: 10 boxes at 450." Word and PDF on your letterhead, exact totals and tax.
- "Put these orders into SalesPro." It learns your company's program once, then types every record and reads it back.
- "Find 15 leads for my React work and put them in a sheet." A designed PDF, Excel or Google Sheet, and it tracks who you
  sent to, applied to, and who replied.
- Payroll from the attendance machine, bank statements matched to invoices, reports with charts.

**Your shop's khata, by voice**
- "Ali ke 5000 likh do." "Ali ne 2000 de diye." "Kis kis ka udhaar baqi hai?"
- "Sab ko yaad dila do": a polite reminder for each person on WhatsApp, sent only after you say yes.

**It shows its work**
- Every job ends with a **receipt**: what it did, the screen before and after, whether it was checked, and **Undo all**.
- **Today** (Office & Automation, first tab): what Zuvo did today, what's waiting for you, money owed, and the time it
  saved you, in minutes and in rupees.

**It gets faster on its own**
- Do something twice and Zuvo learns it: "First time 48 s, now 6 s."
- Or teach it like a new employee: say **"mujhe dikhao"**, do the task once, then say **"bas"**.
- It notices work you repeat by hand (copying between two windows, the same three apps every morning) and offers to
  take it over.

**Simple questions are instant**
- The time, sums, conversions, battery: answered at once, even with no internet and no AI.

## You stay in control

- Nothing is sent to a person (email, WhatsApp, comments) without your OK.
- It won't click a screen that changed since it last looked, and it restores a minimised window before it acts.
- Your files, memories and keys stay on your PC. See [PRIVACY.md](PRIVACY.md).
- Press **Ctrl+Alt+X** (or the Stop button) at any time to stop it.

## Install

1. Download `Zuvo-Setup-<version>.exe` from the [latest release](https://github.com/muneeb12011/zuvo/releases/latest)
   and run it. If Windows says **"Windows protected your PC"**, click **More info**, then **Run anyway** (the beta isn't
   code-signed yet).
2. Accept the license and privacy page. The first start sets up everything it needs (a few minutes, once).
3. Pick a brain: a free Gemini key works, or Claude, OpenAI, Groq, or Ollama on your own PC.
4. Say **"Hey Zuvo"**.

It needs about 3 GB of disk space and internet the first time. The [user guide](GUIDE.md) covers the first ten minutes.
macOS and Linux builds exist but are experimental.

## For developers

How Zuvo is built (the policy engine, proof checker, injection defence, undo journal, grounding and the rest) is in
[docs/engineering/OVERVIEW.md](docs/engineering/OVERVIEW.md), with one document per system in
[docs/engineering/](docs/engineering/). The current plan and what shipped when is in
[ZUVO-WORKPLAN.md](ZUVO-WORKPLAN.md).

[License](LICENSE)
