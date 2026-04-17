"""Simple on-disk LLM response cache.

Key: SHA-256 of `(model, messages_json, max_tokens, temperature)`.
Value: pickled LLMResponse.
TTL enforced via a sidecar `{key}.expires` file holding a unix timestamp.
"""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.config import get_settings

if TYPE_CHECKING:
    from app.llm.router import LLMResponse


def _cache_root() -> Path:
    s = get_settings()
    root = Path(s.llm_cache_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def make_key(model: str, messages: list[dict[str, Any]], max_tokens: int, temperature: float) -> str:
    canonical = json.dumps(
        {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _paths(key: str) -> tuple[Path, Path]:
    root = _cache_root()
    return root / f"{key}.pkl", root / f"{key}.expires"


def get(key: str) -> "LLMResponse | None":
    s = get_settings()
    if not s.llm_cache_enabled:
        return None
    data_path, expiry_path = _paths(key)
    if not data_path.exists():
        return None
    if expiry_path.exists():
        try:
            expires_at = float(expiry_path.read_text().strip())
            if expires_at < time.time():
                data_path.unlink(missing_ok=True)
                expiry_path.unlink(missing_ok=True)
                return None
        except (ValueError, OSError):
            pass
    try:
        with data_path.open("rb") as f:
            return pickle.load(f)
    except (pickle.PickleError, EOFError, OSError):
        data_path.unlink(missing_ok=True)
        return None


def put(key: str, response: "LLMResponse", ttl_seconds: int | None = None) -> None:
    s = get_settings()
    if not s.llm_cache_enabled:
        return
    data_path, expiry_path = _paths(key)
    tmp_path = data_path.with_suffix(".pkl.tmp")
    with tmp_path.open("wb") as f:
        pickle.dump(response, f)
    os.replace(tmp_path, data_path)
    if ttl_seconds is not None:
        expiry_path.write_text(str(time.time() + ttl_seconds))
    elif expiry_path.exists():
        expiry_path.unlink(missing_ok=True)
