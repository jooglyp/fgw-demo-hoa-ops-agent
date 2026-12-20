"""Runtime settings read from the environment. No secrets are needed for the default demo."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"APPROVAL_AGENT_{name}", default)


# A profile names a tested combination of model, embedder and retrieval mode.
#   offline      scripted stand-in writer and hashing embedder. No downloads. Contract tests only.
#   local-model  llama.cpp writer and FastEmbed embedder. Needs `make model-bootstrap`.
# The matching chunking and prompt settings are in ``harness.PROFILES``.
PROFILE_DEFAULTS: dict[str, dict[str, str]] = {
    "offline": {"MODEL_PROVIDER": "scripted", "RETRIEVAL_MODE": "hybrid", "EMBEDDER": "hashing"},
    "local-model": {
        "MODEL_PROVIDER": "llamacpp",
        "RETRIEVAL_MODE": "dense",
        "EMBEDDER": "fastembed",
    },
}


def _profile_env(name: str) -> str:
    profile = _env("PROFILE", "offline")
    if profile not in PROFILE_DEFAULTS:
        raise ValueError(f"unknown APPROVAL_AGENT_PROFILE: {profile}")
    return _env(name, PROFILE_DEFAULTS[profile][name])


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///var/demo.db"))
    host: str = field(default_factory=lambda: _env("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("PORT", "8080")))
    # URL the retrieval specialist uses to reach the MCP gateway.
    # The default matches the gateway that the API process mounts in embedded mode.
    gateway_url: str = field(
        default_factory=lambda: _env("GATEWAY_URL", "http://127.0.0.1:8080/gateway/mcp")
    )
    # "embedded": the API process also runs the job loop (single process, SQLite).
    # "external": a separate worker process runs jobs (compose, Postgres).
    worker_mode: str = field(default_factory=lambda: _env("WORKER_MODE", "embedded"))
    clock: str = field(default_factory=lambda: _env("CLOCK", "demo"))
    profile: str = field(default_factory=lambda: _env("PROFILE", "offline"))
    model_provider: str = field(default_factory=lambda: _profile_env("MODEL_PROVIDER"))
    model_base_url: str = field(
        default_factory=lambda: _env("MODEL_BASE_URL", "http://127.0.0.1:11434/v1")
    )
    model_name: str = field(default_factory=lambda: _env("MODEL_NAME", ""))
    model_dir: Path = field(default_factory=lambda: Path(_env("MODEL_DIR", "var/models")))
    retrieval_mode: str = field(default_factory=lambda: _profile_env("RETRIEVAL_MODE"))
    embedder: str = field(default_factory=lambda: _profile_env("EMBEDDER"))
    reranker: str = field(default_factory=lambda: _env("RERANKER", "none"))
    trace_dir: Path = field(default_factory=lambda: Path(_env("TRACE_DIR", "var/traces")))
    approval_ttl_seconds: int = field(
        default_factory=lambda: int(_env("APPROVAL_TTL_SECONDS", "900"))
    )
    corpus_seed: int = field(default_factory=lambda: int(_env("CORPUS_SEED", "20310314")))


def load_settings() -> Settings:
    return Settings()
