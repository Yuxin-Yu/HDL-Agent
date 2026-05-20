from __future__ import annotations

from typing import Any

from spinalhdl_enhance.services.capability_workflow_coordinator import (
    CAPABILITY_WORKFLOW_COORDINATOR,
)


def handle_code_generate_request(data: Any) -> tuple[int, dict[str, Any]]:
    if not isinstance(data, dict):
        return 400, {"error": "Invalid body: expected JSON object"}

    prompt = str(data.get("prompt", "")).strip()
    if not prompt:
        return 400, {"error": "prompt is required"}

    response = CAPABILITY_WORKFLOW_COORDINATOR.generate_code(data)
    return 200, response.to_dict()
