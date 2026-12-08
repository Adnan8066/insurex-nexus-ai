"""Create or reuse a cached Python virtual environment for Jenkins.

Usage:
    python scripts/ci_venv.py VENV_DIR REQUIREMENTS [REQUIREMENTS ...] [--extra PACKAGE ...]

The environment lives outside the workspace, so it survives `deleteDir()` between builds.
Packages are installed only when the requirement files (or the extra packages) change, so a
build does not reinstall torch, LightGBM and the rest every time. A broken environment (for
example one left half-built by an aborted build) is deleted and rebuilt.
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    args = sys.argv[1:]
    extras = []
    if '--extra' in args:
        index = args.index('--extra')
        args, extras = args[:index], args[index + 1:]
    if len(args) < 2:
        print(__doc__)
        return 2
    venv = Path(args[0])
    requirements = [Path(path) for path in args[1:]]

    digest = hashlib.sha256()
    digest.update(sys.version.encode())
    for path in requirements:
        digest.update(path.read_bytes())
    for package in extras:
        digest.update(package.encode())
    wanted = digest.hexdigest()

    python = venv / 'Scripts' / 'python.exe'
    if not python.exists():
        python = venv / 'bin' / 'python'
    stamp = venv / 'requirements.sha256'

    healthy = python.exists() and subprocess.run([str(python), '-c', 'import encodings, pip']).returncode == 0
    if healthy and stamp.exists() and stamp.read_text().strip() == wanted:
        print(f'Reusing cached environment {venv} (requirements unchanged).')
        return 0

    if not healthy and venv.exists():
        print(f'Rebuilding broken environment {venv}.')
        shutil.rmtree(venv, ignore_errors=True)
    if not venv.exists():
        subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True)
        python = venv / 'Scripts' / 'python.exe'
        if not python.exists():
            python = venv / 'bin' / 'python'

    stamp.unlink(missing_ok=True)
    subprocess.run([str(python), '-m', 'pip', 'install', '--upgrade', 'pip'], check=True)
    command = [str(python), '-m', 'pip', 'install']
    for path in requirements:
        command += ['-r', str(path)]
    command += extras
    # On this Windows agent, pip sometimes crashes partway through a large install (a libzmq
    # "Bad file descriptor" abort). pip skips what is already installed, so retrying finishes it.
    for attempt in range(1, 4):
        result = subprocess.run(command)
        if result.returncode == 0:
            break
        print(f'pip install attempt {attempt} did not finish (exit {result.returncode}); retrying.')
    else:
        print('pip install failed after 3 attempts.')
        return 1
    stamp.write_text(wanted)
    print(f'Installed requirements into {venv}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
