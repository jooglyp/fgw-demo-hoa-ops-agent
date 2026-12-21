"""The four workflows this service runs, by name."""

from __future__ import annotations

from typing import Any

from ..domain import Document
from ..errors import InvalidRequest
from . import contractor, email, finance, grants
from .base import Gathered, WorkflowSpec

SPECS: dict[str, WorkflowSpec] = {
    spec.name: spec for spec in (contractor.SPEC, finance.SPEC, grants.SPEC, email.SPEC)
}


def spec_named(name: str) -> WorkflowSpec:
    try:
        return SPECS[name]
    except KeyError:
        raise InvalidRequest(code="UNKNOWN_WORKFLOW") from None


def spec_for(doc: Document) -> WorkflowSpec:
    """The workflow a request document belongs to."""
    return spec_named(str(doc.meta.get("workflow", contractor.SPEC.name)))


def spec_for_input(request: Any) -> WorkflowSpec:
    for spec in SPECS.values():
        if isinstance(request, spec.input_model):
            return spec
    raise InvalidRequest(code="UNKNOWN_WORKFLOW")


__all__ = ["SPECS", "Gathered", "WorkflowSpec", "spec_for", "spec_for_input", "spec_named"]
