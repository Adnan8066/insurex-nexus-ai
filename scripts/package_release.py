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

    artifact_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="insurex-release-") as temporary:
        staging = Path(temporary) / "package"
        staging.mkdir()

        # git archive starts from committed files, so Jenkins workspace leftovers are excluded.
        archive = subprocess.Popen(
            ["git", "archive", "--format=tar", "HEAD", "backend/django_backend", "backend/ml"],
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

        # Include the models produced by this pipeline run, not stale workspace reports.
        package_models = staging / "backend" / "ml" / "models"
        package_models.mkdir(parents=True, exist_ok=True)
        for model in sorted(models_dir.glob("*.joblib")):
            shutil.copy2(model, package_models / model.name)
        shutil.copy2(python_environment, package_models / python_environment.name)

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
                "python_requirements": "backend/django_backend/requirements.txt",
                "python_environment": "backend/ml/models/python_environment.txt",
                "frontend_lockfile": "frontend/package-lock.json",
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

    print(f"Release artifact: {artifact_path}")
    print(f"Git commit: {commit}")
    print(f"Version: {version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
