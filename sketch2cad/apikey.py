"""The Anthropic API key: entered once in the app, stored in the local .env file (never in git)."""

from __future__ import annotations

import os
from pathlib import Path

import anthropic

ENV_VAR = "ANTHROPIC_API_KEY"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
PLACEHOLDER = "sk-ant-your-key-here"


def current() -> str | None:
    """The key the app will use, or None if no real key is configured."""
    key = os.environ.get(ENV_VAR, "").strip()
    return key if key and key != PLACEHOLDER else None


def masked(key: str) -> str:
    return f"sk-ant-…{key[-4:]}"


def check(key: str) -> str | None:
    """Return None if the key works, otherwise a short reason. Uses the free model list endpoint."""
    if not key.startswith("sk-ant-"):
        return "This does not look like an Anthropic API key (it should start with sk-ant-)."
    try:
        anthropic.Anthropic(api_key=key).models.list(limit=1)
    except anthropic.AuthenticationError:
        return "The API rejected this key. Check that it was copied completely and is still active."
    except anthropic.APIConnectionError:
        return "Could not reach the Anthropic API to check the key. Check your internet connection."
    except anthropic.APIStatusError as e:
        return f"The API returned an error while checking the key ({e.status_code})."
    return None


def _write_env(key: str | None) -> None:
    """Set or remove the key line in .env, keeping any other lines."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    lines = [ln for ln in lines if not ln.strip().startswith(f"{ENV_VAR}=")]
    if key:
        lines.append(f"{ENV_VAR}={key}")
    tmp = ENV_FILE.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    tmp.replace(ENV_FILE)


def save(key: str) -> None:
    _write_env(key)
    os.environ[ENV_VAR] = key


def remove() -> None:
    _write_env(None)
    os.environ.pop(ENV_VAR, None)
