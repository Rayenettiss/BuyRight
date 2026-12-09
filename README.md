# BuyRight

Financially-aware product discovery. BuyRight scans supported shops, then tells each user whether a product fits their budget (in budget, a stretch, or over budget) and explains why. BuyRight never processes payments: it links out to the shop.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js (App Router), TypeScript, Tailwind CSS |
| Backend | FastAPI, SQLAlchemy, Alembic |
| Database | PostgreSQL |
| Vector search | Qdrant |
| Deployment (planned) | Vercel (frontend), Render (backend), Neon (Postgres), Qdrant Cloud |

## Prerequisites

- Node.js 20+
- Python 3.12+
- Docker Desktop
- Git

## Getting started

### 1. Clone and configure env files

```powershell
git clone https://github.com/Rayenettiss/BuyRight.git
cd buyright
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env.local
```

Edit `backend\.env` and set `JWT_SECRET`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Never commit `.env` or `.env.local`. Share secrets through the team password manager, not chat.

### 2. Start Postgres and Qdrant (local)

```powershell
docker compose up -d
docker compose ps
```

PostgreSQL is exposed on host port `5432` by default. If another local Postgres already uses it, set `POSTGRES_PORT=5433` in the root `.env` and use the same port in `DATABASE_URL` (`backend/.env`).

### 3. Run the backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

> After every `git pull`, run `alembic upgrade head` (from `backend`) before starting the API. A new migration on a database that has not run it makes every login and page fail with a 500, so the API now refuses to start and prints this command instead.

> Demo data: `python -m scripts.seed_catalog` (from `backend`) adds the 3 shops, the categories and 16 sample products. With internet, `python -m scripts.preload_shops` then reads the 3 shops at the same time for 5 minutes (`--minutes N` to change) and saves real products, prices and photos from the shop sites, so a scan works offline afterwards (`SCAN_MODE=catalog`).

- API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/api/v1/health

### Optional: index the catalog for semantic search

The local embedding model is not part of `requirements.txt` (CI and the API do not need it):

```powershell
cd backend
pip install -r requirements-ml.txt
alembic upgrade head
python -m scripts.seed_catalog
python -m scripts.index_catalog            # only new or changed chunks are embedded
python -m scripts.index_catalog --dry-run  # show the counts, write nothing
python -m scripts.index_catalog --recreate # rebuild both Qdrant collections (needed if the model's vector size changes)
python -m scripts.index_catalog --query "pc portable" --limit 5  # debug search, not an API
python -m scripts.benchmark_embeddings   # compare embedding models on a small test set, writes docs/embedding-benchmark.md
```

Qdrant dashboard: http://localhost:6333/dashboard. The first run downloads the model from Hugging Face.

### 4. Run the frontend

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 (Next.js uses the next free port if 3000 is taken).

On macOS or Linux, activate the venv with `source .venv/bin/activate` and copy env files with `cp`.

## Environment

| Where | Qdrant used | How |
|---|---|---|
| Local development | Local Docker (`http://localhost:6333`) | Default in `backend/.env.example` |
| Deployed app and demo | Qdrant Cloud | Set `QDRANT_URL` and `QDRANT_API_KEY` in the host's environment variables |

Local and cloud Qdrant do not share data. Always check which one your `.env` points to before a large scrape.

## Project structure

```
buyright/
├── frontend/        Next.js app
├── backend/
│   ├── app/         routers, services, engine, models, schemas, core
│   ├── alembic/     database migrations
│   ├── scripts/     seed scripts
│   └── tests/
├── docs/            design docs and decisions
└── docker-compose.yml
```

## Documentation

Design documents live in [`docs/`](docs/): API design, scraping, recommendation logic, data layer, financial rules, embeddings, and the team workflow.

## Contributing

Read [`docs/github-workflow.md`](docs/github-workflow.md) (Git, commits, PRs, releases) and [`docs/07-team-workflow-contributing.md`](docs/07-team-workflow-contributing.md) (code conventions) before your first PR.

- Branch from `main`: `feature/BR-<issue>-<slug>`, `fix/...`, `chore/...`
- Conventional Commits, for example `feat(scan): add per-shop progress polling`
- One PR per change, 1 approval, CI green, squash merge
- Never commit secrets