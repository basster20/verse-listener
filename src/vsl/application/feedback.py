"""GitHub feedback destination, without inventing a repository or submission.

The repository is opt-in configuration (``LVX_GITHUB_REPOSITORY`` or
``feedback.json`` in the data directory; the pre-rename
``VSL_GITHUB_REPOSITORY`` is still read for compatibility). When it is absent,
the sheet remains usable for composing feedback but no URL is opened and the
operator is told why.
"""

from __future__ import annotations

import json
import os
import platform
import re
from pathlib import Path
from urllib.parse import quote, urlencode

REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
KINDS = {
    "bug": {"label": "Bug report", "github": "bug"},
    "feature": {"label": "Feature request", "github": "enhancement"},
    "general": {"label": "General feedback", "github": "feedback"},
}


def repository_from(value: str) -> str:
    """Return a canonical ``owner/repo`` or an empty string.

    A full GitHub URL is accepted; any other host is rejected. Nothing is
    guessed when the value is empty or malformed.
    """

    text = str(value or "").strip()
    if not text:
        return ""
    text = text.removesuffix(".git").rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
            break
    if not REPOSITORY_PATTERN.fullmatch(text):
        return ""
    owner, repo = text.split("/", 1)
    if owner in (".", "..") or repo in (".", ".."):
        return ""
    return f"{owner}/{repo}"


def load_repository(data_dir: Path, environ: dict | None = None) -> str:
    env = os.environ if environ is None else environ
    configured = repository_from(os.environ.get("LVX_GITHUB_REPOSITORY", ""))
    if not configured:
        # The former product name's variable keeps existing setups working.
        configured = repository_from(env.get("VSL_GITHUB_REPOSITORY", ""))
    if configured:
        return configured
    path = Path(data_dir) / "feedback.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return repository_from(str(payload.get("repository") or ""))


def diagnostics(app_version: str, asr_available: bool, asr_phase: str,
                renderer: str) -> str:
    """Non-sensitive environment facts; never transcript, audio or user data."""

    return "\n".join((
        "### Diagnostics (explicitly attached by the operator)",
        "",
        f"- LVX: {app_version}",
        f"- Platform: {platform.system()} {platform.release()}",
        f"- Python: {platform.python_version()}",
        f"- Renderer: {renderer or 'unknown'}",
        f"- Nemotron ready: {'yes' if asr_available else 'no'}",
        f"- Listener phase: {asr_phase or 'idle'}",
        "- No microphone audio, transcript, search history, account or API key is included.",
    ))


def issue_url(repository: str, kind: str, title: str, body: str) -> str:
    repo = repository_from(repository)
    if not repo:
        return ""
    kind_key = kind if kind in KINDS else "general"
    heading = KINDS[kind_key]["label"]
    message = str(body or "").strip()
    if not message:
        return ""
    issue_title = str(title or "").strip() or heading
    full_body = f"{message}\n\n---\n*Submitted from LVX's {heading} form.*\n"
    query = urlencode({
        "title": issue_title,
        "body": full_body,
        "labels": KINDS[kind_key]["github"],
    })
    return f"https://github.com/{repo}/issues/new?{query}"


def safe_summary(kind: str, title: str, body: str) -> dict:
    """What the interface may say about the composed request."""

    return {
        "kind": kind if kind in KINDS else "general",
        "title": str(title or "").strip(),
        "body": str(body or "").strip(),
        "characters": len(str(body or "")),
    }
