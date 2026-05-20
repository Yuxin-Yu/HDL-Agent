from __future__ import annotations

import unittest

from spinalhdl_enhance.api import code_api, lint_api, property_api
from spinalhdl_enhance.services.capability_workflow_coordinator import (
    CAPABILITY_WORKFLOW_COORDINATOR,
)


class CapabilityWorkflowCoordinatorTest(unittest.TestCase):
    def test_api_handlers_share_same_capability_coordinator_singleton(self) -> None:
        self.assertIs(code_api.CAPABILITY_WORKFLOW_COORDINATOR, CAPABILITY_WORKFLOW_COORDINATOR)
        self.assertIs(lint_api.CAPABILITY_WORKFLOW_COORDINATOR, CAPABILITY_WORKFLOW_COORDINATOR)
        self.assertIs(property_api.CAPABILITY_WORKFLOW_COORDINATOR, CAPABILITY_WORKFLOW_COORDINATOR)


if __name__ == "__main__":
    unittest.main()
