"""Thagi Report backend.

Settings come from environment variables. For local runs, a `.env` file in the project folder (or in
backend/) is read here first, so keys such as META_TOKEN can live in one file. A variable that is already
set in the environment always wins over the file.
"""
import os
from pathlib import Path


def _load_env_file() -> None:
    here = Path(__file__).resolve().parent
    for path in (here.parents[1] / ".env", here.parent / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and value and key not in os.environ:
                os.environ[key] = value


_load_env_file()
