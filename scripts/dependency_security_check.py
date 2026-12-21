"""Repeatable dependency advisory check for CI."""

from __future__ import annotations

import subprocess
import sys


def main() -> int:
    exit_code = 0
    for label, requirements_file in (
        ("base", "requirements.txt"),
        ("production", "requirements-prod.txt"),
    ):
        print(f"Auditing {label} dependencies: {requirements_file}")
        command = [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            requirements_file,
            "--progress-spinner",
            "off",
        ]
        result = subprocess.run(command, check=False)
        if result.returncode != 0:
            exit_code = result.returncode
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
