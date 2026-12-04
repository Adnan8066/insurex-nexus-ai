#!/usr/bin/env python3
"""Helpers for building and promoting immutable InsureX release artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

RENDER_API = "https://api.render.com/v1"
TERMINAL_FAILURES = {"build_failed", "update_failed", "pre_deploy_failed", "canceled"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render_request(method: str, path: str, payload: dict | None = None):
    token = os.environ.get("RENDER_API_TOKEN")
    if not token:
        raise RuntimeError("RENDER_API_TOKEN is not set")
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f"{RENDER_API}{path}",
        data=data,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Render API returned HTTP {error.code}: {detail[:500]}") from error


def list_deploys(service_id: str) -> list[dict]:
    rows = render_request("GET", f"/services/{service_id}/deploys?limit=100")
    deploys = [row.get("deploy", row) for row in rows]
    return sorted(deploys, key=lambda item: item.get("createdAt", ""), reverse=True)


def wait_for_deploy(service_id: str, deploy_id: str, timeout_seconds: int = 1800) -> dict:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        deploy = render_request("GET", f"/services/{service_id}/deploys/{deploy_id}")
        status = deploy.get("status")
        print(f"Render deploy {deploy_id}: {status}", flush=True)
        if status == "live":
            return deploy
        if status in TERMINAL_FAILURES:
            raise RuntimeError(f"Render deployment {deploy_id} ended with status {status}")
        time.sleep(10)
    raise TimeoutError(f"Render deployment {deploy_id} did not finish within {timeout_seconds} seconds")


def build_image(args: argparse.Namespace) -> None:
    username = os.environ.get("GHCR_USERNAME")
    token = os.environ.get("GHCR_TOKEN")
    if not username or not token:
        raise RuntimeError("GHCR_USERNAME and GHCR_TOKEN are required")
    commit = os.environ.get("GIT_COMMIT", "unknown")[:12]
    build_number = os.environ.get("BUILD_NUMBER", "local")
    tag = f"{build_number}-{commit}"
    image = args.image.lower()
    bundle_path = Path(args.bundle)
    checksum_path = bundle_path.with_suffix(bundle_path.suffix + ".sha256")
    expected_checksum = checksum_path.read_text(encoding="ascii").split()[0]
    digest = sha256(bundle_path)
    if digest != expected_checksum:
        raise RuntimeError("Release ZIP checksum does not match its SHA-256 sidecar")

    with tempfile.TemporaryDirectory(prefix="insurex-image-") as temporary:
        context = Path(temporary)
        with zipfile.ZipFile(bundle_path) as archive:
            for member in archive.infolist():
                member_path = Path(member.filename)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise RuntimeError("Release ZIP contains an unsafe path")
            archive.extractall(context)
        if not (context / "Dockerfile").is_file() or not (context / "release-manifest.json").is_file():
            raise RuntimeError("Release bundle is missing its Dockerfile or manifest")
        manifest = json.loads((context / "release-manifest.json").read_text(encoding="utf-8"))
        for relative_path, expected_hash in manifest.get("files", {}).items():
            packaged_file = context / relative_path
            if not packaged_file.is_file() or sha256(packaged_file) != expected_hash:
                raise RuntimeError(f"Release manifest hash check failed for {relative_path}")

        try:
            subprocess.run(["docker", "login", "ghcr.io", "--username", username, "--password-stdin"],
                           input=token, text=True, check=True, stdout=subprocess.DEVNULL)
            subprocess.run([
                "docker", "buildx", "build", "--platform", "linux/amd64", "--push",
                "--tag", f"{image}:{tag}", "--tag", f"{image}:bootstrap", str(context),
            ], check=True)
            result = subprocess.run(
                ["docker", "buildx", "imagetools", "inspect", f"{image}:{tag}"],
                check=True, text=True, capture_output=True,
            )
            digest_match = re.search(r"(?m)^Digest:\s*(sha256:[0-9a-f]{64})\s*$", result.stdout)
            if not digest_match:
                raise RuntimeError("Could not read the pushed image digest from Docker Buildx")
            digest_url = f"{image}@{digest_match.group(1)}"
            Path(args.output).write_text(digest_url + "\n", encoding="utf-8")
            print(f"Published immutable image: {digest_url}")
        finally:
            subprocess.run(["docker", "logout", "ghcr.io"], check=False, stdout=subprocess.DEVNULL)


def deploy_render(args: argparse.Namespace) -> None:
    deploys = list_deploys(args.service_id)
    previous_deploy = next((d for d in deploys if d.get("status") == "live"), None)
    previous = previous_deploy.get("id") if previous_deploy else None
    state_path = Path(args.state)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    state[args.name] = {
        "service_id": args.service_id,
        "previous_deploy_id": previous,
        "previous_image": ((previous_deploy or {}).get("image") or {}).get("sha"),
        "image_url": args.image_url,
    }

    created = render_request("POST", f"/services/{args.service_id}/deploys", {"imageUrl": args.image_url})
    state[args.name]["deploy_id"] = created["id"]
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    print(f"Triggered {args.name} Render deploy {created['id']} using {args.image_url}")
    wait_for_deploy(args.service_id, created["id"])
    state[args.name]["status"] = "live"
    state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def rollback_render(args: argparse.Namespace) -> None:
    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    target = state.get(args.name, {})
    previous = target.get("previous_deploy_id")
    if not previous:
        print(f"No previous live Render deploy recorded for {args.name}; cannot roll back.", file=sys.stderr)
        return
    response = render_request("POST", f"/services/{target['service_id']}/rollback", {"deployId": previous})
    print(f"Triggered Render rollback for {args.name} to {previous}: {response.get('id', 'accepted')}")
    rollback_id = response.get("id")
    if rollback_id:
        wait_for_deploy(target["service_id"], rollback_id)


def main() -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    image = commands.add_parser("build-image")
    image.add_argument("--bundle", required=True)
    image.add_argument("--image", required=True)
    image.add_argument("--output", required=True)
    image.set_defaults(func=build_image)
    deploy = commands.add_parser("deploy-render")
    deploy.add_argument("--name", choices=("staging", "production"), required=True)
    deploy.add_argument("--service-id", required=True)
    deploy.add_argument("--image-url", required=True)
    deploy.add_argument("--state", required=True)
    deploy.set_defaults(func=deploy_render)
    rollback = commands.add_parser("rollback-render")
    rollback.add_argument("--name", choices=("staging", "production"), required=True)
    rollback.add_argument("--state", required=True)
    rollback.set_defaults(func=rollback_render)
    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as error:
        print(f"CD pipeline error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
