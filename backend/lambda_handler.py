"""AWS Lambda entrypoint — wraps the FastAPI app via Mangum.

API Gateway HTTP API sends events to this handler; Mangum translates
the ASGI app interface to the Lambda event/response format.
"""

from __future__ import annotations

import json
import logging
import traceback

logger = logging.getLogger()
logger.setLevel(logging.INFO)

_asgi = None


def _get_asgi():
    """Lazily build the Mangum adapter on first invocation.

    Importing FastAPI/boto3/Mangum at module load time can fail in the
    Lambda runtime (missing deps, import errors). Deferring to the first
    call lets us catch and surface those errors instead of getting a
    silent "Internal Server Error" from API Gateway.
    """
    global _asgi
    if _asgi is None:
        from mangum import Mangum

        from backend.app import app

        _asgi = Mangum(app, lifespan="off")
    return _asgi


def handler(event: dict, context):
    """Handle an API Gateway HTTP API v2 event via Mangum.

    Every exception — including import-time failures — is caught and
    returned as a JSON response with the full traceback so we can
    diagnose Lambda issues without CloudWatch access.
    """
    try:
        return _get_asgi()(event, context)
    except Exception:
        tb = traceback.format_exc()
        logger.error("Lambda handler crashed:\n%s", tb)
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"detail": tb}),
        }
