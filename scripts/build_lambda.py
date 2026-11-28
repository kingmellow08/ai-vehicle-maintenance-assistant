#!/usr/bin/env python3
"""Build dist/lambda-tools.zip for the four tool Lambdas (python3.13, arm64). No emulation needed (ADR-0015):
pydantic's aarch64 wheels are downloaded with pip --platform; boto3 comes from the Lambda runtime.

Deterministic: fixed file order and timestamps, so the zip hash (Terraform source_code_hash) only changes when
the code or dependencies change.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist/lambda-tools.zip"
DEPS = ["pydantic>=2.9,<3"]
CODE = ["application/__init__.py", "application/models", "application/services", "application/tools"]
DATA = ["data/metadata/schedules"]
EPOCH = (2020, 1, 1, 0, 0, 0)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="avma-lambda-") as tmp:
        stage = Path(tmp)
        # uv venvs have no pip module; `uv pip` resolves wheels for another platform directly.
        uv = shutil.which("uv")
        if uv:
            cmd = [
                uv,
                "pip",
                "install",
                "--quiet",
                "--target",
                str(stage),
                "--python-platform",
                "aarch64-manylinux2014",
                "--python-version",
                "3.13",
                "--only-binary",
                ":all:",
                *DEPS,
            ]
        else:
            cmd = [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--quiet",
                "--no-cache-dir",
                "--target",
                str(stage),
                "--only-binary=:all:",
                "--platform",
                "manylinux2014_aarch64",
                "--implementation",
                "cp",
                "--python-version",
                "3.13",
                *DEPS,
            ]
        subprocess.run(cmd, check=True)
        for rel in CODE + DATA:
            src = ROOT / rel
            dst = stage / rel
            if src.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"), dirs_exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in stage.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
        with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
            for p in files:
                info = zipfile.ZipInfo(str(p.relative_to(stage)), EPOCH)
                info.external_attr = 0o644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, p.read_bytes())
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()[:16]
    print(f"built {OUT.relative_to(ROOT)}: {OUT.stat().st_size / 1e6:.1f} MB, {len(files)} files, sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
