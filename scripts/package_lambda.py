"""Build a Linux x86-64 Lambda archive from any development platform."""

import subprocess
import sys
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def package() -> None:
    dependencies = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "dependencies"
    ]
    with TemporaryDirectory() as directory:
        target = Path(directory)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--platform",
                "manylinux2014_x86_64",
                "--implementation",
                "cp",
                "--python-version",
                "3.12",
                "--only-binary=:all:",
                "--no-compile",
                "--target",
                directory,
                *dependencies,
            ],
            check=True,
        )
        with ZipFile(ROOT / "lambda.zip", "w", ZIP_DEFLATED) as bundle:
            for path in target.rglob("*"):
                if path.is_file():
                    bundle.write(path, path.relative_to(target))
            for path in (ROOT / "indiaok").rglob("*.py"):
                bundle.write(path, path.relative_to(ROOT))
            for name in ("companies.yaml", "titles.yaml"):
                bundle.write(ROOT / name, name)
            bundle.write(ROOT / "scripts/lambda_function.py", "lambda_function.py")
    print("Created lambda.zip for Python 3.12 (Linux x86-64)")


if __name__ == "__main__":
    package()
