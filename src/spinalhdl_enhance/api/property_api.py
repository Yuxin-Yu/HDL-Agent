from __future__ import annotations

from typing import Any

from spinalhdl_enhance.services.capability_workflow_coordinator import (
    CAPABILITY_WORKFLOW_COORDINATOR,
)


def handle_property_generate_request(data: Any) -> tuple[int, dict[str, Any]]:
    if not isinstance(data, dict):
        return 400, {"error": "Invalid body: expected JSON object"}

    response = CAPABILITY_WORKFLOW_COORDINATOR.generate_property(data)
    return 200, response.to_dict()


def handle_property_validate_request(data: Any) -> tuple[int, dict[str, Any]]:
    if not isinstance(data, dict):
        return 400, {"error": "Invalid body: expected JSON object"}

    response = CAPABILITY_WORKFLOW_COORDINATOR.validate_property(data)
    return 200, response.to_dict()
