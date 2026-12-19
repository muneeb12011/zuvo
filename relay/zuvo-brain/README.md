# Zuvo free brain

An OpenAI-compatible relay that runs on Cloudflare's **free** Workers plan, so a new Zuvo install answers on day one
without anyone pasting a key. Zuvo uses it automatically after the user's own keys (`providers.ZuvoProvider`); a
user's own key is always tried first.

```
Zuvo (install id) ──► zuvo-brain Worker ──► Gemini free ─► Groq free ─► Cerebras free ─► OpenRouter :free ─► Workers AI
                      rate limits per PC and per IP          (each only if its key is set; Workers AI needs none)
```

- **Cost:** nothing. Workers free plan (100k requests/day), the rate-limit binding, and Workers AI's free daily
  allocation. Upstream keys are free-tier keys from your own accounts.
- **Stores nothing.** No database, no prompt logging. Auth is a random 32-hex install id per PC, used only for limits.
- **Limits:** 20 requests a minute per PC, 60 per IP. Free tiers have daily caps; when all are spent the relay returns
  503 and Zuvo says the brain is busy.

## Deploy (about 10 minutes)

1. Create a free account at <https://dash.cloudflare.com/sign-up>.
2. On your PC, in this folder:
   ```powershell
   npx wrangler login
   npx wrangler deploy
   ```
   It prints the address, like `https://zuvo-brain.<your-subdomain>.workers.dev`.
3. Add free upstream keys (each optional; more keys means more free capacity):
   ```powershell
   npx wrangler secret put GEMINI_KEY      # https://aistudio.google.com/apikey
   npx wrangler secret put GROQ_KEY        # https://console.groq.com/keys
   npx wrangler secret put CEREBRAS_KEY    # https://cloud.cerebras.ai
   npx wrangler secret put OPENROUTER_KEY  # https://openrouter.ai/keys
   ```
4. Check it: `curl https://zuvo-brain.<your-subdomain>.workers.dev/health` should print `{"ok":true}`.

## Turn it on in Zuvo

Set `ZUVO_BRAIN_DEFAULT` in `backend/app/config.py` to `https://zuvo-brain.<your-subdomain>.workers.dev/v1` and ship a
hot patch. Before that patch goes out, update PRIVACY.md (the relay sees requests and passes them to free tiers,
which may use them to improve their models) and the Settings > Brain list.
