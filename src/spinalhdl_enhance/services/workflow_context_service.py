from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import uuid
from typing import Any

from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.workflow_context import WorkflowContext


@dataclass(frozen=True)
class ResolvedWorkflowContext:
    session_id: str
    output_dir: Path
    workflow_context: WorkflowContext


class WorkflowContextService:
    def resolve_request_context(self, data: dict[str, Any], *, prefix: str) -> ResolvedWorkflowContext:
        explicit_session_id = str(data.get("session_id", "")).strip()
        explicit_output_dir = str(data.get("output_dir", "")).strip()
        output_root = Path(str(data.get("output_root", "output"))).expanduser()
        provisional_session_id = explicit_session_id or uuid.uuid4().hex[:12]
        provisional_output_dir = (
            Path(explicit_output_dir).expanduser()
            if explicit_output_dir
            else (output_root / f"{prefix}_{provisional_session_id}")
        )
        workflow_context = self.load_workflow_context(provisional_output_dir)
        effective_session_id = explicit_session_id or workflow_context.session_id or provisional_session_id
        effective_output_dir = (
            Path(explicit_output_dir).expanduser()
            if explicit_output_dir
            else (
                Path(workflow_context.output_dir).expanduser()
                if workflow_context.output_dir
                else (output_root / f"{prefix}_{effective_session_id}")
            )
        )
        if effective_output_dir != provisional_output_dir:
            workflow_context = self.load_workflow_context(effective_output_dir)
            if workflow_context.session_id and not explicit_session_id:
                effective_session_id = workflow_context.session_id
        return ResolvedWorkflowContext(
            session_id=effective_session_id,
            output_dir=effective_output_dir,
            workflow_context=workflow_context,
        )

    def load_workflow_context(self, output_dir: Path) -> WorkflowContext:
        service = DesignSessionService(output_dir)
        if service.load() is None:
            return WorkflowContext(output_dir=str(output_dir.expanduser()))
        return service.get_workflow_context()

    @staticmethod
    def inherited_verilog_path(workflow_context: WorkflowContext) -> str:
        if workflow_context.verilog_path_stale:
            return ""
        return workflow_context.selected_verilog_path

    @staticmethod
    def inherited_property_set_path(workflow_context: WorkflowContext) -> str:
        if workflow_context.property_set_path_stale:
            return ""
        return workflow_context.selected_property_set_path

    @staticmethod
    def inherited_top_module(workflow_context: WorkflowContext) -> str:
        return workflow_context.top_module
