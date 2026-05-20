from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any, Mapping

from spinalhdl_enhance.domain.models import (
    ArtifactVersion,
    DesignSession,
    ExecutionConfig,
    FixRun,
    LintRun,
    PropertyRun,
    VerificationRun,
)
from spinalhdl_enhance.workflow_context import (
    WorkflowContext,
    workflow_context_from_session_workflow,
    workflow_context_into_session_workflow,
)


def _stage_from_step(step: str) -> str:
    text = (step or "").lower()
    if "preparing prompt" in text:
        return "prepare"
    if "extracting prompt topics" in text:
        return "topics"
    if "retrieving rag mcp" in text or "context snippets" in text:
        return "context"
    if "generating" in text and "source" in text:
        return "generate"
    if "testbench" in text:
        return "testbench"
    if "syntax" in text:
        return "syntax"
    if "simulation" in text:
        return "sim"
    if "analyzing verification failure" in text:
        return "analyze"
    if "verilog" in text or "conversion" in text:
        return "convert"
    return "idle"


class DesignSessionService:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.session_path = self.output_dir / "design_session.json"
        self._session: DesignSession | None = None

    @property
    def session(self) -> DesignSession | None:
        return self._session

    def load(self) -> DesignSession | None:
        if not self.session_path.exists():
            return None
        payload = json.loads(self.session_path.read_text(encoding="utf-8"))
        self._session = DesignSession.from_dict(payload)
        return self._session

    def create(
        self,
        *,
        prompt: str,
        run_id: str,
        execution_config: ExecutionConfig,
        workflow: Mapping[str, Any],
        session_id: str | None = None,
        project_id: str | None = None,
    ) -> DesignSession:
        cfg = execution_config.normalized()
        self._ensure_standard_dirs()
        shared_context = WorkflowContext(
            session_id=(session_id or run_id).strip() or run_id,
            output_dir=str(self.output_dir.resolve()),
        )
        self._session = DesignSession(
            session_id=(session_id or run_id).strip() or run_id,
            run_id=run_id,
            project_id=project_id,
            prompt=prompt,
            hdl_target=cfg.hdl_target,
            status="running",
            current_stage="prepare",
            current_iteration=0,
            max_iterations=cfg.max_iterations,
            workflow={
                "workflow": dict(workflow),
                "execution_config": cfg.to_dict(),
                "shared_context": shared_context.to_dict(),
            },
        )
        self.persist()
        return self._session

    def apply_event(self, event: str, payload: Mapping[str, Any]) -> None:
        if self._session is None:
            return
        if event == "run_start":
            self._session.status = "running"
        elif event == "step":
            self._session.current_stage = _stage_from_step(str(payload.get("step", "") or ""))
            self._session.status = "running"
        elif event == "iteration_start":
            self._session.current_iteration = int(payload.get("iteration", self._session.current_iteration) or 0)
            self._session.status = "running"
        elif event == "run_success":
            self._session.status = "success"
            self._session.current_stage = "done"
        elif event == "run_failed":
            self._session.status = "failed"
        elif event == "run_stopped":
            self._session.status = "stopped"
        self._session.touch()
        self.persist()

    def finalize_from_pipeline_result(
        self,
        result: Mapping[str, Any],
        *,
        execution_config: ExecutionConfig,
    ) -> DesignSession:
        if self._session is None:
            raise RuntimeError("Design session must be created before finalization.")

        self._session.current_iteration = int(result.get("iterations", self._session.current_iteration) or 0)
        if bool(result.get("stopped")):
            self._session.status = "stopped"
            self._session.current_stage = "stopped"
        elif bool(result.get("success")):
            self._session.status = "success"
            self._session.current_stage = "done"
        else:
            self._session.status = "failed"

        self._session.artifacts = self._collect_artifacts(result)
        self._session.verification_runs = self._collect_verification_runs(result, execution_config=execution_config)
        self._session.touch()
        self.persist()
        return self._session

    def persist(self) -> None:
        if self._session is None:
            return
        self.session_path.write_text(
            json.dumps(self._session.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def upsert_lint_run(self, lint_run: LintRun) -> None:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before updating lint runs.")
        self._session.lint_runs = [
            run for run in self._session.lint_runs
            if run.run_id != lint_run.run_id
        ]
        self._session.lint_runs.append(lint_run)
        self._session.touch()
        self.persist()

    def upsert_fix_run(self, fix_run: FixRun) -> None:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before updating fix runs.")
        self._session.fix_runs = [
            run for run in self._session.fix_runs
            if run.run_id != fix_run.run_id
        ]
        self._session.fix_runs.append(fix_run)
        self._session.touch()
        self.persist()

    def upsert_property_run(self, property_run: PropertyRun) -> None:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before updating property runs.")
        self._session.property_runs = [
            run for run in self._session.property_runs
            if run.run_id != property_run.run_id
        ]
        self._session.property_runs.append(property_run)
        self._session.touch()
        self.persist()

    def add_artifact(self, artifact: ArtifactVersion) -> None:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before updating artifacts.")
        self._session.artifacts = [
            item for item in self._session.artifacts
            if item.artifact_id != artifact.artifact_id
        ]
        self._session.artifacts.append(artifact)
        self._session.touch()
        self.persist()

    def set_status(self, *, status: str | None = None, current_stage: str | None = None) -> None:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before updating status.")
        if status is not None:
            self._session.status = status
        if current_stage is not None:
            self._session.current_stage = current_stage
        self._session.touch()
        self.persist()

    def get_workflow_context(self) -> WorkflowContext:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before reading workflow context.")
        return workflow_context_from_session_workflow(self._session.workflow)

    def set_workflow_context(self, workflow_context: WorkflowContext) -> None:
        if self._session is None:
            raise RuntimeError("Design session must be loaded before updating workflow context.")
        self._session.workflow = workflow_context_into_session_workflow(
            self._session.workflow,
            workflow_context,
        )
        self._session.touch()
        self.persist()

    def _ensure_standard_dirs(self) -> None:
        for rel_path in [
            "artifacts/rtl",
            "artifacts/verilog",
            "artifacts/testbench",
            "artifacts/properties",
            "artifacts/reports",
            "lint",
            "property",
        ]:
            (self.output_dir / rel_path).mkdir(parents=True, exist_ok=True)

    def _collect_artifacts(self, result: Mapping[str, Any]) -> list[ArtifactVersion]:
        self._ensure_standard_dirs()
        artifacts: list[ArtifactVersion] = []
        iteration = int(result.get("iterations", 0) or 0)

        def _append_artifact(
            *,
            artifact_id: str,
            kind: str,
            language: str,
            source_path: Path,
            target_path: Path,
            source_stage: str,
        ) -> None:
            if not source_path.exists():
                return
            target_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source_path, target_path)
            artifacts.append(
                ArtifactVersion(
                    artifact_id=artifact_id,
                    kind=kind,
                    language=language,
                    path=str(target_path),
                    source_stage=source_stage,
                    source_iteration=iteration,
                    version=1,
                    metadata={"source_path": str(source_path)},
                )
            )

        _append_artifact(
            artifact_id="rtl_v1",
            kind="rtl",
            language="scala",
            source_path=self.output_dir / "final.scala",
            target_path=self.output_dir / "artifacts" / "rtl" / "final.scala",
            source_stage="generate",
        )
        _append_artifact(
            artifact_id="rtl_verilog_v1",
            kind="rtl",
            language="verilog",
            source_path=self.output_dir / "final_src.v",
            target_path=self.output_dir / "artifacts" / "rtl" / "final_src.v",
            source_stage="generate",
        )
        _append_artifact(
            artifact_id="verilog_v1",
            kind="verilog",
            language="verilog",
            source_path=self.output_dir / "final.v",
            target_path=self.output_dir / "artifacts" / "verilog" / "final.v",
            source_stage="convert",
        )
        _append_artifact(
            artifact_id="testbench_v1",
            kind="testbench",
            language="verilog",
            source_path=self.output_dir / "final_tb.v",
            target_path=self.output_dir / "artifacts" / "testbench" / "final_tb.v",
            source_stage="testbench",
        )

        for report_name in [
            "generation_report.md",
            "pipeline_result.json",
            "handoff_summary.json",
            "run_manifest.json",
            "run_session.json",
        ]:
            _append_artifact(
                artifact_id=f"report_{report_name}",
                kind="report",
                language="json" if report_name.endswith(".json") else "markdown",
                source_path=self.output_dir / report_name,
                target_path=self.output_dir / "artifacts" / "reports" / report_name,
                source_stage="report",
            )

        return artifacts

    def _collect_verification_runs(
        self,
        result: Mapping[str, Any],
        *,
        execution_config: ExecutionConfig,
    ) -> list[VerificationRun]:
        runs: list[VerificationRun] = []
        for record in result.get("records", []):
            if not isinstance(record, dict):
                continue
            iteration = int(record.get("iteration", 0) or 0)
            verification_success = bool(record.get("verification_success"))
            failure_type = str(record.get("failure_type", "") or "")
            status = "passed" if verification_success else (failure_type or "failed")
            runs.append(
                VerificationRun(
                    run_id=f"{self._session.run_id}-verify-{iteration:02d}",
                    tool="verilator",
                    status=status,
                    iteration=iteration,
                    syntax_passed=bool(record.get("conversion_success")),
                    simulation_passed=(verification_success if execution_config.simulation else None),
                    error=str(record.get("error", "") or ""),
                    output_preview=str(record.get("simulation_output", "") or "")[:2000],
                    metadata={
                        "module_name": str(record.get("module_name", "") or ""),
                        "source_path": str(record.get("source_path", "") or ""),
                        "verilog_path": str(record.get("verilog_path", "") or ""),
                        "testbench_path": str(record.get("testbench_path", "") or ""),
                    },
                )
            )
        return runs
