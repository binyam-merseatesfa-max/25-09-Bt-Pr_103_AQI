# CLAUDE.md — Project decisions for Bolt

## Architecture decisions

This project uses a **vanilla JS frontend** (no React, no Vite, no build step)
and a **Python FastAPI backend**. The original Bolt Vite-React-TS template
scaffolding was removed on 2026-07-28 because it was unused dead weight.

**Do NOT reintroduce** React, Vite, TypeScript, Tailwind, ESLint, or any
Node.js build tooling. The frontend is plain HTML/CSS/JS in `frontend/`.
The backend is Python in `backend/`. Tests are pytest in `tests/`.

## What the project is

A cloud-native air quality + allergy index app:
- Frontend: `frontend/` (vanilla JS, served by FastAPI StaticFiles locally, S3+CloudFront in prod)
- Backend: `backend/` (FastAPI, Lambda via Mangum)
- Infra: `terraform/` (S3, Lambda, API Gateway, DynamoDB, CloudFront)
- CI/CD: `.github/workflows/` (ci.yml, deploy.yml, destroy.yml)
- Docker: `docker/` (Dockerfile for local dev, Dockerfile.lambda for AWS)

## Verification commands

- `ruff check backend/ tests/` — lint
- `pytest -m 'not api' -q` — offline tests (CI runs these)
- `docker build -f docker/Dockerfile -t aqi-app .` — Docker build (run locally)

## Phase status

- Phases 1-5 complete (backend, tests, Docker, CI, Terraform, deploy/destroy workflows, DynamoDB cache, city wishlist + leaderboard)
- Stretch: semi-automated city onboarding (not started)

See `docs/STATUS.md` for the full status tracker.
