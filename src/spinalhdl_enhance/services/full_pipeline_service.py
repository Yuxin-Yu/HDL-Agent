from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from spinalhdl_enhance.crew import SpinalHDLCodeGeneratorOrchestrator
from spinalhdl_enhance.domain.models import DesignSession, ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService


@dataclass(frozen=True)
class FullPipelineRequest:
    prompt: str
    output_dir: Path
    execution_config: ExecutionConfig
    session_id: str | None = None


@dataclass(frozen=True)
class FullPipelineResponse:
    result: dict[str, Any]
    design_session: DesignSession
    output_dir: Path


class FullPipelineService:
    def __init__(
        self,
        *,
        orchestrator_cls: type[SpinalHDLCodeGeneratorOrchestrator] = SpinalHDLCodeGeneratorOrchestrator,
        design_session_service_cls: type[DesignSessionService] = DesignSessionService,
    ) -> None:
        self._orchestrator_cls = orchestrator_cls
        self._design_session_service_cls = design_session_service_cls

    def run(
        self,
        request: FullPipelineRequest,
        *,
        status_callback: Callable[[str, dict[str, Any]], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> FullPipelineResponse:
        cfg = request.execution_config.normalized()
        design_sessions = self._design_session_service_cls(request.output_dir)

        def _on_status(event: str, payload: dict[str, Any]) -> None:
            design_sessions.apply_event(event, payload)
            if status_callback is not None:
                status_callback(event, payload)

        orchestrator = self._orchestrator_cls(
            max_iterations=cfg.max_iterations,
            output_dir=str(request.output_dir),
            status_callback=_on_status,
            should_stop=should_stop,
            execution_config=cfg,
        )
        design_sessions.create(
            prompt=request.prompt,
            run_id=orchestrator.run_id,
            session_id=request.session_id,
            execution_config=cfg,
            workflow=orchestrator.workflow.to_dict(),
        )
        result = orchestrator.run(request.prompt)
        design_session = design_sessions.finalize_from_pipeline_result(result, execution_config=cfg)
        return FullPipelineResponse(
            result=result,
            design_session=design_session,
            output_dir=request.output_dir,
        )
