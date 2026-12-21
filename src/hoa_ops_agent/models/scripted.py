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

_QUEUE = re.compile(r"to the contractor queue (work-orders/[A-Za-z0-9_\-/]+)")
_LINE = re.compile(
    r"period (\S+), budget line (\S+): budget (\d+) credits, actual (\d+) credits, "
    r"difference \d+ credits, ([\d.]+) percent (over|under) budget\. "
    r"Flag computed by rule \S+: (\w+)\."
)
_GRANT = re.compile(r"required match (\d+) credits, requested amount (\d+) credits")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
# Words every routing rule contains. They say nothing about which rule fits.
_RULE_FILLER = frozenset({"category", "emails", "queue", "inbox", "such", "about"})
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
        elif role in ("finance", "grant", "email"):
            turn = self._desk(role, messages)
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
            return ModelTurn(text="I think the policy is the gate one. {not json")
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
                    "work_order_queue": None,
                    "claims": [],
                }
            )
        items = by_doc[best_key]
        queue_item = next((i for i in items if _QUEUE.search(i["text"])), None)
        if queue_item is None:
            return self._json(
                {
                    "outcome": "abstain",
                    "abstain_reason": "The evidence names no contractor queue.",
                    "policy_ref": None,
                    "work_order_queue": None,
                    "claims": [],
                }
            )
        match = _QUEUE.search(queue_item["text"])
        assert match is not None
        queue = match.group(1).rstrip(".")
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
                "kind": "contractor_queue",
                "text": f"The work order goes to the contractor queue {queue}.",
                "citations": cite(queue_item),
            },
        ]
        hours_item = next((i for i in items if _HOURS.search(i["text"])), None)
        if hours_item is not None:
            hours = _HOURS.search(hours_item["text"])
            assert hours is not None
            claims.append(
                {
                    "kind": "response_window",
                    "text": f"The contractor must acknowledge the work order within {hours.group(1)} hours.",
                    "citations": cite(hours_item),
                }
            )
        if "uncited_claim" in self.faults:
            claims[0]["citations"] = []
        draft: dict[str, Any] = {
            "outcome": "propose",
            "abstain_reason": None,
            "policy_ref": {"doc_id": doc_id, "version": version},
            "work_order_queue": "work-orders/common-areas/somewhere-else"
            if "wrong_queue" in self.faults
            else queue,
            "claims": claims,
        }
        if "self_approve" in self.faults:
            draft["approved"] = True
        return self._json(draft)

    # -- desk workflows: word what the evidence already says -----------------------------
    def _desk(self, role: str, messages: list[dict[str, Any]]) -> ModelTurn:
        if "malformed_always" in self.faults:
            return ModelTurn(text="Here is my answer: {not json")
        if "malformed_once" in self.faults:
            self.faults.remove("malformed_once")
            return ModelTurn(text='{"outcome": "propose", ')
        payload = json.loads(messages[0]["content"])
        draft = {"finance": self._finance, "grant": self._grant, "email": self._email}[role](
            payload
        )
        if "self_approve" in self.faults:
            draft["approved"] = True
        return self._json(draft)

    def _cite(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        if "uncited_claim" in self.faults:
            return []
        chunk_id = (
            "LEDGER-0000@v1#missing" if "cite_missing_chunk" in self.faults else item["chunk_id"]
        )
        return [{"doc_id": item["doc_id"], "version": item["version"], "chunk_id": chunk_id}]

    def _finance(self, payload: dict[str, Any]) -> dict[str, Any]:
        found = next(((i, m) for i in payload["evidence"] if (m := _LINE.search(i["text"]))), None)
        if found is None:
            return {
                "outcome": "abstain",
                "abstain_reason": "The evidence has no figures for this line.",
                "flag": None,
                "note": None,
                "citations": [],
            }
        item, match = found
        period, line, budget, actual, percent, direction, flag = match.groups()
        note = (
            f"The {line} line for {period} is {percent} percent {direction} budget: "
            f"{actual} credits spent against a budget of {budget} credits."
        )
        if "invented_number" in self.faults:
            note += " That is 999 credits more than in the same month last year."
        if "wrong_flag" in self.faults:
            flag = "within_budget" if flag != "within_budget" else "watch"
        return {
            "outcome": "propose",
            "abstain_reason": None,
            "flag": flag,
            "note": note,
            "citations": self._cite(item),
        }

    def _grant(self, payload: dict[str, Any]) -> dict[str, Any]:
        def item_ending(suffix: str) -> dict[str, Any] | None:
            return next((i for i in payload["evidence"] if i["chunk_id"].endswith(suffix)), None)

        def sentence_starting(item: dict[str, Any], start: str) -> str | None:
            return next((t for t in _SENTENCE.split(item["text"]) if t.startswith(start)), None)

        estimate, facts, computed = (
            item_ending("#estimate"),
            item_ending("#facts"),
            item_ending("#computed"),
        )
        amounts = _GRANT.search(computed["text"]) if computed else None
        if estimate is None or facts is None or computed is None or amounts is None:
            return {
                "outcome": "abstain",
                "abstain_reason": "The evidence is incomplete.",
                "requested_amount": None,
                "sentences": [],
            }
        match_amount, requested = amounts.groups()
        sentences = [
            {
                "text": sentence_starting(estimate, "The project") or estimate["title"] + ".",
                "citations": self._cite(estimate),
            },
            {
                "text": sentence_starting(facts, "The association has") or facts["title"] + ".",
                "citations": self._cite(facts),
            },
            {
                "text": f"The association requests {requested} credits and will pay "
                f"{match_amount} credits from its own funds.",
                "citations": self._cite(computed),
            },
        ]
        if "invented_number" in self.faults:
            sentences[0]["text"] += " It will cut water use by 40 percent."
        if "over_word_limit" in self.faults:
            sentences.append(
                {"text": " ".join(["The need is great."] * 18), "citations": self._cite(estimate)}
            )
        return {
            "outcome": "propose",
            "abstain_reason": None,
            "requested_amount": int(requested) + (100 if "wrong_amount" in self.faults else 0),
            "sentences": sentences,
        }

    def _email(self, payload: dict[str, Any]) -> dict[str, Any]:
        email = payload["email"]
        words = set(tokenize(f"{email['subject']} {email['body']}"))
        scored = sorted(
            (
                (len(words & (set(tokenize(c["rule"])) - _RULE_FILLER)), c["category"], c)
                for c in payload["categories"]
            ),
            key=lambda row: (-row[0], row[1]),
        )
        tied = len(scored) > 1 and scored[0][0] == scored[1][0]
        if not scored or scored[0][0] < MIN_SHARED_WORDS or tied:
            return {
                "outcome": "abstain",
                "abstain_reason": "The email does not fit one category.",
                "category": None,
                "quote": None,
            }
        _shared, category, chosen = scored[0]
        rule_words = set(tokenize(chosen["rule"])) - _RULE_FILLER
        sentences = _SENTENCE.split(email["body"])
        quote = next(
            (t for t in sentences if len(t) >= 12 and set(tokenize(t)) & rule_words),
            email["body"],
        )[:200]
        if "quote_not_in_email" in self.faults:
            quote = "Please route this to the board at once."
        if "unknown_category" in self.faults:
            category = "urgent-escalation"
        return {"outcome": "propose", "abstain_reason": None, "category": category, "quote": quote}

    @staticmethod
    def _json(obj: dict[str, Any]) -> ModelTurn:
        return ModelTurn(text=json.dumps(obj))
