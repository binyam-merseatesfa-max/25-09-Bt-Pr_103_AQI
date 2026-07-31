# Bt AirQualityIndex

A cloud-native web app showing an easy-to-understand air quality and allergy
index for selected cities. Built as a Cloud Development and DevOps course project.

## Tech stack

- **Frontend:** vanilla HTML/CSS/JS (no framework, no build step)
- **Backend:** Python FastAPI, packaged as an AWS Lambda function
- **Data source:** [Open-Meteo](https://open-meteo.com/) Air Quality API (free, no key)
- **Cache:** DynamoDB (pay-per-request, 24-hour TTL)
- **City wishlist:** DynamoDB (Phase 5) — visitor-requested cities + leaderboard
- **Infra:** Terraform (S3, Lambda, API Gateway, DynamoDB, CloudFront, IAM)
- **CI/CD:** GitHub Actions (lint + tests on PR, deploy on merge to main)

## Cities

| City | AQI | Pollen |
|------|-----|--------|
| Bremen, Germany | yes | yes |
| Addis Ababa, Ethiopia | yes | no (graceful degradation) |

## Repo structure

```
frontend/          vanilla HTML/CSS/JS
backend/           FastAPI app, services, storage + wishlist interface
tests/             pytest unit + API tests
terraform/         AWS IaC
.github/workflows/ CI + deploy pipelines
docker/            Dockerfile + docker-compose for local dev
docs/              project charter, architecture, AWS setup guide, status
```

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m backend.run          # serves on http://localhost:8000
```

Or with Docker:

```bash
docker compose -f docker/docker-compose.yml up --build
```

## Tests

```bash
pytest -m 'not api' -q          # offline unit tests (CI runs these)
pytest -q                        # all tests incl. live API calls
ruff check backend/ tests/      # lint
```

## Deployment

See `docs/SETUP_AWS_RESOURCES.md` for the one-time AWS setup, then push to
`main` to trigger the deploy workflow.

## Documentation

- `docs/ARCHITECTURE.md` — single source of truth for architecture and design decisions
- `docs/PROJECT_CHARTER.md` — original spec, formula definitions, phase list
- `docs/SETUP_AWS_RESOURCES.md` — manual AWS resource creation guide
- `docs/STATUS.md` — current progress and next steps
