# Faturify API

Production-ready FastAPI backend for **Faturify** — AI-powered invoice intelligence and inventory management for SMBs (Kosovo-focused sample data).

## Stack

- Python 3.11+
- FastAPI + Uvicorn
- SQLAlchemy 2.x + Alembic
- PostgreSQL
- Pydantic v2 (camelCase JSON to match the Next.js frontend)
- JWT auth (`python-jose` + `passlib[bcrypt]`)
- OpenAI SDK (optional; mock fallback when unset)

## Quick start (local)

### 1. PostgreSQL

Start your local Postgres (Homebrew example):

```bash
brew services start postgresql@14
```

Create the app database and user (once):

```bash
psql -d postgres <<'SQL'
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'faturify') THEN
    CREATE ROLE faturify LOGIN PASSWORD 'faturify';
  END IF;
END
$$;
SELECT 'CREATE DATABASE faturify OWNER faturify'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'faturify')\gexec
GRANT ALL PRIVILEGES ON DATABASE faturify TO faturify;
\c faturify
GRANT ALL ON SCHEMA public TO faturify;
ALTER SCHEMA public OWNER TO faturify;
SQL
```

### 2. App setup

```bash
cp .env.example .env
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

alembic upgrade head
python -m app.seed.seed_data
uvicorn app.main:app --reload --port 8000
```

API: http://localhost:8000  
Swagger: http://localhost:8000/docs  
Health: http://localhost:8000/health  

Re-seed (destructive):

```bash
python -m app.seed.seed_data --force
```

## Demo credentials

| Email | Password | Business |
|-------|----------|----------|
| `ardit@abcconstruction-ks.com` | `password123` | ABC Construction |
| `blerta@farmaciaprizreni.com` | `password123` | Farmacia Prizreni |
| `driton@tregumarketi.com` | `password123` | Tregu Marketi |

## Auth

```
Authorization: Bearer <jwt_access_token>
```

JWT payload includes `sub` (user id), `business_id`, `email`, and `exp`.  
All business-scoped routes filter by `business_id` from the token.

Login `rememberMe: true` → token expiry uses `REFRESH_TOKEN_EXPIRE_DAYS` (default 30).  
Otherwise → `ACCESS_TOKEN_EXPIRE_MINUTES` (default 1440 / 1 day).

## API surface (`/api/v1`)

| Method | Path | Auth |
|--------|------|------|
| POST | `/auth/register` | No |
| POST | `/auth/login` | No |
| GET | `/auth/me` | Bearer |
| POST | `/auth/logout` | Bearer |
| GET | `/dashboard/stats` | Bearer |
| GET | `/products` | Bearer |
| GET | `/products/{id}` | Bearer |
| GET | `/inventory/movements` | Bearer |
| GET | `/invoices` | Bearer |
| GET | `/invoices/{id}` | Bearer |
| POST | `/invoices/upload` | Bearer (multipart `file`) |
| POST | `/invoices/{id}/confirm` | Bearer |
| GET | `/insights` | Bearer |
| GET | `/suppliers` | Bearer |
| GET | `/analytics/sales-trend` | Bearer |
| GET | `/analytics/stock-movement` | Bearer |
| GET | `/analytics/revenue` | Bearer |
| GET | `/settings/database` | Bearer |
| PUT | `/settings/database` | Bearer |
| POST | `/settings/database/test` | Bearer — **live** TCP/SQL probe (PostgreSQL / MySQL) |

`POST /settings/database/test` opens a real connection (`SELECT 1`) with a short timeout, then persists `status`, `lastTestedAt`, and `lastMessage`. Secrets are masked on `GET`. Sending a masked password (`••••`) on save/test keeps the stored value.

| GET | `/health` | No |

JSON responses use **camelCase** keys matching the frontend TypeScript interfaces (`businessId`, `purchasePrice`, `createdAt`, etc.).

## OpenAI

| Condition | Behavior |
|-----------|----------|
| `OPENAI_API_KEY` empty **or** `USE_MOCK_AI=true` | Local inventory insights + mock invoice OCR |
| Key set **and** `USE_MOCK_AI=false` | Live OpenAI for **AI Insights refresh** + invoice scan OCR |

1. Put your key in `.env`:
   ```env
   OPENAI_API_KEY=sk-...
   USE_MOCK_AI=false
   OPENAI_MODEL=gpt-4o-mini
   ```
2. Restart the API (`uvicorn` / Docker).
3. Open **AI Insights** → badge should say **OpenAI connected** → click **Refresh with AI**.

`GET /insights/ai-status` reports whether the key is active.  
`POST /insights/refresh` sends your products/invoices/suppliers as context to OpenAI and replaces stored insights.

## Frontend connection checklist

In `faturify-frontend/.env.local`:

```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_USE_MOCK_API=false
```

1. Point `lib/auth.ts` login/register at `POST /auth/login` and `POST /auth/register`.
2. Store `{ user, business, token, expiresAt }` in `localStorage` under `faturify_session`.
3. Send `Authorization: Bearer <token>` via `getAuthHeader()`.
4. For invoice upload, **do not** force `Content-Type: application/json` on `FormData` (let the browser set the multipart boundary). Field name must be `file`.
5. Set `OPENAI_API_KEY` + `USE_MOCK_AI=false` only when ready for live invoice AI.

CORS is enabled for `http://localhost:3000` and `http://127.0.0.1:3000`.

## Tests

```bash
pytest -q
```

## Project layout

```
app/
  main.py
  core/          # config, security, deps
  db/            # session, base, init
  models/
  schemas/       # Pydantic v2 camelCase
  api/v1/        # routers
  services/      # business logic + OpenAI
  seed/
alembic/
tests/
uploads/
```

## Environment

See `.env.example`. Never commit real secrets or API keys.
