"""Model endpoint settings, read from the environment or a gitignored .env in the repo root.

Set ANTHROPIC_BASE_URL (any Anthropic-compatible endpoint; omit for the Anthropic API) and
ANTHROPIC_AUTH_TOKEN or ANTHROPIC_API_KEY. Example .env:
  ANTHROPIC_BASE_URL=https://api.example.com
  ANTHROPIC_AUTH_TOKEN=...
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")


def endpoint_env() -> dict[str, str]:
    """The endpoint variables that are set, environment taking precedence over .env."""
    found: dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in KEYS:
                found[key.strip()] = value.strip().strip("\"'")
    found |= {k: os.environ[k] for k in KEYS if os.environ.get(k)}
    if not (found.get("ANTHROPIC_AUTH_TOKEN") or found.get("ANTHROPIC_API_KEY")):
        raise RuntimeError("set ANTHROPIC_AUTH_TOKEN or ANTHROPIC_API_KEY (env or .env)")
    return found
