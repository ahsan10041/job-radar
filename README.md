# Job Radar

A daily email with new job postings that actually fit your profile, pulled from LinkedIn, Indeed and Mustakbil, filtered by rules and ranked by an AI model against your CV.

Every morning GitHub Actions runs the pipeline:

1. **Collect** new postings from the last day for Italy (LinkedIn, Indeed), EU-remote roles (LinkedIn) and Pakistan (LinkedIn, Indeed, Mustakbil).
2. **De-duplicate** the same opening found on several boards, and skip anything already sent on a previous day.
3. **Filter by rules**: irrelevant or senior titles, postings older than a few days, roles asking for more than 3 years of experience, and roles that require fluent Italian.
4. **Score with Gemini** (free tier): each remaining posting gets a 0 to 100 fit score, the CV to send (AI/ML or Software, English, Italian or Pakistan version) and a one-line reason.
5. **Email** a ranked, numbered digest. Every job shows its full link (and the company's apply link when there is one) as text, so the links survive when the email is printed or saved as PDF. A sources table at the bottom shows any board that failed that day.

## Setup (about 10 minutes)

### 1. Create the repository

Create a **private** GitHub repository and push this project to it. Private repos get 2,000 free Actions minutes a month, and a daily run takes roughly 10 to 15 minutes.

### 2. Get a Gemini API key

1. Open https://aistudio.google.com/apikey and sign in with your Google account.
2. Click **Create API key** and copy it.

The free tier is enough for this volume. Without a key the digest still works, but ranks by keywords only.

### 3. Create a Gmail app password

Gmail needs an app password for scripts. It requires 2-Step Verification on the account.

1. Open https://myaccount.google.com/apppasswords
2. Create one named `Job Radar` and copy the 16-character password.

### 4. Add the secrets to GitHub

In the repository: **Settings > Secrets and variables > Actions > New repository secret**. Add:

| Secret | Value |
|---|---|
| `GEMINI_API_KEY` | the key from step 2 |
| `GMAIL_ADDRESS` | the Gmail address that sends the digest |
| `GMAIL_APP_PASSWORD` | the app password from step 3 |
| `DIGEST_TO` | optional, the address that receives it (defaults to `GMAIL_ADDRESS`) |

### 5. Run it once by hand

**Actions > Daily job digest > Run workflow**. Tick *dry run* for a first test: the digest is built and attached to the run as an artifact (`digest-<id>`, open `digest.html`), but nothing is emailed and no state is saved. Run it again without *dry run* to get the real email.

After that it runs every day at about 06:20 Rome time (07:20 in summer).

## Configuration

Everything lives in `config/settings.yaml`:

- `profile`: the candidate summary the AI scores against. Update it when your CV changes.
- `searches`: which boards, locations and search terms to use for each region.
- `scraping`: results per search, how far back to look, the pause between searches and the wait before retrying a rate-limited LinkedIn search.
- `mustakbil`: the Mustakbil RSS feed and the categories to keep.
- `filters`: title include and exclude patterns, maximum years of experience, Italian-requirement patterns.
- `scoring`: Gemini models (tried in order), batch size and the minimum score shown in the email.
- `digest`: how many matches per region, the email subject prefix and which CV label maps to which track.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
GEMINI_API_KEY=... python -m jobradar run --dry-run
```

The dry run writes `out/digest.html`, `out/digest.txt` and `out/jobs.json` (every scored posting, including those below the threshold) without sending anything.

Options: `--dry-run` (no email, no state change), `--no-email` (save state without emailing), `--config PATH`, `--out DIR`, `-v`.

## Good to know

- **LinkedIn has no public job API.** The scraper uses its public, logged-out search pages, so your account is never involved. LinkedIn limits how fast these pages can be read; when it says "too many requests" the radar waits 90 seconds and retries that search once. If it still fails, the sources table says so and the rest of the digest still arrives.
- **Boards that are not included.** Glassdoor, Bayt and Rozee.pk block automated access from GitHub's servers, and Google Jobs returns no results to scripts, so they are left out. For Rozee.pk, use its own job alerts (the *Create Alert* button on a search page), which email you directly.
- **Seen jobs** are stored in `state/seen.json`, committed back by the workflow after each run, so a posting is only ever sent once. Entries expire after 60 days.
- **Gemini quotas**: if the free quota runs out, the affected postings fall back to keyword ranking and the digest says so.

## Project layout

```
config/settings.yaml           search terms, filters, scoring and digest settings
jobradar/sources/              LinkedIn and Indeed (JobSpy), Mustakbil RSS
jobradar/filters.py            title, age, experience and Italian-requirement rules
jobradar/scoring.py            Gemini scoring with keyword fallback
jobradar/digest.py             HTML and plain-text email
jobradar/pipeline.py           orchestration
.github/workflows/daily.yml    daily schedule
tests/                         unit and end-to-end tests with offline fixtures
```
