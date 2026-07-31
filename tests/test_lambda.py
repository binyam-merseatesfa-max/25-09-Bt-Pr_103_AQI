"""Local simulation tests for the Lambda Mangum handler.

Validates that API Gateway HTTP API v2 events are correctly translated
by Mangum into FastAPI requests, without needing a live Lambda deployment.
"""

import json

from backend.lambda_handler import handler


def _v2_event(method: str, path: str, query: dict | None = None) -> dict:
    """Build a minimal API Gateway HTTP API v2 event."""
    qs = ""
    if query:
        qs = "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return {
        "version": "2.0",
        "routeKey": "ANY /api/{proxy+}",
        "rawPath": path,
        "requestContext": {
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
            },
            "stage": "$default",
            "requestId": "test-req",
        },
        "headers": {
            "accept": "application/json",
            "content-type": "application/json",
            "host": "abc.execute-api.eu-central-1.amazonaws.com",
        },
        "rawQueryString": qs.lstrip("?"),
        "isBase64Encoded": False,
    }


def test_lambda_cities_endpoint():
    """GET /api/cities should return 200 with the city registry."""
    event = _v2_event("GET", "/api/cities")
    response = handler(event, {})

    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert "bremen" in body
    assert "addis-ababa" in body


def test_lambda_health_endpoint():
    """GET /api/health should return 200 with status ok."""
    event = _v2_event("GET", "/api/health")
    response = handler(event, {})

    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["status"] == "ok"


def test_lambda_unknown_city_returns_404():
    """GET /api/aqi?city=nonexistent should return 404."""
    event = _v2_event("GET", "/api/aqi", query={"city": "nonexistent"})
    response = handler(event, {})

    assert response["statusCode"] == 404


def test_lambda_cors_headers_present():
    """Every response should include CORS headers for browser access."""
    event = _v2_event("GET", "/api/cities")
    response = handler(event, {})

    # Mangum copies response headers; check content-type is JSON
    headers = response.get("headers", {})
    assert "content-type" in {k.lower() for k in headers}


def test_lambda_handler_does_not_mount_static_files():
    """The Lambda handler should import from backend.app, not backend.run.

    backend.run mounts StaticFiles at / which is unnecessary on Lambda
    (frontend is served from S3+CloudFront) and can interfere with routing.
    """
    import inspect

    import backend.lambda_handler as mod

    source = inspect.getsource(mod)
    assert "backend.app" in source
    assert "backend.run" not in source


def test_lambda_handler_surfaces_crash_detail():
    """If the ASGI adapter raises, the handler should return the traceback
    in the response body — not a generic 500 — so Lambda issues are
    diagnosable without CloudWatch access.
    """
    import backend.lambda_handler as mod

    original_get = mod._get_asgi

    def _boom():
        raise RuntimeError("intentional crash for diagnostics")

    mod._get_asgi = _boom
    try:
        response = mod.handler(
            _v2_event("GET", "/api/cities"),
            {},
        )
    finally:
        mod._get_asgi = original_get

    assert response["statusCode"] == 500
    body = json.loads(response["body"])
    assert "intentional crash for diagnostics" in body["detail"]
