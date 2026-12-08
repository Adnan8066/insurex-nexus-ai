#!/usr/bin/env python3
"""Assemble a clean, versioned release bundle from the checked-out commit."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


def git(*args: str, cwd: Path) -> str:
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    artifact_dir = repo / "release-artifacts"
    frontend_dist = repo / "frontend" / "dist"
    models_dir = repo / "backend" / "ml" / "models"
    python_environment = models_dir / "python_environment.txt"

    if not frontend_dist.is_dir():
        raise SystemExit("Frontend build is missing: run npm run build first")
    if not python_environment.is_file():
        raise SystemExit("Python environment record is missing: run the backend dependency stage first")

    commit = git("rev-parse", "HEAD", cwd=repo)
    version = git("describe", "--tags", "--always", "--dirty", cwd=repo)
    build_number = os.environ.get("BUILD_NUMBER", "local")
    build_url = os.environ.get("BUILD_URL")
    artifact_name = f"insurex-nexus-ai-{build_number}-{commit[:12]}.zip"
    node_version = subprocess.check_output(["node", "--version"], cwd=repo, text=True).strip()
    # On Windows npm is npm.cmd, which CreateProcess does not find by the bare name "npm".
    npm = shutil.which("npm") or "npm"
    npm_version = subprocess.check_output([npm, "--version"], cwd=repo, text=True).strip()

    artifact_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="insurex-release-") as temporary:
        staging = Path(temporary) / "package"
        staging.mkdir()

        # git archive starts from committed files, so Jenkins workspace leftovers are excluded.
        archive = subprocess.Popen(
            ["git", "archive", "--format=tar", "HEAD", "backend/django_backend", "backend/ml/models", "backend/rl"],
            cwd=repo,
            stdout=subprocess.PIPE,
        )
        try:
            with tarfile.open(fileobj=archive.stdout, mode="r|*") as tar:
                tar.extractall(staging, filter="data")
        finally:
            archive.stdout.close()
        if archive.wait() != 0:
            raise SystemExit("Could not export committed backend source with git archive")

        frontend_package = staging / "frontend"
        frontend_package.mkdir(parents=True, exist_ok=True)
        shutil.copytree(frontend_dist, frontend_package / "dist")
        shutil.copy2(repo / "frontend" / "package.json", frontend_package / "package.json")
        shutil.copy2(repo / "frontend" / "package-lock.json", frontend_package / "package-lock.json")

        # Package Vercel's static Build Output API directly from this build's dist directory.
        vercel_static = frontend_package / ".vercel" / "output" / "static"
        shutil.copytree(frontend_dist, vercel_static)
        (vercel_static.parent / "config.json").write_text(
            json.dumps({"version": 3, "routes": [
                {"handle": "filesystem"},
                {"src": "/(.*)", "dest": "/index.html"},
            ]}, indent=2) + "\n",
            encoding="utf-8",
        )
        shutil.copy2(repo / "deploy" / "Dockerfile", staging / "Dockerfile")
        shutil.copy2(repo / "deploy" / "entrypoint.sh", staging / "entrypoint.sh")

        # Include the models produced by this pipeline run, not stale workspace reports.
        package_models = staging / "backend" / "ml" / "models"
        package_models.mkdir(parents=True, exist_ok=True)
        for model in sorted(models_dir.glob("*.joblib")):
            shutil.copy2(model, package_models / model.name)
        generated_reports = (
            "python_environment.txt",
            "training_report.json",
            "data_validation.json",
            "data_drift_report.json",
            "fraud_explainability.json",
            "lumora_fraud_report.json",
            "lumora_repair_cost_report.json",
            "model_quality_gate.json",
            "mlops_manifest.json",
            "fraud_oracle_evaluation.png",
        )
        for name in generated_reports:
            generated = models_dir / name
            if generated.is_file():
                shutil.copy2(generated, package_models / name)
        if not (package_models / python_environment.name).is_file():
            raise SystemExit("Python dependency record was not copied into the release bundle")

        files = {
            path.relative_to(staging).as_posix(): sha256(path)
            for path in sorted(staging.rglob("*"))
            if path.is_file()
        }
        manifest = {
            "name": "insurex-nexus-ai",
            "version": version,
            "build_number": build_number,
            "git_commit": commit,
            "build_url": build_url,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "dependencies": {
                "python_version": sys.version.split()[0],
                "node_version": node_version,
                "npm_version": npm_version,
                "vercel_cli_version": os.environ.get("VERCEL_CLI"),
                "container_base_image": "python:3.12-slim-bookworm (linux/amd64)",
                "python_requirements": "backend/django_backend/requirements.txt",
                "python_environment": "backend/ml/models/python_environment.txt",
                "frontend_lockfile": "frontend/package-lock.json",
                "dockerfile": "Dockerfile",
            },
            "files": files,
        }
        (staging / "release-manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )

        artifact_path = artifact_dir / artifact_name
        with zipfile.ZipFile(artifact_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(staging).as_posix())

        (artifact_path.with_suffix(artifact_path.suffix + ".sha256")).write_text(
            f"{sha256(artifact_path)}  {artifact_path.name}\n", encoding="ascii"
        )

    print(f"Release artifact: {artifact_path}")
    print(f"SHA-256: {sha256(artifact_path)}")
    print(f"Git commit: {commit}")
    print(f"Version: {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
