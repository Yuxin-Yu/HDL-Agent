from __future__ import annotations

import dataclasses
import json
import time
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
        subtasks = self._split_large_or_structured_prompt(request.prompt)
        if len(subtasks) > 1:
            return self._generate_multi_task(request, cfg, subtasks)
        prompt = subtasks[0] if subtasks else request.prompt
        return self._generate_single(request, cfg, prompt)

    def _generate_single(
        self,
        request: CodeAssistRequest,
        cfg: ExecutionConfig,
        prompt: str,
    ) -> CodeAssistResponse:
        pipeline_response = self._full_pipeline_service.run(
            FullPipelineRequest(
                prompt=prompt,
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

    def _split_large_or_structured_prompt(self, prompt: str) -> list[str]:
        from spinalhdl_enhance.services.multi_task_service import (
            LARGE_PROMPT_THRESHOLD,
            STRUCTURED_MARKDOWN_MIN_HEADINGS,
            _extract_markdown_headings,
            analyze_and_split_tasks,
        )

        headings = _extract_markdown_headings(prompt)
        if len(prompt) <= LARGE_PROMPT_THRESHOLD and len(headings) < STRUCTURED_MARKDOWN_MIN_HEADINGS:
            return [prompt]
        try:
            return analyze_and_split_tasks(prompt)
        except Exception:
            return [prompt]

    def _generate_multi_task(
        self,
        request: CodeAssistRequest,
        cfg: ExecutionConfig,
        subtasks: list[str],
    ) -> CodeAssistResponse:
        from spinalhdl_enhance.services.multi_task_service import (
            build_subtask_prompt,
            extract_expected_module_name,
            is_explicit_passthrough_task,
            is_trivial_generatedtop_passthrough,
            temporary_multi_task_env,
        )

        request.output_dir.mkdir(parents=True, exist_ok=True)
        start_time = time.time()
        subtask_results: list[dict[str, Any]] = []

        for index, subtask in enumerate(subtasks, start=1):
            subtask_dir = request.output_dir / f"subtask_{index:02d}"
            subtask_dir.mkdir(parents=True, exist_ok=True)
            subtask_cfg = cfg
            if subtask_cfg.max_iterations > 3:
                subtask_cfg = dataclasses.replace(cfg, max_iterations=3)
            subtask_prompt = build_subtask_prompt(request.prompt, subtask)
            subtask_start = time.time()
            try:
                subtask_session_id = (
                    f"{request.session_id}_subtask_{index:02d}"
                    if request.session_id
                    else None
                )
                with temporary_multi_task_env():
                    pipeline_response = self._full_pipeline_service.run(
                        FullPipelineRequest(
                            prompt=subtask_prompt,
                            output_dir=subtask_dir,
                            execution_config=subtask_cfg,
                            session_id=subtask_session_id,
                        )
                    )
                result = pipeline_response.result
                validation_error = self._validate_multi_task_subtask_result(
                    cfg=cfg,
                    task_prompt=subtask_prompt,
                    result=result,
                    expected_module=(
                        extract_expected_module_name(subtask_prompt)
                        or extract_expected_module_name(subtask)
                    ),
                    is_explicit_passthrough=is_explicit_passthrough_task(subtask_prompt),
                    is_trivial_passthrough=is_trivial_generatedtop_passthrough,
                )
                if validation_error:
                    result = dict(result)
                    result["success"] = False
                    result["feedback"] = (
                        f"{validation_error}\n"
                        f"{str(result.get('feedback', '') or '').strip()}"
                    ).strip()
                subtask_results.append(
                    {
                        "subtask_index": index,
                        "prompt": subtask,
                        "success": bool(result.get("success")),
                        "iterations": int(result.get("iterations", 0) or 0),
                        "time_seconds": time.time() - subtask_start,
                        "output_dir": str(subtask_dir),
                        "result": result,
                        "error": None,
                    }
                )
            except Exception as exc:
                subtask_results.append(
                    {
                        "subtask_index": index,
                        "prompt": subtask,
                        "success": False,
                        "iterations": 0,
                        "time_seconds": time.time() - subtask_start,
                        "output_dir": str(subtask_dir),
                        "result": None,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

        aggregate_result = self._build_multi_task_result(
            request=request,
            cfg=cfg,
            subtask_results=subtask_results,
            overall_time=time.time() - start_time,
        )
        paths = self._persist_multi_task_artifacts(request.output_dir, aggregate_result, cfg)
        failed_count = sum(1 for item in subtask_results if not bool(item.get("success")))
        quick_lint = QuickLintResult(
            passed=failed_count == 0,
            issue_count=failed_count,
            log=f"Multi-task Code Assist completed {len(subtask_results) - failed_count}/{len(subtask_results)} subtasks.",
            error="" if failed_count == 0 else f"{failed_count} subtask(s) failed.",
        )
        self._create_multi_task_design_session(request, cfg, aggregate_result)

        return CodeAssistResponse(
            session_id=request.session_id or str(aggregate_result.get("run_id", "multi_task")),
            run_id=str(aggregate_result.get("run_id", "multi_task")),
            status="ok" if bool(aggregate_result.get("success")) else "failed",
            artifact_id="rtl_multi",
            rtl_path=paths["rtl_path"],
            verilog_path=paths["verilog_path"],
            testbench_path=paths["testbench_path"] if request.generate_testbench else "",
            design_session_path=str(request.output_dir / "design_session.json"),
            quick_lint=quick_lint,
            result=aggregate_result,
        )

    @staticmethod
    def _validate_multi_task_subtask_result(
        *,
        cfg: ExecutionConfig,
        task_prompt: str,
        result: dict[str, Any],
        expected_module: str,
        is_explicit_passthrough: bool,
        is_trivial_passthrough,
    ) -> str:
        if cfg.hdl_target != "verilog":
            return ""
        verilog_code = str(result.get("verilog_code", "") or result.get("source_code", "") or "")
        if not verilog_code:
            return "Subtask did not produce Verilog code."
        if is_trivial_passthrough(verilog_code) and not is_explicit_passthrough:
            return "Rejected placeholder Verilog: GeneratedTop din/dout passthrough is not the requested design."
        actual_module = str(result.get("module_name", "") or "")
        if expected_module and actual_module and actual_module != expected_module:
            return (
                f"Generated module `{actual_module}` does not match required "
                f"module `{expected_module}` from the referenced section."
            )
        if expected_module and expected_module not in verilog_code:
            return f"Generated Verilog does not define required module `{expected_module}`."
        return ""

    def _build_multi_task_result(
        self,
        *,
        request: CodeAssistRequest,
        cfg: ExecutionConfig,
        subtask_results: list[dict[str, Any]],
        overall_time: float,
    ) -> dict[str, Any]:
        success_count = sum(1 for item in subtask_results if bool(item.get("success")))
        failed = [item for item in subtask_results if not bool(item.get("success"))]
        total_iterations = sum(int(item.get("iterations", 0) or 0) for item in subtask_results)
        feedback_lines = [
            f"Multi-task Code Assist completed: {success_count}/{len(subtask_results)} subtasks succeeded.",
            f"Overall execution time: {overall_time:.2f} seconds.",
        ]
        for item in failed:
            reason = item.get("error")
            result = item.get("result")
            if not reason and isinstance(result, dict):
                reason = str(result.get("feedback", "") or "Subtask failed.")
            feedback_lines.append(f"Subtask {item.get('subtask_index')} failed: {reason}")

        return {
            "success": success_count == len(subtask_results),
            "stopped": False,
            "iterations": total_iterations,
            "run_id": request.session_id or "multi_task_code_assist",
            "output_dir": str(request.output_dir),
            "agent_name": cfg.agent_name,
            "hdl_target": cfg.hdl_target,
            "prompt": request.prompt,
            "module_name": "multi_task",
            "topics": [],
            "source_code": self._join_subtask_field(subtask_results, "source_code", cfg=cfg),
            "spinalhdl_code": self._join_subtask_field(subtask_results, "spinalhdl_code", cfg=cfg),
            "verilog_code": self._join_subtask_field(subtask_results, "verilog_code", cfg=cfg),
            "testbench_code": self._join_subtask_field(subtask_results, "testbench_code", cfg=cfg),
            "feedback": "\n".join(feedback_lines),
            "simulation_output": self._join_subtask_field(subtask_results, "simulation_output", cfg=cfg),
            "records": [],
            "is_multi_task": True,
            "task_count": len(subtask_results),
            "subtask_results": subtask_results,
        }

    def _persist_multi_task_artifacts(
        self,
        output_dir: Path,
        result: dict[str, Any],
        cfg: ExecutionConfig,
    ) -> dict[str, str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        source_code = str(result.get("source_code", "") or result.get("spinalhdl_code", "") or "")
        source_path = output_dir / ("final_src.v" if cfg.hdl_target == "verilog" else "final.scala")
        verilog_path = output_dir / "final.v"
        testbench_path = output_dir / "final_tb.v"
        if source_code:
            source_path.write_text(source_code, encoding="utf-8")
        verilog_path.write_text(str(result.get("verilog_code", "") or ""), encoding="utf-8")
        testbench_path.write_text(str(result.get("testbench_code", "") or ""), encoding="utf-8")
        (output_dir / "pipeline_result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        report_lines = [
            "# Multi-Task Code Assist Summary",
            "",
            f"- Total Tasks: {result.get('task_count', 0)}",
            f"- Success: {result.get('success')}",
            f"- Iterations: {result.get('iterations')}",
            "",
            "## Feedback",
            "",
            str(result.get("feedback", "") or "N/A"),
        ]
        (output_dir / "multi_task_summary_report.md").write_text(
            "\n".join(report_lines),
            encoding="utf-8",
        )
        return {
            "rtl_path": str(source_path),
            "verilog_path": str(verilog_path),
            "testbench_path": str(testbench_path),
        }

    def _create_multi_task_design_session(
        self,
        request: CodeAssistRequest,
        cfg: ExecutionConfig,
        result: dict[str, Any],
    ) -> None:
        session_service = DesignSessionService(request.output_dir)
        session_service.create(
            prompt=request.prompt,
            run_id=str(result.get("run_id", "multi_task_code_assist")),
            session_id=request.session_id,
            execution_config=cfg,
            workflow={},
        )
        session_service.finalize_from_pipeline_result(result, execution_config=cfg)
        session_service.set_workflow_context(
            context_after_code_generate(
                session_service.get_workflow_context(),
                session_id=request.session_id or str(result.get("run_id", "multi_task_code_assist")),
                output_dir=request.output_dir,
                verilog_path=str(request.output_dir / "final.v"),
                top_module=str(result.get("module_name", "") or "multi_task"),
            )
        )

    @staticmethod
    def _join_subtask_field(
        subtask_results: list[dict[str, Any]],
        field_name: str,
        *,
        cfg: ExecutionConfig,
    ) -> str:
        language = "verilog" if field_name in {"verilog_code", "testbench_code"} or cfg.hdl_target == "verilog" else ""
        sections: list[str] = []
        for item in subtask_results:
            result = item.get("result")
            if not isinstance(result, dict):
                continue
            value = str(result.get(field_name, "") or "")
            if not value and field_name == "source_code":
                value = str(result.get("spinalhdl_code", "") or "")
            if not value:
                continue
            index = int(item.get("subtask_index", 0) or 0)
            prompt = str(item.get("prompt", "") or "").splitlines()[0][:120]
            header = (
                f"// ===== Subtask {index}: {prompt} ====="
                if language == "verilog"
                else f"===== Subtask {index}: {prompt} ====="
            )
            sections.append(f"{header}\n{value}")
        return "\n\n".join(sections)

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
