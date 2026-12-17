"""The Lambda entry point answers an API Gateway HTTP API (payload v2) event."""

import json


def _http_api_event(path: str, method: str = "GET") -> dict:
    return {
        "version": "2.0",
        "routeKey": "ANY /api/{proxy+}",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": "example.execute-api.ap-southeast-2.amazonaws.com", "origin": "https://example.com"},
        "requestContext": {
            "accountId": "000000000000",
            "apiId": "example",
            "domainName": "example.execute-api.ap-southeast-2.amazonaws.com",
            "http": {"method": method, "path": path, "protocol": "HTTP/1.1", "sourceIp": "203.0.113.1", "userAgent": "pytest"},
            "requestId": "req-1",
            "routeKey": "ANY /api/{proxy+}",
            "stage": "$default",
            "time": "17/Dec/2026:06:00:00 +0000",
            "timeEpoch": 1797487200000,
        },
        "isBase64Encoded": False,
    }


def test_lambda_handler_serves_health(ddb):
    from app.main import create_app
    from mangum import Mangum

    handler = Mangum(create_app(), lifespan="off")
    res = handler(_http_api_event("/api/v1/health"), None)
    assert res["statusCode"] == 200
    assert json.loads(res["body"])["database"]["ok"] is True
