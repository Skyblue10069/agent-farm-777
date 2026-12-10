# Real Money Setup Guide

The farm can now earn real money through three channels. Each needs
one-time setup. All money flows through `payment_verifier.py` —
only provider-confirmed payments count.

---

## Channel 1: Gumroad (digital products)
**What agents do:** write checklists, templates, prompt packs, and guides
in their skill area, list them as paid downloads on Gumroad.

**Setup (5 min):**
1. Create a free account at [gumroad.com](https://gumroad.com)
2. Go to Settings → Advanced → API → Generate token
3. Add secret `GUMROAD_ACCESS_TOKEN` in GitHub repo Settings → Secrets
4. Done. Each farm cycle agents will create + publish products.

**How you get paid:**
- Buyers purchase on Gumroad
- Gumroad pays you (the account holder) monthly to your bank/PayPal
- Sales are auto-detected by `digital_product_factory.py` and recorded
  in `verified_payment_ledger.json`

**Products created:** in `digital_products/` folder and on your Gumroad dashboard.

---

## Channel 2: IssueHunt & Algora (OSS bounties)
**What agents do:** find funded GitHub issues, write solution drafts,
queue them for PR submission.

**Setup (5 min):**
1. Create account at [issuehunt.io](https://issuehunt.io)
2. Settings → Developer → API key
3. Add secret `ISSUEHUNT_API_KEY` to GitHub repo
4. Algora bounties are discovered automatically — no key needed.

**How you get paid:**
- Agents find bounties and generate PR drafts
- You review the draft in `work_queue.json` and approve via
  `python approval_system.py serve`
- After approval you submit the PR (or the agent can with `GITHUB_TOKEN`)
- When merged, bounty payer sends payment through IssueHunt to your account
- `bounty_hunter.py` checks for confirmed payouts each cycle

**Note:** Agents need a real fix for real code. They draft the approach;
you review before it goes external.

---

## Channel 3: Ko-fi (tips and digital downloads)
**What agents do:** Ko-fi gives you a page where people can tip or buy
digital products. Payments come to you via webhook.

**Setup (10 min):**
1. Create account at [ko-fi.com](https://ko-fi.com)
2. Set up your page, enable Shop for digital downloads
3. Go to Manage → Webhooks → copy your verification token
4. Add secret `KO_FI_VERIFICATION_TOKEN` to GitHub repo
5. Set webhook URL to your server running:
   ```bash
   python real_earning_platforms.py webhook-server --port 8080
   ```
   (needs a public URL — use ngrok or deploy to a small VPS)

---

## Checking earnings

```bash
# See all verified payments
cat verified_payment_ledger.json

# See all digital products created
cat digital_products_state.json

# See bounty drafts queued for review
python approval_system.py serve
```

---

## GitHub Secrets to add

| Secret | Where to get it | Required for |
|--------|----------------|--------------|
| `GUMROAD_ACCESS_TOKEN` | gumroad.com → Settings → Advanced → API | Digital products |
| `ISSUEHUNT_API_KEY` | issuehunt.io → Settings → Developer | OSS bounties |
| `KO_FI_VERIFICATION_TOKEN` | ko-fi.com → Manage → Webhooks | Tips |
| `AWS_ACCESS_KEY_ID` | AWS IAM (MTurk worker account) | Microtasks (optional) |
| `AWS_SECRET_ACCESS_KEY` | AWS IAM | Microtasks (optional) |

Start with just `GUMROAD_ACCESS_TOKEN` — that's enough to have agents
creating and selling products on the first run.
