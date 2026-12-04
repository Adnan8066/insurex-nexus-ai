#!/usr/bin/env python3
"""Run a short post-release stability window before marking a deployment complete."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request


def get(url: str, bypass: str | None = None) -> tuple[int, bytes]:
    headers = {"x-vercel-protection-bypass": bypass} if bypass else {}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, response.read()


def main() -> int:
    if len(sys.argv) != 3:
        print("Usage: monitor_release.py <api-base-url> <frontend-url>", file=sys.stderr)
        return 2
    api_base = sys.argv[1].rstrip("/")
    frontend_url = sys.argv[2].rstrip("/") + "/"
    bypass = os.environ.get("VERCEL_BYPASS_SECRET")
    health_url = api_base.rsplit("/api/v1", 1)[0] + "/api/health/ready/"
    for check_number in range(1, 6):
        status, body = get(health_url)
        health = json.loads(body)
        if status != 200 or health.get("status") != "ok" or health.get("database") != "ok":
            raise RuntimeError("Post-deploy API or database monitoring check failed")
        status, page = get(frontend_url, bypass)
        if status != 200 or b"<html" not in page.lower():
            raise RuntimeError("Post-deploy frontend monitoring check failed")
        print(f"Production stability check {check_number}/5 passed")
        if check_number < 5:
            time.sleep(60)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Post-deploy monitoring failed: {error}", file=sys.stderr)
        raise SystemExit(1)
