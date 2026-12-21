"""Resolve GitHub credentials from the process environment or project .env."""
import os
from pathlib import Path


def load_github_token(ai_service_root: Path) -> str | None:
    token = os.getenv("GITHUB_TOKEN")
    if token and token.strip():
        return token.strip()
    env_file = ai_service_root.parent.parent / ".env"
    if not env_file.is_file():
        return None
    for line in env_file.read_text(encoding="utf-8-sig").splitlines():
        key, separator, value = line.partition("=")
        if separator and key.strip() == "GITHUB_TOKEN":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
                value = value[1:-1]
            return value or None
    return None
