# Project Charter — Bt AirQualityIndex (v1.3)

A minimal, cloud-native web application that displays an easy-to-understand air
quality and allergy index for a selected city. Built as a Cloud Development and
DevOps course project demonstrating modern software engineering, Infrastructure
as Code, automated deployment, testing, and cloud architecture.

## Target cities

- **Bremen, Germany** — full AQI + pollen coverage.
- **Addis Ababa, Ethiopia** — AQI only (pollen data unavailable for the region;
  the UI degrades gracefully).

## Architecture

```
Browser (vanilla JS)
   |
   +- static files --> S3 --> CloudFront
   |
   +- /api/aqi, /api/cities, /api/health
   |      --> API Gateway (HTTP) --> Lambda (FastAPI)
   |                                   |
   |           Open-Meteo API <--------+
   |                                   +--> DynamoDB (cache + hit counter)
   |
   +- /api/wishlist (POST + GET)
          --> API Gateway (HTTP) --> Lambda (FastAPI)
                                      +--> DynamoDB (wishlist + leaderboard)
```

- **Frontend:** static HTML/CSS/JS, no framework, no build step. Served from S3.
- **Backend:** Python FastAPI packaged as an AWS Lambda function.
- **Data source:** Open-Meteo Air Quality API (free, no key). Hourly European
  AQI + six pollen types. Geocoding via Open-Meteo Geocoding API.
- **Cache:** DynamoDB. One refresh per city per 24 h; cached record otherwise.
- **Wishlist:** DynamoDB (Phase 5). Visitors request cities; most-requested form a leaderboard that feeds the onboarding stretch goal.
- **Infra:** Terraform (S3, Lambda, API Gateway HTTP API, DynamoDB x2, CloudFront, IAM).
- **CI/CD:** GitHub Actions — CI on PR (lint + pytest + Docker build), deploy on
  merge to `main` (Terraform apply + Lambda update + S3 sync + CloudFront invalidation).

## Allergy index definition (degrade-aware)

The index is a single 0–100 number per day.

- **When pollen is available** (e.g. Bremen):
  `allergy_index = round(0.6 * aqi + 0.4 * pollen_score)` where
  `pollen_score = min(100, dominant_pollen_value / 50 * 100)`.
  Dominant pollen = the pollen type with the highest daily max concentration.
- **When pollen is unavailable** (e.g. Addis Ababa):
  `allergy_index = aqi`. The UI shows a visible "Pollen data not available in
  this region" note.

### Color bands (European AQI scale)

| Range | Label (AQI) | Label (Allergy) | Color |
|-------|-------------|-----------------|-------|
| 0–20 | Good | Low | green |
| 20–40 | Fair | Moderate | yellow |
| 40–60 | Moderate | High | orange |
| 60–80 | Poor | Very High | red |
| 80–100 | Very Poor | Extreme | dark red |

## Data flow

1. Fetch hourly data: `past_days=2`, `forecast_days=3` (5-day window).
2. Aggregate hourly → daily:
   - `aqi_max`, `aqi_avg` per day (non-null values only).
   - Per-pollen daily max; `dominant_pollen` = type with highest daily max.
   - `has_pollen` = any non-null pollen value that day.
3. Compute `allergy_index` per day (see above).
4. Return 5 daily summaries to the frontend.

## DynamoDB schema (defined in Terraform)

### Cache table: `${project_name}-cache`

- PK: `city_id` (String, e.g. `bremen`)
- `geo`: `{lat, lon, name, country, timezone}`
- `aqi_daily`: list of `{date, aqi_max, aqi_avg, dominant_pollen,
  dominant_pollen_value, has_pollen, allergy_index}` (5 entries)
- `hit_count`: Number
- `last_refresh`: ISO 8601 timestamp

Cache rule: serve cached record if `last_refresh` < 24 h; else refresh from
Open-Meteo, write back, increment `hit_count`.

### Wishlist table: `${project_name}-wishlist` (Phase 5)

- PK: `city_name` (String, normalized visitor input, max 50 chars)
- `request_count`: Number (atomic increment)
- `first_requested` / `last_requested`: ISO 8601 timestamps

## Repo structure

```
frontend/        index.html, style.css, app.js   (vanilla, no build)
backend/         FastAPI app, services, storage + wishlist interface
tests/           pytest unit + API tests (34 offline, 10 live-network)
terraform/       AWS IaC (S3, Lambda, API Gateway, DynamoDB x2, CloudFront, IAM)
.github/workflows/  ci.yml, deploy.yml, destroy.yml
docker/          Dockerfile (dev) + Dockerfile.lambda (prod)
docs/            architecture, project charter, AWS setup guide, status
```

## Phases

- **Phase 1:** backend aggregation (TDD) + FastAPI endpoint + vanilla frontend.
- **Phase 2:** pytest suite, Dockerfile/compose, GitHub Actions CI.
- **Phase 3:** Terraform (S3 + Lambda + API Gateway + DynamoDB + CloudFront), deploy + destroy workflows.
- **Phase 4:** wire Lambda to DynamoDB cache + hit counter.
- **Phase 4b:** deploy pipeline hardening (dynamic CloudFront ID, orphan reconciliation, KMS cleanup).
- **Phase 5:** city wishlist + leaderboard (DynamoDB, 2 endpoints, frontend).
- **Stretch:** semi-automated city onboarding — see `docs/STATUS.md` for detailed plan.

## Division of labor

- **Bolt workspace (drafted here):** Python logic + tests (pytest runs here),
  frontend/TF/Actions/Docker file authoring, Open-Meteo data validation.
- **Local machine (you run):** Docker local runs, `terraform apply`, AWS deploy,
  git push, GitHub Actions.
