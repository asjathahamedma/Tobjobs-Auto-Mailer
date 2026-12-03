# ApplyPilot

ApplyPilot is a monorepo for discovering jobs, tailoring resumes, tracking applications, and an optional human-approval Chrome workflow.

> Automation of LinkedIn, Indeed, and similar sites may violate their terms and expose accounts to restrictions. ApplyPilot defaults to approve-before-submit. It will stop on CAPTCHA, login, unexpected pages, and unresolved required fields.

## Repository

- `web/`: Next.js 14 App Router dashboard
- `api/`: FastAPI + APScheduler
- `extension/`: Chrome Manifest V3 TypeScript/Vite extension
- `supabase/`: versioned SQL migrations and seed data

## Architecture

```mermaid
flowchart LR
  EXT[Chrome Extension] -->|JWT + REST| API[FastAPI]
  WEB[Next.js Dashboard] -->|Supabase Auth / Realtime| DB[(Supabase Postgres)]
  WEB -->|optional REST| API
  API -->|RLS-aware service role| DB
  API -->|Groq / Gemini| AI[AI providers]
  API -->|job APIs / feeds| JOBS[Job sources]
```

## Database model

```mermaid
erDiagram
  profiles ||--o{ resumes : owns
  profiles ||--o{ jobs : owns
  job_sources ||--o{ jobs : discovers
  companies ||--o{ jobs : hires
  jobs ||--o{ applications : produces
  applications ||--o{ application_events : timelines
  applications ||--o{ screening_answers : answers
  applications ||--o{ interviews : schedules
  resumes ||--o{ tailored_resumes : tailors
```

## Environment

Use the names in `/api/.env.example`, `/web/.env.example`, and `/extension/.env.example`. Never commit `.env` files. The Supabase project ref is `moholagprsmcxctnedlu`; URL: `https://moholagprsmcxctnedlu.supabase.co`. If the direct DB host cannot be reached by Render, use the Supabase **Session pooler** connection string for `DATABASE_URL` (the migration is still run through the Supabase SQL editor or CLI).

## Supabase setup

1. Create project `moholagprsmcxctnedlu` or point the environment variables at a Supabase project.
2. Run `supabase/migrations/202612030001_initial_applypilot.sql` in the SQL editor.
3. Run `supabase/seed.sql` while authenticated as the seed user, or replace `auth.uid()` with the intended user UUID.
4. Create public-read? Storage: create private buckets `resumes` and `tailored-resumes`. Add authenticated storage policies allowing users to read/write objects under `/<auth.uid()>/*`.
5. Enable Realtime for `applications`, `application_events`, and `jobs` if needed.

## Local development

```bash
cd api
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

cd web
npm install
npm run dev

cd extension
npm install
npm run build
```

Open `http://localhost:3000`. API docs are at `http://localhost:8000/docs`.

## Resume template

Place or replace the real PDF layout at `api/templates/resume.html`. ApplyPilot applies dynamic values and renders it unchanged structurally with Playwright. `/api/templates/resume.html` is currently a conservative starter and must be replaced if an exact existing resume layout is required.

## Gmail OAuth

Create a Google OAuth Web application. Add the exact redirect URI in `GOOGLE_REDIRECT_URI`, enable Gmail API, and request only `https://www.googleapis.com/auth/gmail.send`. Store only encrypted refresh/access tokens in `gmail_tokens`; sending must always require explicit application approval.

## Deployment

- Web: import `/web` as a Vercel project. Set `NEXT_PUBLIC_*` variables.
- API: use `/api/render.yaml` or deploy `/api` with the Dockerfile. Set the API environment variables and allow the web origin in `ALLOWED_ORIGINS`.
- Extension: run `npm run build`, open `chrome://extensions`, enable Developer mode, choose Load unpacked, and select `/extension/dist`.

## Troubleshooting

- **Platform forms changed:** update selectors in `extension/src/platforms.ts` and content scripts. Never weaken CAPTCHA/login checks.
- **Supabase JWT rejected:** verify `SUPABASE_JWT_SECRET`; if using asymmetric JWT mode, configure a JWKS verifier instead.
- **Render cannot reach direct Postgres:** use the Supabase Session pooler and ensure the pooler mode matches IPv4/IPv6 availability.
- **AI key missing:** discovery and profile routes still work; AI routes return a clear 502 or configuration error.
- **Job source missing:** optional APIs are skipped cleanly when keys are absent.

## Manual checklist

- [ ] Fill API environment values
- [ ] Fill web public Supabase values
- [ ] Fill extension Vite values
- [ ] Configure Google OAuth and Gmail send scope
- [ ] Place the exact resume layout at `api/templates/resume.html`
- [ ] Create `resumes` and `tailored-resumes` Storage buckets and policies
- [ ] Run migration and seed SQL
- [ ] Configure LinkedIn/Indeed as approve-only
