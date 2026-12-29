# Linefit

![CI](https://github.com/yigitcangirgin/ilanuyum/actions/workflows/ci.yml/badge.svg)

A job application tracker that shows which requirements of a posting your CV covers, line by line:
a clean REST API (FastAPI) with a small, dependency-free web UI. Formerly called İlanUyum.

**Live demo:** <https://linefit.onrender.com>. Click "Try the demo" to get your own sandbox
with five sample postings and a sample CV, no sign-up needed. It runs on a free instance that
sleeps when idle, so the first request can take about a minute.

![Landing page](docs/landing.png)
![Best matches](docs/dashboard.PNG)
![Applications: status and requested skills](docs/applications.png)
![API docs](docs/api-docs.PNG)

## Features

- Register and log in with email and password (argon2 hashing, JWT bearer tokens)
- Full CRUD for job applications, with `PUT` (replace) and `PATCH` (partial update)
- Filter by status, paginate with `skip` / `limit`
- Per-status statistics endpoint
- CV upload (PDF) and a "Best matches" ranking of your saved postings, computed locally with embeddings (no paid API)
- CV vs. job posting match analysis with an LLM, run by a Celery worker
- Skills, experience and seniority extracted from job descriptions, with a "most requested skills" view
- Redis cache for statistics and a per-user hourly limit on match analyses
- Strict per-user isolation: you can never see or touch another user's data
- One-click demo: every visitor gets a throwaway user with sample data, deleted after 24 hours
- Vanilla JS dashboard (no frameworks, no CDNs), light and dark mode, responsive
- Alembic migrations, Docker Compose (API, worker, PostgreSQL, RabbitMQ, Redis), GitHub Actions CI with a Compose smoke test

## Tech stack

Python 3.12+, FastAPI, SQLAlchemy 2.0 (sync), Pydantic v2, PyJWT, pwdlib (argon2), Jinja2,
Alembic, Celery, RabbitMQ, Redis, SQLite (default) / PostgreSQL, pytest + httpx, fakeredis,
ruff, uv.

## Quick start

```bash
uv sync
uv run alembic upgrade head
TASK_ALWAYS_EAGER=true uv run uvicorn app.main:app --reload
```

On Windows PowerShell:

```powershell
uv sync
uv run alembic upgrade head
$env:TASK_ALWAYS_EAGER="true"; uv run uvicorn app.main:app --reload
```

`TASK_ALWAYS_EAGER=true` runs the background jobs inside the request, so you need neither Docker
nor RabbitMQ. The first CV upload downloads the embedding
model (~220 MB) once.

Then open <http://127.0.0.1:8000/docs> for the interactive API docs and
<http://127.0.0.1:8000/> for the web UI.

Configuration comes from environment variables or a `.env` file (see `.env.example`):
`DATABASE_URL`, `SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`.
Change `SECRET_KEY` outside development.

## Docker quick start

```bash
docker compose up --build
```

This starts PostgreSQL, RabbitMQ, Redis, the API (which applies the migrations) and the
Celery worker, and serves the app on port 8000. Set `ANTHROPIC_API_KEY` (or `OPENAI_API_KEY`
with `LLM_PROVIDER=openai`) to enable match analysis; everything else works without it.

`scripts/smoke.sh` brings the stack up, adds a job posting and checks that the worker
extracted its skills. CI runs it after the unit tests.

## Deployment (free tier)

The live demo runs on [Render](https://render.com)'s free plan as a single container, built from
`render.yaml` and `deploy/render/`. Redis inside the container handles the cache and the rate
limits, and jobs run inside the API process. The LLM and the embeddings come from the free Gemini
API. When its quota runs out, the analysis fails with a clear message.

The repository is also ready for [Vercel](https://vercel.com)'s free Hobby plan: one Python
function with a free [Neon](https://neon.tech) PostgreSQL database (pgvector) and the same Gemini
API. A function has no worker, no Redis and no room for a local model, so this setup differs from
Docker Compose:

- **Embeddings come from the Gemini API** (`EMBEDDING_PROVIDER=gemini`, `gemini-embedding-001`
  cut to 384 dimensions). The vector size is the same, so the schema does not change. Gemini
  vectors sit closer together, so the coverage threshold is 0.835 instead of 0.55; it was
  measured on real postings. `fastembed` is an optional dependency and is not installed.
- **Jobs run inside the request** (`TASK_ALWAYS_EAGER=true`); there is no Celery worker.
- **Rate limits are counted in PostgreSQL** (`RATE_LIMIT_STORE=database`). One
  `INSERT ... ON CONFLICT DO UPDATE` adds to the counter, so parallel function instances cannot
  lose a count. Statistics are not cached in this mode.
- **The production build** checks the settings, applies the migrations and deletes expired demo
  users (`deploy/vercel/build.py`). Preview builds never touch the database schema.
- **Limits keep the free quota safe:** at most 50 match analyses a day across all users
  (`MATCH_DAILY_LIMIT`) and 30 new demo sessions an hour (`DEMO_HOURLY_LIMIT`).

To deploy your own copy to Vercel, import the repository in Vercel and paste
`deploy/vercel/env.example` into its environment variables:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Neon connection string, pasted as is (`postgresql://...` is accepted) |
| `SECRET_KEY` | A long random string, e.g. `openssl rand -hex 32` |
| `OPENAI_API_KEY` | Gemini API key from Google AI Studio |
| `LLM_MODEL` | A Gemini Flash model name |

Setting `MOVED_TO` on an old deployment redirects its links to the new address.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `LLM_BASE_URL` | unset | Base URL for any OpenAI-compatible API (used with `LLM_PROVIDER=openai`) |
| `LLM_JSON_MODE` | `true` | Send `response_format: json_object`; turn off for providers that reject it |
| `EMBEDDING_PROVIDER` | `local` | `local` (fastembed) or `gemini` |
| `GEMINI_API_KEY` | unset | Key for Gemini embeddings; falls back to `OPENAI_API_KEY` |
| `MATCH_DAILY_LIMIT` | `0` | Match analyses per day across all users; `0` turns it off |
| `RATE_LIMIT_STORE` | `redis` | Where rate limits are counted: `redis` or `database` |
| `MOVED_TO` | unset | Redirect every page except `/health` to this address |
| `DEMO_ENABLED` | `false` | Show the "Try the demo" button and enable `POST /auth/demo` |
| `DEMO_HOURLY_LIMIT` | `30` | New demo sessions per hour across all visitors |

## Architecture

```mermaid
flowchart LR
    UI[Dashboard] -->|REST| API[FastAPI]
    API -->|SQL| DB[(PostgreSQL)]
    API -->|cache, rate limit| R[(Redis)]
    API -->|publish task| MQ[[RabbitMQ]]
    MQ --> W[Celery worker]
    W -->|SQL| DB
    W -->|invalidate cache| R
    W -->|HTTPS| LLM[LLM provider]
    W -->|embed chunks| EM[Embedding model]
    W -->|vectors| DB
```

**Why a queue?** An LLM call takes seconds and depends on an outside service that can be
slow or down. Keeping it out of the request means the API answers right away (`202`),
provider errors are retried with backoff without the user waiting, and a worker crash puts
the message back on the queue (`acks_late`). Skill extraction also goes through the queue,
but it is cheap, so if RabbitMQ is down it simply runs inside the request.

**Why one application and not microservices?** There is one database, one developer and free
hosting, so splitting it up would add network calls and deployments without solving a
problem. It is a layered modular monolith; only slow work runs in a separate worker process.

| Layer | Job | Must not |
|-------|-----|----------|
| `routers/` | HTTP: input, status codes, response models | run queries or publish jobs |
| `services/` | rules, transactions, ownership checks | know about FastAPI |
| `tasks.py` | background jobs run by the worker | import routers or services |
| `ranking.py`, `matching.py`, `chunking.py` | scoring, prompts and text splitting | import the layers above |

Services raise the errors in `errors.py`, and one handler in `main.py` turns them into HTTP
responses. `tests/test_architecture.py` fails if a layer imports something it should not.

## API

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | no | Health check (runs `SELECT 1`) |
| POST | `/auth/register` | no | Create an account (409 if the email exists) |
| POST | `/auth/login` | no | OAuth2 form login, returns a bearer token |
| POST | `/auth/demo` | no | Create a demo user with sample data and return its token (404 when off) |
| GET | `/auth/me` | yes | Current user |
| GET | `/applications` | yes | List; `status`, `skip`, `limit` query params |
| GET | `/applications/stats` | yes | Totals and counts per status |
| GET | `/applications/skills/stats` | yes | Most requested skills across your job postings, and whether your CV shows them |
| POST | `/applications` | yes | Create (201) |
| GET | `/applications/{id}` | yes | Read one (404 if missing or not yours) |
| PUT | `/applications/{id}` | yes | Replace |
| PATCH | `/applications/{id}` | yes | Partial update |
| DELETE | `/applications/{id}` | yes | Delete (204) |
| POST | `/applications/{id}/match` | yes | Queue a CV vs. job posting analysis (202) |
| GET | `/applications/{id}/matches/{match_id}` | yes | One analysis and its status |
| GET | `/applications/{id}/matches` | yes | Previous match analyses, newest first |
| POST | `/me/cv` | yes | Upload a PDF CV (multipart `file`); indexed in the background (202) |
| GET | `/me/cv` | yes | Your CV and its indexing status (404 if none) |
| DELETE | `/me/cv` | yes | Delete the CV text and its embeddings (204) |
| GET | `/me/matches` | yes | Your postings ranked against your CV, with evidence; `limit` query param |

## CV match analysis (LLM)

`POST /applications/{id}/match` queues a comparison of a CV with the application's job posting
and answers `202 Accepted` right away. A Celery worker calls the LLM in the background; the
client polls `GET /applications/{id}/matches/{match_id}` until `status` is `done` or `failed`.
The result is a fit score with the matched and missing requirements and concrete suggestions.

```jsonc
// request
{"cv_text": "Python backend developer ...", "job_description": "We are hiring ... (optional)"}

// GET /applications/3/matches/1 once the worker is done
{
  "id": 1, "application_id": 3, "status": "done", "score": 72,
  "model": "claude-haiku-5-5", "error": null,
  "summary": "Strong FastAPI and PostgreSQL match; no Kubernetes experience.",
  "matched_skills": ["FastAPI", "PostgreSQL", "Docker"],
  "missing_skills": ["Kubernetes"],
  "suggestions": ["Mention the Docker Compose setup in the CV."],
  "created_at": "2026-11-10T00:00:00Z"
}
```

How it works:

- **Provider-agnostic.** Anthropic (default) or OpenAI, chosen with `LLM_PROVIDER`; the API key
  comes from the environment. Both are called with plain `httpx`, no vendor SDK. Without a key the
  endpoint answers 503 and the rest of the API keeps working.
- **Validated output.** The model must answer with one JSON object, which is validated with a
  Pydantic schema (score 0-100, bounded lists and lengths). An invalid answer is retried once.
- **Background job.** The analysis moves `pending -> running -> done | failed`. Provider errors
  are retried with exponential backoff (3 attempts in total); a task that finds the analysis
  already finished does nothing, so a redelivered message never pays for a second LLM call.
  If the queue is down the request answers 503 and the analysis is marked `failed`.
- **Prompt-injection aware.** The CV and the posting are passed inside `<cv>` and `<job_posting>`
  tags and the system prompt tells the model to treat them as data, never as instructions.
- **Privacy.** The CV text is kept only until the worker finishes, then deleted; it is never
  returned by the API.
- **Rate limit.** Each user can request 10 analyses per hour (`MATCH_RATE_LIMIT_PER_HOUR`); the
  next request gets `429` with a `Retry-After` header. The counter lives in Redis, or in
  PostgreSQL on a host without Redis.
- **Cache.** `/applications/stats` and `/applications/skills/stats` are cached in Redis per user
  and cleared on every write. If Redis is down the API reads from the database and the rate
  limit is skipped, so nothing returns 500.
- **Ownership.** Same rule as the rest of the API: another user's application returns 404, before
  any paid LLM call is made.
- **Tested without network.** Celery runs tasks eagerly in tests, the LLM is replaced with a
  fake, and the HTTP clients are tested with `httpx.MockTransport`.

## Matching without paid APIs

`GET /me/matches` ranks your saved postings against your uploaded CV without calling any
paid service:

1. **Chunking.** The CV and each job description are split into short sentences and lines
   (15 to 500 characters). Duplicates and section headings such as `TECHNICAL SKILLS` or
   `What you will bring:` are dropped, and a sentence that a PDF wrapped over several lines is
   joined again.
2. **Local embeddings.** A worker turns every chunk into a 384-dimension vector with a
   multilingual sentence model (`paraphrase-multilingual-MiniLM-L12-v2`, run on CPU through
   fastembed). The model is downloaded once (~220 MB) and cached; in Docker it lives in the
   `models` volume.
3. **Coverage score.** Lines that describe the job or the company rather than the candidate
   ("You work with...", "You will build...", "We offer...", "Join the team behind our...") are
   not counted as requirements, and neither are lines that ask for nothing ("0-2 years of
   experience").
   Each remaining requirement is compared with every CV chunk by cosine similarity, and it
   counts as covered when:
   - its best CV chunk scores at least 0.55, **or**
   - the CV names the skills it asks for, found with the same rules as the skill extractor
     (any of them for "Java, C# or Python", all of them otherwise); a line of more
     than 10 words must also score at least 0.45, so a passing "REST" in an unrelated line does
     not count,
   - **but not** when it is a short line whose skills are all missing from the CV: "Spring Boot
     and Hibernate" stays a gap for a Python CV, however close the two lines score,
   - **and**, if it asks for N years of experience, the CV states at least N years (a degree
     with dates does not count).

   The score is the percentage of covered requirements, and the requirement and CV sentence
   pairs are returned as evidence, covered ones first.

The same CV chunks are passed to the LLM analysis as cited evidence, so `POST
/applications/{id}/match` can be called without `cv_text` and uses the uploaded CV.

**Why no HNSW index?** Every query is filtered by owner first, and one user has one CV and a
few hundred postings at most. An exact scan over that many vectors takes milliseconds, so an
approximate index would add build cost and recall loss for nothing. It becomes worth it when a
single query has to search a large shared collection.

**Privacy.** The extracted CV text is stored, split into chunks, so postings can be matched
against it. `DELETE /me/cv` removes the CV, its text and all of its embeddings. Uploading a new
CV replaces the old one. Other users' CVs and postings always answer 404.

## Project structure

```
app/
  main.py            app wiring, static mount
  config.py          settings (pydantic-settings)
  database.py        engine, session, Base, get_db
  models.py          SQLAlchemy models
  schemas.py         Pydantic schemas
  security.py        password hashing, JWT
  deps.py            auth dependencies
  errors.py          errors raised by services, mapped to HTTP in main.py
  llm.py             Anthropic / OpenAI clients over httpx
  matching.py        CV <-> job posting prompt, parsing and validation
  match_status.py    analysis status transitions
  worker.py          Celery app
  tasks.py           background jobs
  skills.py          rule-based skill, experience and seniority extraction
  chunking.py        splits CVs and postings into sentences
  embeddings.py      local embedding model, or Gemini embeddings when hosted
  ranking.py         requirement coverage score
  cv_text.py         PDF to text
  types.py           custom column types
  cache.py           cache and rate limits
  counters.py        rate-limit counters in the database, for hosts without Redis
  demo.py            per-visitor demo sandbox
  startup.py         start-up maintenance
  routers/           health, auth, applications, me, pages
  services/          accounts, applications, analyses, cvs, matches
  templates/         Jinja2 pages
  static/            CSS, JS modules (no build step) and self-hosted fonts (SIL OFL)
alembic/             migrations
tests/               pytest suite
scripts/smoke.sh     Docker Compose smoke test
deploy/vercel/       build step and settings for Vercel
deploy/render/       single-container image for Render
vercel.json          Vercel function settings
render.yaml          Render Blueprint
docs/                screenshots
```

## Tests and lint

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .

# browser tests
uv run playwright install chromium
uv run pytest -m e2e
```

| Tool | What it checks |
|------|----------------|
| pytest | rules, endpoints, ranking and migrations; needs no network or API key |
| [Schemathesis](https://github.com/schemathesis/schemathesis) | sends generated requests to every endpoint in the OpenAPI schema and fails on a crash or an undocumented answer |
| [Playwright](https://github.com/microsoft/playwright) | the main user journeys in Chromium, Firefox and WebKit, from sign-up to AI analysis, with fake AI services |
| [axe-core](https://github.com/dequelabs/axe-core) | accessibility of every page, in the light and dark theme |

Schemathesis found that a very large record ID and broken Unicode both ended in a `500`. They are
now rejected with a `422`, and `tests/test_api_contract.py` keeps it that way.

## Design decisions

- **Sync SQLAlchemy first.** Simpler to read, debug and test; FastAPI runs sync endpoints in a
  thread pool. Async can come later if it is actually needed.
- **Ownership checks return 404, not 403.** A 403 would confirm that someone else's record exists.
- **Static route before dynamic route.** `/applications/stats` is declared before
  `/applications/{application_id}`, otherwise "stats" would be parsed as an id.
- **Alembic over `create_all`.** The schema is versioned and reproducible; the app never creates tables.
  Tests use `create_all` on an in-memory database.
- **Passwords are hashed with argon2** (via pwdlib), never stored or logged in plain text.
- **JWT access tokens** carry the user id as `sub` and expire (30 minutes by default).

## Roadmap

See [ROADMAP.md](ROADMAP.md).

## What I learned

I built Linefit to practice backend development with FastAPI beyond tutorial-level
examples. These are the main things I took away:

- **Layered structure.** I keep the database models (`models.py`) and the API schemas
  (`schemas.py`) separate. The models describe tables; the schemas describe what the API
  accepts and returns, so internal fields such as `hashed_password` never leak into a response.
- **Authentication.** Passwords are hashed with Argon2 and never stored in plain text. After
  login the API returns a signed JWT, and a dependency (`get_current_user`) checks it on every
  protected route. Wrong email and wrong password return the same error on purpose, so an
  attacker cannot find out which emails are registered.
- **Authorization.** Every query on applications is filtered by the current user. If someone
  requests another user's application, the API returns 404 instead of 403, so it does not
  reveal that the record exists.
- **Migrations with Alembic.** Instead of `create_all()` I use versioned migrations, so the
  schema can change over time without losing data. The same migration runs on SQLite
  locally and on PostgreSQL in Docker.
- **Testing.** The test suite uses an in-memory SQLite database and FastAPI's dependency
  overrides, so each test starts with a clean database and never touches real data. I tested
  the failure cases too: duplicate emails, invalid input, missing tokens, and access to
  another user's data.
- **PUT vs PATCH.** PUT replaces the whole resource, while PATCH updates only the fields
  that were sent (`model_dump(exclude_unset=True)`).
- **Tooling.** Docker Compose runs the API with PostgreSQL, and GitHub Actions runs ruff and
  pytest on every push. Setting up WSL and virtualization for Docker Desktop on Windows was
  its own lesson in debugging environments.

### What I would improve next

- Add search and sorting for applications.
- Accept DOCX CVs (PDF is supported).
- Add refresh tokens and rate limiting for login attempts.