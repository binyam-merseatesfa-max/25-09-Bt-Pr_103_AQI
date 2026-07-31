# Project Status — Bt AirQualityIndex

**Last updated:** 2026-07-31

## Current state: fully deployed and working

The app is live end-to-end: CloudFront serves the frontend from S3 and proxies
API calls to Lambda via API Gateway. DynamoDB caches air-quality data with a
24-hour TTL. The deploy workflow runs on every push to `main` and has been
verified through multiple successful runs.

## Completed phases

### Phase 1 — Backend + Frontend
- Hourly-to-daily aggregation with degrade-aware allergy index (0.6*AQI + 0.4*pollen, falls back to AQI when pollen unavailable)
- AQI bands matching the European AQI color scale (Good / Fair / Moderate / Poor / Very Poor)
- FastAPI app with three endpoints: `/api/aqi?city=`, `/api/cities`, `/api/health`
- 24-hour in-memory cache with hit counter
- Two cities registered: Bremen (AQI + pollen) and Addis Ababa (AQI only, graceful degradation)
- Lambda handler via Mangum
- Vanilla JS frontend: city selector, circular index ring, 5-day SVG trend chart, per-day chips, pollen notice, cache badge
- Responsive design with Inter font

### Phase 2 — Testing + Docker + CI
- 10 offline unit tests (aggregation, bands, allergy index, edge cases) — all passing
- 6 API tests (live Open-Meteo, marked `api` so CI runs offline subset)
- Ruff lint — clean
- Dockerfile (local dev) + Dockerfile.lambda (AWS deployment) + docker-compose
- GitHub Actions CI: lint → offline tests → Docker build smoke test

### Phase 3 — Terraform + Deploy Pipeline
- Terraform stack: S3 frontend bucket, DynamoDB cache table, IAM roles (GitHub OIDC deploy role + Lambda execution role), Lambda function (container image), API Gateway HTTP API, CloudFront distribution with S3 origin + API proxy
- Remote state backend (S3 + native lockfile, Terraform 1.10+)
- GitHub Actions deploy workflow: OIDC auth → ECR push → orphan import → KMS cleanup → terraform apply → Lambda update → S3 sync → CloudFront invalidation → smoke test
- GitHub Actions destroy workflow: orphan import → terraform destroy (with auto-unlock retry)
- AWS setup guide (`docs/SETUP_AWS_RESOURCES.md`) covering the 4 manually-created resources

### Phase 4 — DynamoDB Cache
- `DynamoDBStorage` class implementing the `Storage` protocol (get / put / increment_hit) with recursive DynamoDB type serialization
- App auto-selects storage: DynamoDB when `DDB_TABLE_NAME` is set (Lambda), in-memory for local dev
- Atomic hit counter via `if_not_exists` + `UpdateItem` expression
- 6 offline tests using moto (mocked DynamoDB) — roundtrip, hit increment, None-value preservation, overwrite, missing-city
- The Terraform table (`bt-aqi-cache`), Lambda IAM permissions, and `DDB_TABLE_NAME` env var are already in place from Phase 3

### Phase 5 — City Wishlist + Leaderboard
- `DynamoDBWishlist` class with the same dual-mode pattern as the cache: in-memory for local dev, DynamoDB for prod (selected via `WISHLIST_TABLE_NAME` env var)
- Atomic request counter via `UpdateItem` + `if_not_exists` — first request creates the item, subsequent requests increment
- `normalize_city()` trims, collapses internal whitespace, and enforces a 50-character cap on visitor free-text input
- Two new endpoints: `POST /api/wishlist` (add a city request) and `GET /api/wishlist` (top 10 leaderboard)
- New DynamoDB table (`bt-aqi-wishlist`, PK = `city_name`) provisioned in Terraform with IAM permissions added to the Lambda role
- Frontend: "Suggest a city" input (placeholder "City, Country", 50-char limit) + "Top requested cities" leaderboard with ranked bars, count badges, and gold/silver/bronze styling for the top 3
- 13 new offline tests (4 normalization, 4 in-memory, 4 moto-mocked DynamoDB, 4 API endpoint tests)
- The wishlist leaderboard IS the onboarding queue for the stretch goal

### Phase 4b — Deploy pipeline hardening (2026-07-30)
- CloudFront distribution ID and domain now read dynamically from `terraform output` after apply — no static GitHub variable to keep in sync (prevents `NoSuchDistribution` after destroy/reapply cycles)
- CloudFront orphan import added to both deploy and destroy workflows — distributions matching the project comment are auto-imported into Terraform state before apply, preventing duplicate distributions
- Stale customer-managed KMS key cleared; Lambda uses AWS-managed encryption. Deploy workflow includes guard steps (cancel key deletion, enable key, clear from Lambda) and Terraform sets `kms_key_arn = ""` to keep it cleared

## Verification
- `ruff check backend/ tests/` — all checks passed
- `pytest -m 'not api'` — 34 passed, 10 deselected (was 16 before Phase 5)
- Docker build — verified via CI workflow
- Deploy workflow — verified end-to-end (Lambda, API Gateway, CloudFront, DynamoDB, smoke tests all pass)

## GitHub configuration

**Secrets:**
- `AWS_ROLE_TO_ASSUME` — IAM role ARN for OIDC deploy
- `ECR_REPOSITORY_URL` — ECR repo URI for Lambda image

**Variables:**
- `AWS_REGION` — e.g. `eu-central-1`
- `LAMBDA_FUNCTION_NAME` — defaults to `bt-aqi-api`
- `FRONTEND_BUCKET_NAME` — defaults to `bt-aqi-frontend`

> `CLOUDFRONT_DISTRIBUTION_ID` and `CLOUDFRONT_DOMAIN` are no longer needed —
> the workflow reads them from Terraform output dynamically.

## Next todos

### Stretch — Semi-automated city onboarding

**Goal:** Turn the wishlist leaderboard into new registered cities with minimal
manual effort. When a city gathers enough requests, an operator (or a script)
geocodes it offline and adds it to the registry — no runtime geocoding, no new
external API calls, no code changes to the running app.

**Current state:** The wishlist DynamoDB table is already collecting and
ranking visitor requests. The leaderboard (`GET /api/wishlist`) surfaces the
top entries. Nothing else is built yet.

**What needs to be done:**

1. **Geocoding lookup tool** — a standalone script (Python, run locally or in
   CI) that reads the top N wishlist entries via `GET /api/wishlist` or a
   direct DynamoDB Scan, then calls the Open-Meteo Geocoding API
   (`https://geocoding-api.open-meteo.com/v1/search?name=...`) to resolve
   each city name to `{latitude, longitude, timezone}`. Results are written
   to a JSON or CSV file for review — not directly into the cities registry.

2. **Review + add to registry** — an operator reviews the geocoded candidates
   (the API can return multiple matches for ambiguous names like "Springfield").
   The approved entry is added to `backend/cities.py` in the same format as
   the existing Bremen / Addis Ababa entries:

   ```python
   "paris": {
       "name": "Paris",
       "country": "France",
       "latitude": 48.8566,
       "longitude": 2.3522,
       "timezone": "Europe/Paris",
   },
   ```

3. **Deploy** — the next push to `main` triggers the deploy workflow, which
   rebuilds the Lambda container with the updated `cities.py` and deploys it.
   The new city appears in the frontend dropdown automatically.

4. **Wishlist cleanup (optional)** — after onboarding a city, remove or mark
   its entry in the wishlist table so it doesn't clutter the leaderboard.
   Could be a `status` attribute on the wishlist item (`onboarded`) or a
   simple delete.

**Key design decisions already in place:**
- No runtime geocoding — all coordinates are pre-resolved offline and
  hardcoded in `cities.py`. This keeps the Lambda fast, testable, and free
  of external geocoding dependencies.
- The wishlist table schema (`city_name`, `request_count`, `first_requested`,
  `last_requested`) already stores everything needed to prioritize
  onboarding.
- The `normalize_city()` function ensures consistent keys — the same
  normalized name that's in the wishlist should be used when searching the
  geocoding API.

**Not needed / out of scope:**
- No admin UI — the onboarding is a batch process, not an interactive feature.
- No automatic threshold trigger — an operator decides when a city has enough
  requests to justify adding it.
- No changes to the AQI flow, cache table, or frontend rendering — new cities
  work the same as existing ones once they're in the registry.
