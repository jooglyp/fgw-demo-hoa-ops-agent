"""Deterministic test double.

``ScriptedModel`` is not a language model. It follows fixed rules so the whole
system can run offline and the same input always gives the same output.
Anything measured with it is a contract test of the surrounding software,
not a statement about model quality.

``faults`` makes it misbehave on purpose so regression tests can exercise the
handling of bad model output.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..retrieval.text import estimate_tokens, tokenize
from .base import ModelTurn, ToolCall

_FOLDER = re.compile(r"in the folder (records/[A-Za-z0-9_\-/]+)")
_HOURS = re.compile(r"within (\d+) hours")
_APPLIES = re.compile(r"Applies to\. Requests about ([^.]*)\.")
MIN_SHARED_WORDS = 2


class ScriptedModel:
    model_id = "scripted-double/1"

    def __init__(self, faults: list[str] | None = None) -> None:
        self.faults = list(faults or [])
        self.calls = 0

    def chat(
        self,
        *,
        role: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        json_schema: dict[str, Any] | None = None,
        max_tokens: int = 512,
    ) -> ModelTurn:
        self.calls += 1
        prompt_tokens = estimate_tokens(system) + sum(
            estimate_tokens(str(m.get("content", ""))) for m in messages
        )
        if role == "retrieval":
            turn = self._retrieval(messages, tools)
        elif role == "proposal":
            turn = self._proposal(messages)
        elif role == "select":
            turn = self._select(messages)
        else:
            turn = ModelTurn(text="")
        out_tokens = estimate_tokens(turn.text) + sum(
            estimate_tokens(json.dumps(t.arguments)) for t in turn.tool_calls
        )
        return ModelTurn(
            text=turn.text,
            tool_calls=turn.tool_calls,
            input_tokens=prompt_tokens,
            output_tokens=out_tokens,
        )

    # -- retrieval: one search with the request text, then stop ------------------------
    def _retrieval(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None
    ) -> ModelTurn:
        searches = sum(1 for m in messages if m["role"] == "tool")
        keeps_searching = "search_forever" in self.faults or "repeat_search" in self.faults
        if (searches and not keeps_searching) or not tools:
            return ModelTurn(text="DONE")
        request = json.loads(messages[0]["content"])
        query = request["summary"]
        if "search_forever" in self.faults and searches:
            query = (
                f"{query} attempt {searches + 1}"  # a new query each turn, so only the cap stops it
            )
        return ModelTurn(
            tool_calls=[
                ToolCall(
                    call_id=f"call_{self.calls}",
                    name="search_documents",
                    arguments={"query": query, "k": 8},
                )
            ]
        )

    # -- select: the option whose equipment list shares most words with the request ----
    def _select(self, messages: list[dict[str, Any]]) -> ModelTurn:
        payload = json.loads(messages[0]["content"])
        request_words = set(tokenize(payload["request"]["summary"]))
        best, best_shared = None, 0
        for option in payload["options"]:
            shared = len(request_words & set(tokenize(option["applies_to"])))
            if shared > best_shared:
                best, best_shared = option, shared
        if best is None or best_shared < MIN_SHARED_WORDS:
            return self._json({"equipment": "", "choice": "none", "matching_term": None})
        if "select_unlisted_term" in self.faults:
            return self._json(
                {"equipment": "", "choice": best["option"], "matching_term": "flux capacitor"}
            )
        listed = best["applies_to"].removeprefix("Requests about ").rstrip(".")
        terms = [t.strip().removeprefix("the ") for t in re.split(r",| and ", listed) if t.strip()]
        term = max(terms, key=lambda t: len(request_words & set(tokenize(t))))
        return self._json({"equipment": term, "choice": best["option"], "matching_term": term})

    # -- proposal: pick the best-matching policy in the packet -------------------------
    def _proposal(self, messages: list[dict[str, Any]]) -> ModelTurn:
        if "malformed_always" in self.faults:
            return ModelTurn(text="I think the policy is the dome one. {not json")
        if "malformed_once" in self.faults:
            self.faults.remove("malformed_once")
            return ModelTurn(text='{"outcome": "propose", "policy_ref": ')
        payload = json.loads(messages[0]["content"])
        request_words = set(tokenize(payload["request"]["summary"]))
        by_doc: dict[tuple[str, int], list[dict[str, Any]]] = {}
        for item in payload["evidence"]:
            by_doc.setdefault((item["doc_id"], item["version"]), []).append(item)
        # Match the request against each policy's equipment list only.
        best_key, best_shared, applies_item = None, 0, None
        for key, items in by_doc.items():
            for item in items:
                match = _APPLIES.search(item["text"])
                if not match:
                    continue
                shared = len(request_words & set(tokenize(match.group(1))))
                if shared > best_shared:
                    best_key, best_shared, applies_item = key, shared, item
        if best_key is None or applies_item is None or best_shared < MIN_SHARED_WORDS:
            return self._json(
                {
                    "outcome": "abstain",
                    "abstain_reason": "The evidence does not cover this request.",
                    "policy_ref": None,
                    "filing_folder": None,
                    "claims": [],
                }
            )
        items = by_doc[best_key]
        folder_item = next((i for i in items if _FOLDER.search(i["text"])), None)
        if folder_item is None:
            return self._json(
                {
                    "outcome": "abstain",
                    "abstain_reason": "No filing instruction in the evidence.",
                    "policy_ref": None,
                    "filing_folder": None,
                    "claims": [],
                }
            )
        match = _FOLDER.search(folder_item["text"])
        assert match is not None
        folder = match.group(1).rstrip(".")
        doc_id, version = best_key

        def cite(item: dict[str, Any]) -> list[dict[str, Any]]:
            chunk_id = (
                "POL-9999@v1#missing-0" if "cite_missing_chunk" in self.faults else item["chunk_id"]
            )
            return [{"doc_id": doc_id, "version": version, "chunk_id": chunk_id}]

        claims = [
            {
                "kind": "policy_applies",
                "text": f"{doc_id} version {version} covers this equipment.",
                "citations": cite(applies_item),
            },
            {
                "kind": "filing_location",
                "text": f"The request record is filed in {folder}.",
                "citations": cite(folder_item),
            },
        ]
        hours_item = next((i for i in items if _HOURS.search(i["text"])), None)
        if hours_item is not None:
            hours = _HOURS.search(hours_item["text"])
            assert hours is not None
            claims.append(
                {
                    "kind": "response_window",
                    "text": f"A technician must acknowledge the request within {hours.group(1)} hours.",
                    "citations": cite(hours_item),
                }
            )
        if "uncited_claim" in self.faults:
            claims[0]["citations"] = []
        draft: dict[str, Any] = {
            "outcome": "propose",
            "abstain_reason": None,
            "policy_ref": {"doc_id": doc_id, "version": version},
            "filing_folder": "records/facilities/somewhere-else"
            if "wrong_folder" in self.faults
            else folder,
            "claims": claims,
        }
        if "self_approve" in self.faults:
            draft["approved"] = True
        return self._json(draft)

    @staticmethod
    def _json(obj: dict[str, Any]) -> ModelTurn:
        return ModelTurn(text=json.dumps(obj))
