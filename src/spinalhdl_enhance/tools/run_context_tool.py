"""Expose the current orchestration session as a CrewAI tool."""

from __future__ import annotations

import json
from typing import Any, Callable, Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field, PrivateAttr


def _clip_text(text: str, max_len: int) -> str:
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len] + "\n...[truncated]..."


class RunContextInput(BaseModel):
    """Input schema for querying the active HDL run context."""

    query: str = Field(
        default="summary",
        description="One of: summary, recent_failures, workflow, turns.",
    )
    include_artifacts: bool = Field(
        default=False,
        description="Include recent source/verilog/testbench previews when true.",
    )
    max_chars: int = Field(
        default=4000,
        description="Maximum characters to return in the serialized response.",
        ge=500,
        le=12000,
    )


class RunContextTool(BaseTool):
    """Provide controlled access to the current run/session state."""

    name: str = "HDL Run Context"
    description: str = (
        "Returns the current HDLAgent run/session context, including recent failed "
        "iterations, workflow settings, and optional artifact previews."
    )
    args_schema: Type[BaseModel] = RunContextInput
    _context_provider: Callable[[bool], dict[str, Any]] = PrivateAttr()

    def __init__(self, context_provider: Callable[[bool], dict[str, Any]], **data: Any) -> None:
        super().__init__(**data)
        self._context_provider = context_provider

    def _run(
        self,
        query: str = "summary",
        include_artifacts: bool = False,
        max_chars: int = 4000,
    ) -> str:
        snapshot = self._context_provider(include_artifacts)
        normalized_query = (query or "summary").strip().lower()
        payload: Any

        if normalized_query == "workflow":
            payload = snapshot.get("workflow", {})
        elif normalized_query == "recent_failures":
            payload = {
                "run_id": snapshot.get("run_id"),
                "turns": [
                    turn
                    for turn in snapshot.get("turns", [])
                    if turn.get("failure_type") or turn.get("status") in {"failed", "conversion_failed", "verification_failed"}
                ],
            }
        elif normalized_query == "turns":
            payload = {
                "run_id": snapshot.get("run_id"),
                "turns": snapshot.get("turns", []),
            }
        else:
            payload = {
                "run_id": snapshot.get("run_id"),
                "hdl_target": snapshot.get("hdl_target"),
                "current_iteration": snapshot.get("current_iteration"),
                "max_iterations": snapshot.get("max_iterations"),
                "workflow": snapshot.get("workflow", {}),
                "turns": snapshot.get("turns", []),
            }

        return _clip_text(json.dumps(payload, ensure_ascii=False, indent=2), max_chars)
