"""Build-independent smoke and full-suite check for an already built wheel."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path


def run(command: list[str], *, cwd: Path) -> None:
    print("+", subprocess.list2cmdline(command), flush=True)
    subprocess.run(command, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", required=True, type=Path)
    parser.add_argument("--venv-dir", required=True, type=Path)
    parser.add_argument("--repository", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()

    wheel = args.wheel.resolve(strict=True)
    repository = args.repository.resolve(strict=True)
    environment = args.venv_dir.resolve()
    if environment.exists():
        parser.error(f"verification environment already exists: {environment}")

    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    print(f"Wheel: {wheel.name}", flush=True)
    print(f"Wheel SHA-256: {digest}", flush=True)
    print(f"Build/runtime interpreter: {sys.version}", flush=True)

    venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    extras_specifier = f"{wheel}[dev,gateway,litellm]"
    run([str(python), "-m", "pip", "install", extras_specifier], cwd=environment)

    metadata_check = (
        "import importlib.metadata as m, pathlib, quotaweave, sys; "
        "root=pathlib.Path(sys.prefix).resolve(); "
        "module=pathlib.Path(quotaweave.__file__).resolve(); "
        "module.relative_to(root); "
        "d=m.distribution('quotaweave'); "
        "extras=set(d.metadata.get_all('Provides-Extra') or ()); "
        "assert {'dev','gateway','litellm'} <= extras, extras; "
        "print('Installed package:', d.version); "
        "print('Installed import:', module); "
        "print('Declared extras:', ', '.join(sorted(extras))); "
        "print('Python:', sys.version.split()[0]); "
        "[print(name + ':', m.version(name)) for name in "
        "('pytest','pytest-asyncio','ruff','httpx','litellm')]"
    )
    run([str(python), "-c", metadata_check], cwd=environment)
    run([str(python), "-m", "pip", "check"], cwd=environment)

    cli = environment / ("Scripts/quotaweave.exe" if os.name == "nt" else "bin/quotaweave")
    run([str(cli), "--help"], cwd=environment)
    run([str(python), str(repository / "examples/first_use.py")], cwd=environment)
    run([str(environment / ("Scripts/ruff.exe" if os.name == "nt" else "bin/ruff")),
         "check", str(repository)], cwd=environment)

    run(
        [
            str(python), "-m", "pytest", "-q", "-o", "pythonpath=",
            "--rootdir", str(repository), str(repository / "tests"),
            "--basetemp", str(environment / "pytest-basetemp"),
        ],
        cwd=environment,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
