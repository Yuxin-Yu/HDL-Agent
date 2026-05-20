from __future__ import annotations

from typing import Any

from spinalhdl_enhance.services.capability_workflow_coordinator import (
    CAPABILITY_WORKFLOW_COORDINATOR,
)


def handle_lint_analyze_request(data: Any) -> tuple[int, dict[str, Any]]:
    if not isinstance(data, dict):
        return 400, {"error": "Invalid body: expected JSON object"}

    try:
        response = CAPABILITY_WORKFLOW_COORDINATOR.analyze_lint(data)
    except FileNotFoundError as exc:
        return 400, {"error": str(exc)}
    return 200, response.to_dict()


def handle_lint_fix_request(data: Any) -> tuple[int, dict[str, Any]]:
    if not isinstance(data, dict):
        return 400, {"error": "Invalid body: expected JSON object"}

    try:
        response = CAPABILITY_WORKFLOW_COORDINATOR.fix_lint(data)
    except FileNotFoundError as exc:
        return 400, {"error": str(exc)}
    return 200, response.to_dict()
