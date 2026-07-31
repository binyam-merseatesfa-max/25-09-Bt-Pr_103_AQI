# ARCHITECTURE.md — Single Source of Truth

> Air quality + allergy index app. Vanilla JS frontend, Python FastAPI backend,
> AWS cloud-native infra. Built as a Cloud DevOps course project.
> Last updated: 2026-07-31

## What the app does

Shows a 5-day air quality + allergy forecast for a selected city. Two cities:
Bremen (AQI + pollen) and Addis Ababa (AQI only — pollen unavailable, UI
degrades gracefully). Data source: [Open-Meteo](https://open-meteo.com) (free,
no API key).

Visitors can also suggest cities they'd like to see added via a wishlist form.
The most-requested cities appear on a leaderboard and feed the future
semi-automated onboarding stretch goal.

## Architecture

```
Browser (vanilla JS)
   │
   ├─ static files ──→ S3 ──→ CloudFront
   │
   ├─ /api/aqi, /api/cities, /api/health
   │        ─────→ API Gateway (HTTP) ──→ Lambda (FastAPI + Mangum)
   │                                          │
   │                    Open-Meteo API ←──────┤
   │                                          └──→ DynamoDB (cache + hit counter)
   │
   └─ /api/wishlist (POST + GET)
            ─────→ API Gateway (HTTP) ──→ Lambda (FastAPI + Mangum)
                                          └──→ DynamoDB (wishlist + leaderboard)
```

## Repo layout

```
frontend/     index.html, style.css, app.js   (vanilla JS, no build step)
backend/      FastAPI app + services
  app.py        endpoints, cache + wishlist logic, storage selection
  aggregation.py  hourly→daily aggregation, AQI bands, allergy index (pure functions)
  openmeteo.py  Open-Meteo API client (httpx)
  cities.py     known cities registry (hardcoded coords)
  storage.py    Storage protocol + InMemory + DynamoDB implementations (cache)
  wishlist.py   Wishlist storage (InMemory + DynamoDB), city normalization
  lambda_handler.py  Mangum wrapper for Lambda
  run.py         dev entrypoint (uvicorn + static files)
tests/        pytest (aggregation=unit, storage=moto-mocked DDB, wishlist=moto+API, api=live network)
terraform/    AWS IaC (S3, Lambda, API Gateway, DynamoDB×2, CloudFront, IAM)
.github/      CI (lint+test+docker) and deploy/destroy workflows
docker/       Dockerfile (dev) + Dockerfile.lambda (prod)
docs/         this file, PROJECT_CHARTER, STATUS, SETUP_AWS_RESOURCES
```

## Module data flow

### AQI forecast
```
GET /api/aqi?city=bremen
  → app.py: validate city in CITIES registry
  → storage.get(city_id)  →  cache hit & fresh (<24h)?
      YES → increment_hit, return cached (served_from_cache=true)
      NO  → openmeteo.fetch_hourly_air_quality(lat, lon)
          → aggregation.aggregate_hourly_to_daily(hourly)
          → storage.put(city_id, record)
          → return record (served_from_cache=false)
```

### Wishlist
```
POST /api/wishlist  {"city": "Paris, France"}
  → app.py: normalize_city (trim, collapse whitespace, max 50 chars)
  → reject if empty after normalization (422)
  → wishlist.add(city) → DynamoDB UpdateItem (atomic increment)
  → return {city, request_count}

GET /api/wishlist
  → wishlist.top(10) → DynamoDB Scan → sort by request_count desc
  → return [{city_name, request_count}, ...]
```

## AWS resources and rationale

| Resource | Type | Why chosen |
|----------|------|------------|
| S3 bucket | `aws_s3_bucket.frontend` | Cheapest static hosting. Private (no public access); CloudFront OAC is the only reader. |
| CloudFront | `aws_cloudfront_distribution.cdn` | CDN for the frontend + reverse proxy for `/api/*` to API Gateway. One public URL for both static and API. OAC (not deprecated OAI) for S3 access. |
| API Gateway | `aws_apigatewayv2_api` (HTTP API) | Cheaper and simpler than REST API. `ANY /api/{proxy+}` routes all API traffic to Lambda. Auto-deployed `$default` stage — no stage prefix in URLs. |
| Lambda | `aws_lambda_function.api` | Serverless compute, scales to zero. Container image from ECR (packaged via Mangum). 512 MB, 30 s timeout. |
| ECR | externally managed | Stores the Lambda container image. Created once in the console; Terraform references it as a data source. |
| DynamoDB (cache) | `aws_dynamodb_table.cache` | Serverless, pay-per-request, fits single-key (city_id) access pattern. Stores full API record with 24-hour TTL. |
| DynamoDB (wishlist) | `aws_dynamodb_table.wishlist` | Phase 5. PK = city_name. Atomic request_count increments via UpdateItem + if_not_exists. Scan + Python sort for leaderboard. |
| IAM deploy role | externally managed | GitHub Actions assumes via OIDC (no long-lived keys). Created once in the console; Terraform references as data source. |
| IAM Lambda role | `aws_iam_role.lambda` | Execution role with CloudWatch Logs, DynamoDB, and KMS decrypt permissions. Managed by Terraform. |
| S3 (state) | externally managed | Terraform remote state with native S3 lockfile (Terraform 1.10+). No DynamoDB lock table needed. |

## Key design decisions

### Why vanilla JS (no React/Vite/build step)?
Course requirement: demonstrate cloud infra, not frontend frameworks. A static
frontend served from S3+CloudFront is the cheapest, simplest production setup.
No build step means no Node tooling in CI — only Python.

### Why FastAPI on Lambda?
FastAPI is async (matches httpx for Open-Meteo calls), has automatic validation
and OpenAPI docs, and packages cleanly into a Lambda container via Mangum.

### Why a Storage Protocol with two implementations?
`InMemoryStorage` (dev) and `DynamoDBStorage` (prod) share the same async
interface (`get`/`put`/`increment_hit`). The app selects at startup based on
`DDB_TABLE_NAME` env var — no code changes between local and prod. Tests use
moto to mock DynamoDB, so the full test suite runs offline.

The same dual-mode pattern is reused for the wishlist (Phase 5):
`InMemoryWishlist` / `DynamoDBWishlist` selected via `WISHLIST_TABLE_NAME`.

### Why a 24-hour cache?
Open-Meteo's free tier has rate limits. Air quality data doesn't change
meaningfully within a day. One refresh per city per 24h keeps us well under
limits while serving stale-but-acceptable data. The cache stores the full API
record; `last_refresh` timestamp drives freshness.

### Why DynamoDB (not Postgres/Supabase)?
Course requirement: demonstrate AWS-native services. DynamoDB is serverless,
pay-per-request, and fits the simple single-key (city_id) access pattern. The
schema is a single PK with the full record serialized as DynamoDB types.

### Why hardcoded cities?
Phase 1 simplicity. Two cities prove both the pollen and degrade paths. Stretch
goal: semi-automated city onboarding via config or API.

### Allergy index formula
```
has_pollen:  index = round(0.6 * aqi_max + 0.4 * pollen_score)
             pollen_score = min(100, dominant_pollen_value / 50 * 100)
no pollen:   index = aqi_max
```
Bands (European AQI): 0-20 Good, 21-40 Fair, 41-60 Moderate, 61-80 Poor,
81-100 Very Poor.

## CI/CD pipelines

### CI (`.github/workflows/ci.yml`) — runs on PRs
Lint (ruff) → offline tests (pytest, excluding live API tests) → Docker build
smoke test. No AWS credentials needed.

### Deploy (`.github/workflows/deploy.yml`) — runs on push to `main`
1. **OIDC auth** — assumes the IAM deploy role (no static keys)
2. **ECR push** — build Lambda container image and push to ECR
3. **Orphan import** — reconcile any AWS resources that survived a partial destroy back into Terraform state (S3, DynamoDB, IAM, OAC, API Gateway, Lambda, CloudFront distribution)
4. **KMS cleanup** — cancel key deletion + enable + clear from Lambda if a stale customer-managed KMS key is attached (non-fatal)
5. **Terraform apply** — create/update all AWS resources
6. **Clear KMS key** — ensure Lambda uses AWS-managed default encryption (non-fatal)
7. **Lambda update** — force function to pick up the new ECR image (Terraform ignores `image_uri` changes)
8. **S3 sync** — upload frontend files
9. **CloudFront invalidation** — read distribution ID from `terraform output` (dynamic, not a static variable) and invalidate `/*`
10. **Smoke test** — verify `/api/cities`, `/api/health`, `/api/aqi?city=bremen` all return 200 through CloudFront; pre-cache Bremen data in DynamoDB

### Destroy (`.github/workflows/destroy.yml`) — manual trigger
1. **OIDC auth** — same role as deploy
2. **Orphan import** — same reconciliation step as deploy (ensures all resources including CloudFront are in state before destroy)
3. **Terraform destroy** — remove all AWS resources. If a stale S3 state lock blocks the destroy, automatically force-unlock and retry.
4. **Summary** — notes that the KMS key auto-deletes after its pending-deletion window

### Orphan resource reconciliation
Both deploy and destroy workflows run an "import orphaned resources" step before
the main Terraform command. This handles the case where a previous partial/failed
destroy left AWS resources alive while removing them from Terraform state. Without
this, `terraform apply` would try to recreate them (conflict errors) and
`terraform destroy` would skip them (orphans left behind).

The step imports: S3 bucket, DynamoDB table, IAM Lambda role, CloudFront OAC,
API Gateway, Lambda function, and CloudFront distribution. The CloudFront
distribution is matched by its comment string (`bt-aqi frontend + API proxy`).
If multiple distributions match (e.g. one orphaned from before this fix), the
first is imported and a warning is logged.

## Phase history

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Backend aggregation (TDD), FastAPI endpoints, vanilla frontend | Done |
| 2 | pytest suite, Dockerfile/compose, GitHub Actions CI | Done |
| 3 | Terraform (S3+Lambda+APIGW+DynamoDB+CloudFront), deploy + destroy workflows | Done |
| 4 | DynamoDB cache + hit counter wired into app | Done |
| 5 | City wishlist + leaderboard (DynamoDB, 2 endpoints, frontend) | Done |
| Stretch | Semi-automated city onboarding | Not started |

## Verification commands

```bash
ruff check backend/ tests/         # lint
pytest -m 'not api' -q              # offline tests (CI runs these)
pytest -m 'api' -q                 # live API tests (network required)
docker build -f docker/Dockerfile -t aqi-app .   # Docker build
```

## Test structure

- `test_aggregation.py` — 10 unit tests, pure functions, no I/O (always run)
- `test_storage.py` — 6 tests, moto-mocked DynamoDB, offline (always run)
- `test_wishlist.py` — 12 tests, normalization + InMemory + moto-mocked DynamoDB, offline (always run)
- `test_api.py` — 11 API tests, live Open-Meteo network + in-memory wishlist endpoints, mark `api` (CI skips)

## DynamoDB schema

### Cache table: `${project_name}-cache`

PK: `city_id` (String, pay-per-request)

Each item: `{city_id, geo:{name,country,lat,lon,timezone}, aqi_daily:[{date,
aqi_max, aqi_avg, dominant_pollen, dominant_pollen_value, has_pollen,
allergy_index, aqi_label, aqi_color}], hit_count, last_refresh}`

### Wishlist table: `${project_name}-wishlist` (Phase 5)

PK: `city_name` (String, pay-per-request)

Each item: `{city_name, request_count, first_requested, last_requested}`

- `request_count` — atomic increment via `if_not_exists(request_count, :zero) + :inc`
- `first_requested` / `last_requested` — ISO 8601 timestamps (first set only once)
- Leaderboard: `Scan` + Python sort by `request_count` descending

## Infra notes (Terraform)

- State: S3 bucket with native lockfile (Terraform 1.10+), no DynamoDB lock table
- Lambda: container image from ECR, 512MB, 30s timeout, `kms_key_arn = ""` (AWS-managed default)
- API Gateway: HTTP API (cheaper than REST), `ANY /api/{proxy+}`, auto-deployed `$default` stage
- CloudFront: S3 origin (private, OAC) for static, APIGW origin for `/api/*` (no cache), `PriceClass_100` (EU + NA)
- CloudFront invalidation: distribution ID read from `terraform output` at deploy time (not a static GitHub variable)
- IAM deploy role: created manually in AWS console (OIDC trust + permissions), referenced as data source
- Lambda role + policies: managed by Terraform (CloudWatch, DynamoDB, KMS decrypt)
- `DDB_TABLE_NAME` env var injected into Lambda via Terraform
- `WISHLIST_TABLE_NAME` env var injected into Lambda via Terraform (Phase 5)
- Externally-managed resources (created once, referenced as data sources): ECR repo, IAM deploy role, S3 state bucket

## API endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check |
| GET | `/api/cities` | List known cities |
| GET | `/api/aqi?city={slug}` | 5-day AQI + allergy forecast |
| POST | `/api/wishlist` | Add a city request (body: `{"city": "..."}`, max 50 chars) |
| GET | `/api/wishlist` | Top 10 requested cities (leaderboard) |

## Reference documents

- `docs/PROJECT_CHARTER.md` — original spec, formula definitions, full phase list
- `docs/STATUS.md` — phase tracker + verification results + next todos
- `docs/SETUP_AWS_RESOURCES.md` — manual AWS setup steps before first deploy
- `CLAUDE.md` — AI assistant conventions (no React/Vite, verification commands)
