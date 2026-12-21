"""Context harness: the versioned settings that decide what a model sees and how far a run may go.

A run stores the manifest it started with, so any result can be traced back
to the exact task schema, selection rules, budgets, tool registry, policy,
prompts, model adapter and output contract that produced it.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import asdict, dataclass, field, replace
from importlib import resources
from typing import Any

from .domain import OUTPUT_CONTRACT_VERSION, TASK_SCHEMA_VERSION
from .errors import BudgetExceeded
from .retrieval.packet import SELECTION_RULES_VERSION, PacketConfig
from .retrieval.text import ChunkingConfig

HARNESS_VERSION = "harness/2"
ELIGIBILITY_POLICY_VERSION = "eligibility/1"
TOOL_REGISTRY_VERSION = "tools/2"

# Illustrative prices used only to turn token counts into a spend figure.
# They are assumptions, not quotes from any provider.
ASSUMED_PRICE_PER_1K_INPUT = 0.0005
ASSUMED_PRICE_PER_1K_OUTPUT = 0.0015


def load_prompt(name: str) -> str:
    return (
        resources.files("hoa_ops_agent.prompts").joinpath(f"{name}.txt").read_text(encoding="utf-8")
    )


def prompt_id(name: str) -> str:
    return f"{name}:{hashlib.sha256(load_prompt(name).encode()).hexdigest()[:12]}"


@dataclass(frozen=True)
class Limits:
    max_steps: int = 12
    max_model_calls: int = 8
    max_tool_calls: int = 4
    max_output_retries: int = 2
    max_tokens: int = 12000
    max_seconds: float = 300.0
    max_spend: float = 0.05


@dataclass(frozen=True)
class HarnessConfig:
    chunking: ChunkingConfig = field(default_factory=ChunkingConfig)
    packet: PacketConfig = field(default_factory=PacketConfig)
    limits: Limits = field(default_factory=Limits)
    retrieval_mode: str = "hybrid"
    search_k: int = 8
    expand_docs: int = 3
    retrieval_prompt: str = "retrieval_v1"
    proposal_prompt: str = "proposal_v1"
    # "single": one writer call sees the whole packet.
    # "select_then_write": a coverage decision first, then the writer sees the chosen policy only.
    writer_mode: str = "single"
    select_prompt: str = "select_v1"
    finance_prompt: str = "finance_v3"
    grant_prompt: str = "grant_v3"
    email_prompt: str = "email_v3"

    def manifest(self, model_id: str, embedder: str, reranker: str) -> dict[str, Any]:
        return {
            "harness": HARNESS_VERSION,
            "task_schema": TASK_SCHEMA_VERSION,
            "selection_rules": SELECTION_RULES_VERSION,
            "context_budget_tokens": self.packet.budget_tokens,
            "packet_max_items": self.packet.max_items,
            "packet_score_floor": self.packet.score_floor,
            "chunking": self.chunking.tag,
            "retrieval_mode": self.retrieval_mode,
            "search_k": self.search_k,
            "expand_docs": self.expand_docs,
            "embedder": embedder,
            "reranker": reranker,
            "tool_registry": TOOL_REGISTRY_VERSION,
            "eligibility_policy": ELIGIBILITY_POLICY_VERSION,
            "writer_mode": self.writer_mode,
            "prompts": {
                "retrieval": prompt_id(self.retrieval_prompt),
                "proposal": prompt_id(self.proposal_prompt),
                **(
                    {"select": prompt_id(self.select_prompt)}
                    if self.writer_mode == "select_then_write"
                    else {}
                ),
                "finance": prompt_id(self.finance_prompt),
                "grant": prompt_id(self.grant_prompt),
                "email": prompt_id(self.email_prompt),
            },
            "model_adapter": model_id,
            "output_contract": OUTPUT_CONTRACT_VERSION,
            "limits": asdict(self.limits),
        }


# Harness settings for each profile in ``config.PROFILE_DEFAULTS``. The local-model values were
# chosen on the development split; docs/decisions.md records the comparison behind each one.
PROFILES: dict[str, HarnessConfig] = {
    "offline": HarnessConfig(),
    "local-model": HarnessConfig(
        chunking=ChunkingConfig(max_words=120, overlap_words=30),
        retrieval_mode="dense",
        proposal_prompt="proposal_v2",
        writer_mode="select_then_write",
    ),
}


def harness_for(profile: str, retrieval_mode: str | None = None) -> HarnessConfig:
    base = PROFILES[profile]
    return replace(base, retrieval_mode=retrieval_mode) if retrieval_mode else base


class RunBudget:
    """Counts what a run has used and stops it at the first cap it reaches.

    The counters live in the checkpointed run state, so a resumed run keeps
    counting from where it stopped.
    """

    def __init__(self, limits: Limits, usage: dict[str, Any] | None = None) -> None:
        self.limits = limits
        base = {
            "steps": 0,
            "model_calls": 0,
            "tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "seconds": 0.0,
            "spend": 0.0,
        }
        self.usage: dict[str, Any] = {**base, **(usage or {})}
        self._t0 = time.monotonic()

    def snapshot(self) -> dict[str, Any]:
        out = dict(self.usage)
        out["seconds"] = round(self.usage["seconds"] + (time.monotonic() - self._t0), 3)
        out["spend"] = round(out["spend"], 6)
        return out

    def _check(self) -> None:
        u, lim = self.snapshot(), self.limits
        if u["steps"] > lim.max_steps:
            raise BudgetExceeded(code="BUDGET_STEPS")
        if u["model_calls"] > lim.max_model_calls:
            raise BudgetExceeded(code="BUDGET_MODEL_CALLS")
        if u["tool_calls"] > lim.max_tool_calls:
            raise BudgetExceeded(code="BUDGET_TOOL_CALLS")
        if u["input_tokens"] + u["output_tokens"] > lim.max_tokens:
            raise BudgetExceeded(code="BUDGET_TOKENS")
        if u["seconds"] > lim.max_seconds:
            raise BudgetExceeded(code="BUDGET_TIME")
        if u["spend"] > lim.max_spend:
            raise BudgetExceeded(code="BUDGET_SPEND")

    def step(self) -> None:
        self.usage["steps"] += 1
        self._check()

    def before_model_call(self) -> None:
        self.usage["model_calls"] += 1
        self._check()

    def after_model_call(self, input_tokens: int, output_tokens: int) -> None:
        self.usage["input_tokens"] += input_tokens
        self.usage["output_tokens"] += output_tokens
        self.usage["spend"] += (
            input_tokens / 1000 * ASSUMED_PRICE_PER_1K_INPUT
            + output_tokens / 1000 * ASSUMED_PRICE_PER_1K_OUTPUT
        )
        self._check()

    def tool_call(self) -> None:
        self.usage["tool_calls"] += 1
        self._check()
