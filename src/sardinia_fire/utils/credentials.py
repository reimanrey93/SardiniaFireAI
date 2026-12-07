"""Read credentials on demand; never store secrets in project configuration."""

import os
import re
from collections.abc import Mapping


def require_env_secret(name: str, *, environ: Mapping[str, str] | None = None) -> str:
    """Read a secret without logging its value or including it in exceptions.

    This generic helper also supports future providers. It does not load .env
    files, contact a provider, or persist credentials. Inject them through the
    process environment or a deployment secret manager.
    """
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
        raise ValueError("Invalid credential environment variable name")
    env = os.environ if environ is None else environ
    value = env.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not configured")
    return value
