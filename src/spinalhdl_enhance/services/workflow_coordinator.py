from __future__ import annotations

from pathlib import Path
from typing import Any

from spinalhdl_enhance.services.workflow_context_service import (
    ResolvedWorkflowContext,
    WorkflowContextService,
)
from spinalhdl_enhance.workflow_context import WorkflowContext


class WorkflowCoordinator:
    def __init__(self, *, workflow_contexts: WorkflowContextService | None = None) -> None:
        self._workflow_contexts = workflow_contexts or WorkflowContextService()

    def resolve_request_context(self, data: dict[str, Any], *, prefix: str) -> ResolvedWorkflowContext:
        return self._workflow_contexts.resolve_request_context(data, prefix=prefix)

    def workflow_context_for_output_dir(self, output_dir: Path) -> WorkflowContext:
        return self._workflow_contexts.load_workflow_context(output_dir)

    def inherited_verilog_path(self, workflow_context: WorkflowContext) -> str:
        return self._workflow_contexts.inherited_verilog_path(workflow_context)

    def inherited_property_set_path(self, workflow_context: WorkflowContext) -> str:
        return self._workflow_contexts.inherited_property_set_path(workflow_context)

    def inherited_top_module(self, workflow_context: WorkflowContext) -> str:
        return self._workflow_contexts.inherited_top_module(workflow_context)


WORKFLOW_COORDINATOR = WorkflowCoordinator()
