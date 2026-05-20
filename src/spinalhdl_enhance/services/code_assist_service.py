from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from spinalhdl_enhance.crew import VerilatorVerificationTool
from spinalhdl_enhance.domain.models import DesignSession, ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.services.full_pipeline_service import (
    FullPipelineRequest,
    FullPipelineResponse,
    FullPipelineService,
)
from spinalhdl_enhance.workflow_context import context_after_code_generate


@dataclass(frozen=True)
class QuickLintResult:
    passed: bool
    issue_count: int
    log: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "issue_count": self.issue_count,
            "log": self.log,
            "error": self.error,
        }


@dataclass(frozen=True)
class CodeAssistRequest:
    prompt: str
    output_dir: Path
    execution_config: ExecutionConfig
    session_id: str | None = None
    generate_testbench: bool = True


@dataclass(frozen=True)
class CodeAssistResponse:
    session_id: str
    run_id: str
    status: str
    artifact_id: str
    rtl_path: str
    verilog_path: str
    testbench_path: str
    design_session_path: str
    quick_lint: QuickLintResult
    result: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "status": self.status,
            "artifact_id": self.artifact_id,
            "rtl_path": self.rtl_path,
            "verilog_path": self.verilog_path,
            "testbench_path": self.testbench_path,
            "design_session_path": self.design_session_path,
            "quick_lint": self.quick_lint.to_dict(),
            "result": self.result,
        }


class CodeAssistService:
    def __init__(self, *, full_pipeline_service: FullPipelineService | None = None) -> None:
        self._full_pipeline_service = full_pipeline_service or FullPipelineService()

    def generate(self, request: CodeAssistRequest) -> CodeAssistResponse:
        cfg = request.execution_config.normalized()
        pipeline_response = self._full_pipeline_service.run(
            FullPipelineRequest(
                prompt=request.prompt,
                output_dir=request.output_dir,
                execution_config=cfg,
                session_id=request.session_id,
            )
        )
        quick_lint = self._run_quick_lint(pipeline_response, execution_config=cfg)
        response = CodeAssistResponse(
            session_id=pipeline_response.design_session.session_id,
            run_id=pipeline_response.design_session.run_id,
            status=self._result_status(pipeline_response.result),
            artifact_id="rtl_v1",
            rtl_path=self._artifact_path(pipeline_response.design_session, "rtl"),
            verilog_path=self._artifact_path(pipeline_response.design_session, "verilog"),
            testbench_path=(
                self._artifact_path(pipeline_response.design_session, "testbench")
                if request.generate_testbench
                else ""
            ),
            design_session_path=str(request.output_dir / "design_session.json"),
            quick_lint=quick_lint,
            result=pipeline_response.result,
        )
        session_service = DesignSessionService(request.output_dir)
        if session_service.load() is not None:
            session_service.set_workflow_context(
                context_after_code_generate(
                    session_service.get_workflow_context(),
                    session_id=response.session_id,
                    output_dir=request.output_dir,
                    verilog_path=response.verilog_path,
                    top_module=str(response.result.get("module_name", "") or ""),
                )
            )
        return response

    def _run_quick_lint(
        self,
        pipeline_response: FullPipelineResponse,
        *,
        execution_config: ExecutionConfig,
    ) -> QuickLintResult:
        result = pipeline_response.result
        module_name = str(result.get("module_name", "") or "GeneratedTop")
        verilog_code = str(result.get("verilog_code", "") or "")
        testbench_code = str(result.get("testbench_code", "") or "")
        if not verilog_code or not testbench_code:
            return QuickLintResult(passed=False, issue_count=1, error="Missing Verilog or testbench output.")

        if not execution_config.syntax_check:
            return QuickLintResult(passed=True, issue_count=0, log="Quick lint skipped by execution config.")

        passed, log, error = VerilatorVerificationTool.verify(
            verilog_code=verilog_code,
            testbench_code=testbench_code,
            module_name=module_name,
            syntax_check=True,
            run_simulation=False,
        )
        return QuickLintResult(
            passed=passed,
            issue_count=0 if passed else 1,
            log=log[:4000],
            error=error[:4000],
        )

    @staticmethod
    def _artifact_path(design_session: DesignSession, kind: str) -> str:
        for artifact in design_session.artifacts:
            if artifact.kind == kind:
                return artifact.path
        return ""

    @staticmethod
    def _result_status(result: dict[str, Any]) -> str:
        if bool(result.get("stopped")):
            return "stopped"
        if bool(result.get("success")):
            return "ok"
        return "failed"
