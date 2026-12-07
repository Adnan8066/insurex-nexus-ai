#!/usr/bin/env python3
"""Read-only API and frontend smoke checks for staging and production."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request


def request(url: str, *, method: str = "GET", payload: dict | None = None, token: str | None = None,
            bypass: str | None = None, origin: str | None = None):
    headers = {"Accept": "application/json, text/html", "User-Agent": "InsureX-Jenkins-Smoke/1.0"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if bypass:
        headers["x-vercel-protection-bypass"] = bypass
    if origin:
        headers["Origin"] = origin
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as response:
        if origin and response.headers.get("Access-Control-Allow-Origin") != origin:
            raise RuntimeError("API CORS configuration rejected the deployed frontend origin")
        return response.status, response.read()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: post_deploy_smoke.py <api-base-url> <frontend-url>", file=sys.stderr)
        return 2
    api_base = sys.argv[1].rstrip("/")
    frontend_url = sys.argv[2].rstrip("/") + "/"
    frontend_origin = os.environ.get("SMOKE_ORIGIN", frontend_url.rstrip("/"))
    bypass = os.environ.get("VERCEL_BYPASS_SECRET")

    last_error = None
    deadline = time.monotonic() + 1200
    while time.monotonic() < deadline:
        try:
            status, body = request(api_base.rsplit("/api/v1", 1)[0] + "/api/health/ready/")
            result = json.loads(body)
            require(status == 200 and result.get("status") == "ok" and result.get("database") == "ok",
                    "API readiness or database connectivity check failed")
            break
        except (OSError, RuntimeError, ValueError) as error:
            last_error = error
            time.sleep(10)
    else:
        raise RuntimeError(f"API readiness check timed out: {last_error}")
    print("API and database readiness: OK")

    request(api_base.rsplit("/api/v1", 1)[0] + "/api/health/ready/", origin=frontend_origin)
    print("Frontend origin CORS: OK")

    status, _ = request(api_base + "/schema/")
    require(status == 200, "OpenAPI schema endpoint did not return HTTP 200")
    print("OpenAPI endpoint: OK")

    status, html = request(frontend_url, bypass=bypass)
    require(status == 200 and b"<html" in html.lower(), "Frontend root did not return an HTML page")
    print("Frontend root: OK")

    email = os.environ.get("SMOKE_EMAIL")
    password = os.environ.get("SMOKE_PASSWORD")
    require(bool(email and password), "SMOKE_EMAIL and SMOKE_PASSWORD must be configured in Jenkins")
    status, body = request(api_base + "/auth/login/", method="POST", payload={"email": email, "password": password})
    auth = json.loads(body)
    access_token = auth.get("data", {}).get("access")
    require(status == 200 and access_token, "Smoke account could not authenticate")
    status, _ = request(api_base + "/claims/", token=access_token)
    require(status == 200, "Authenticated claims API request failed")
    print("Authentication and read-only claims API flow: OK")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except urllib.error.HTTPError as error:
        print(f"Smoke check returned HTTP {error.code} from {error.url}", file=sys.stderr)
        raise SystemExit(1)
    except Exception as error:
        print(f"Smoke check failed: {error}", file=sys.stderr)
        raise SystemExit(1)
