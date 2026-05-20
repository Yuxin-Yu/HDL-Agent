from __future__ import annotations

from dataclasses import dataclass, field
from difflib import unified_diff
import json
from pathlib import Path
import re
import shutil
import uuid
from typing import Any

from spinalhdl_enhance.adapters.equivalence_adapter import (
    EquivalenceResult,
    WeakEquivalenceAdapter,
)
from spinalhdl_enhance.adapters.lint_adapter import (
    LintRequest,
    NoopLintAdapter,
    VerilatorLintAdapter,
)
from spinalhdl_enhance.domain.models import (
    ArtifactVersion,
    DesignSession,
    ExecutionConfig,
    FixProposal,
    FixRun,
    LintIssue,
    LintRun,
)
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.utils.lint_rules import (
    LintFixCandidate,
    build_exemption_suggestion,
    build_fix_candidates,
    classify_issue,
    rule_summary_by_priority,
)
from spinalhdl_enhance.utils.shared import resolve_verilog_path
from spinalhdl_enhance.workflow_context import (
    WorkflowContext,
    context_after_lint_analyze,
    context_after_lint_fix,
)


@dataclass(frozen=True)
class LintAnalyzeRequest:
    output_dir: Path
    execution_config: ExecutionConfig
    session_id: str | None = None
    verilog_path: Path | None = None
    top_module: str = ""


@dataclass(frozen=True)
class LintAnalyzeResponse:
    session_id: str
    run_id: str
    status: str
    verilog_path: str
    lint_report_path: str
    issue_count: int
    summary: dict[str, int]
    priority_summary: dict[str, int] = field(default_factory=dict)
    issues: list[dict[str, Any]] = field(default_factory=list)
    fix_candidates: list[dict[str, Any]] = field(default_factory=list)
    exemption_suggestions: list[dict[str, Any]] = field(default_factory=list)
    design_session_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "status": self.status,
            "verilog_path": self.verilog_path,
            "lint_report_path": self.lint_report_path,
            "issue_count": self.issue_count,
            "summary": dict(self.summary),
            "priority_summary": dict(self.priority_summary),
            "issues": list(self.issues),
            "fix_candidates": list(self.fix_candidates),
            "exemption_suggestions": list(self.exemption_suggestions),
            "design_session_path": self.design_session_path,
        }


@dataclass(frozen=True)
class LintFixRequest:
    output_dir: Path
    execution_config: ExecutionConfig
    session_id: str | None = None
    verilog_path: Path | None = None
    top_module: str = ""
    selected_issue_ids: list[str] = field(default_factory=list)
    dry_run: bool = False


@dataclass(frozen=True)
class LintFixResponse:
    session_id: str
    run_id: str
    status: str
    original_verilog_path: str
    fixed_verilog_path: str
    lint_report_path: str
    validate_report_path: str
    fix_plan_path: str
    equivalence_path: str
    diff_path: str
    issue_count_before: int
    issue_count_after: int
    compile_passed: bool
    equivalence_passed: bool | None
    proposals: list[dict[str, Any]] = field(default_factory=list)
    diff_preview: str = ""
    design_session_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "status": self.status,
            "original_verilog_path": self.original_verilog_path,
            "fixed_verilog_path": self.fixed_verilog_path,
            "lint_report_path": self.lint_report_path,
            "validate_report_path": self.validate_report_path,
            "fix_plan_path": self.fix_plan_path,
            "equivalence_path": self.equivalence_path,
            "diff_path": self.diff_path,
            "issue_count_before": self.issue_count_before,
            "issue_count_after": self.issue_count_after,
            "compile_passed": self.compile_passed,
            "equivalence_passed": self.equivalence_passed,
            "proposals": list(self.proposals),
            "diff_preview": self.diff_preview,
            "design_session_path": self.design_session_path,
        }


class LintAssistService:
    def __init__(
        self,
        *,
        lint_adapter: VerilatorLintAdapter | None = None,
        equivalence_adapter: WeakEquivalenceAdapter | None = None,
        design_session_service_cls: type[DesignSessionService] = DesignSessionService,
    ) -> None:
        self._lint_adapter = lint_adapter or VerilatorLintAdapter()
        self._equivalence_adapter = equivalence_adapter or WeakEquivalenceAdapter()
        self._design_session_service_cls = design_session_service_cls

    def analyze(self, request: LintAnalyzeRequest) -> LintAnalyzeResponse:
        cfg = request.execution_config.normalized()
        session_service, design_session = self._load_or_create_session(
            output_dir=request.output_dir,
            session_id=request.session_id,
            execution_config=cfg,
        )
        verilog_path = resolve_verilog_path(
            request.output_dir,
            request.verilog_path,
            workflow_context=session_service.get_workflow_context(),
        )
        lint_run = self._lint_adapter.analyze(
            LintRequest(verilog_path=verilog_path, top_module=request.top_module)
        )
        lint_report_path = self._persist_lint_run(
            output_dir=request.output_dir,
            lint_run=lint_run,
            report_name="lint_report.json",
        )
        session_service.upsert_lint_run(lint_run)
        session_service.add_artifact(
            ArtifactVersion(
                artifact_id="lint_report_v1",
                kind="report",
                language="json",
                path=str(lint_report_path),
                source_stage="lint",
                source_iteration=design_session.current_iteration,
                version=1,
                metadata={"tool": lint_run.tool},
            )
        )

        issues_dict = [issue.to_dict() for issue in lint_run.issues]
        enriched_issues = self._enrich_issues_with_grading(issues_dict)

        priority_summary = rule_summary_by_priority(enriched_issues)
        fix_candidates_raw = build_fix_candidates(enriched_issues)
        fix_candidates = [
            {
                "issue_id": c.issue_id,
                "rule_id": c.rule_id,
                "auto_fixable": c.auto_fixable,
                "priority": c.priority,
                "fix_description": c.fix_description,
            }
            for c in fix_candidates_raw
        ]
        exemption_suggestions = [
            build_exemption_suggestion(
                issue.get("rule_id", ""),
                issue.get("message", ""),
                line=issue.get("line"),
            )
            for issue in enriched_issues
            if issue.get("can_exempt") or classify_issue(issue.get("rule_id", ""), issue.get("message", "")).exemption_candidate
        ]

        status = "ok" if lint_run.summary.get("error", 0) == 0 else "issues_found"
        session_service.set_status(
            status=("success" if status == "ok" else "failed"),
            current_stage="lint",
        )
        response = LintAnalyzeResponse(
            session_id=design_session.session_id,
            run_id=lint_run.run_id,
            status=status,
            verilog_path=str(verilog_path),
            lint_report_path=str(lint_report_path),
            issue_count=len(lint_run.issues),
            summary=lint_run.summary,
            priority_summary=priority_summary,
            issues=enriched_issues,
            fix_candidates=fix_candidates,
            exemption_suggestions=exemption_suggestions,
            design_session_path=str(request.output_dir / "design_session.json"),
        )
        session_service.set_workflow_context(
            context_after_lint_analyze(
                session_service.get_workflow_context(),
                session_id=response.session_id,
                output_dir=request.output_dir,
                verilog_path=response.verilog_path,
                top_module=request.top_module,
            )
        )
        return response

    def fix(self, request: LintFixRequest) -> LintFixResponse:
        cfg = request.execution_config.normalized()
        session_service, design_session = self._load_or_create_session(
            output_dir=request.output_dir,
            session_id=request.session_id,
            execution_config=cfg,
        )
        verilog_path = resolve_verilog_path(
            request.output_dir,
            request.verilog_path,
            workflow_context=session_service.get_workflow_context(),
        )
        initial_run = self._lint_adapter.analyze(
            LintRequest(verilog_path=verilog_path, top_module=request.top_module)
        )
        lint_report_path = self._persist_lint_run(
            output_dir=request.output_dir,
            lint_run=initial_run,
            report_name="lint_report.json",
        )
        session_service.upsert_lint_run(initial_run)
        session_service.add_artifact(
            ArtifactVersion(
                artifact_id="lint_report_v1",
                kind="report",
                language="json",
                path=str(lint_report_path),
                source_stage="lint",
                source_iteration=design_session.current_iteration,
                version=1,
                metadata={"tool": initial_run.tool},
            )
        )

        original_text = verilog_path.read_text(encoding="utf-8")

        # Filter issues if specific ones selected, otherwise fix all auto-fixable
        selected_ids = set(request.selected_issue_ids) if request.selected_issue_ids else None
        filtered_issues = initial_run.issues
        if selected_ids:
            filtered_issues = [i for i in initial_run.issues if i.issue_id in selected_ids]

        fixed_text, proposals = self._apply_auto_fixes(original_text, filtered_issues)
        fixed_verilog_path = request.output_dir / "lint" / "fixed.v"
        fixed_verilog_path.parent.mkdir(parents=True, exist_ok=True)

        if request.dry_run:
            diff_text = "\n".join(
                unified_diff(
                    original_text.splitlines(),
                    fixed_text.splitlines(),
                    fromfile=str(verilog_path),
                    tofile=str(fixed_verilog_path),
                    lineterm="",
                )
            )
            return LintFixResponse(
                session_id=design_session.session_id,
                run_id=uuid.uuid4().hex[:12],
                status="dry_run",
                original_verilog_path=str(verilog_path),
                fixed_verilog_path="",
                lint_report_path=str(lint_report_path),
                validate_report_path="",
                fix_plan_path="",
                equivalence_path="",
                diff_path="",
                issue_count_before=len(filtered_issues),
                issue_count_after=0,
                compile_passed=False,
                equivalence_passed=None,
                proposals=proposals,
                diff_preview=diff_text,
                design_session_path=str(request.output_dir / "design_session.json"),
            )

        fixed_verilog_path.write_text(fixed_text, encoding="utf-8")

        diff_text = "\n".join(
            unified_diff(
                original_text.splitlines(),
                fixed_text.splitlines(),
                fromfile=str(verilog_path),
                tofile=str(fixed_verilog_path),
                lineterm="",
            )
        )
        diff_path = request.output_dir / "lint" / "fixed.diff"
        diff_path.write_text(diff_text, encoding="utf-8")

        fix_run = FixRun(
            run_id=uuid.uuid4().hex[:12],
            proposals=[
                FixProposal(
                    proposal_id=proposal["proposal_id"],
                    issue_ids=proposal["issue_ids"],
                    risk_level=proposal["risk_level"],
                    rationale=proposal["rationale"],
                    diff_path=str(diff_path),
                    applied=proposal["applied"],
                )
                for proposal in proposals
            ],
        )
        fix_plan_path = request.output_dir / "lint" / "fix_plan.json"
        fix_plan_path.write_text(json.dumps(fix_run.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        post_run = self._lint_adapter.analyze(
            LintRequest(verilog_path=fixed_verilog_path, top_module=request.top_module)
        )
        validate_report_path = self._persist_lint_run(
            output_dir=request.output_dir,
            lint_run=post_run,
            report_name="validate_report.json",
        )
        compile_passed = post_run.summary.get("error", 0) == 0
        eq_result = self._equivalence_adapter.check(
            before=verilog_path,
            after=fixed_verilog_path,
            top=request.top_module,
        )
        equivalence_path = request.output_dir / "lint" / "equivalence.json"
        equivalence_path.write_text(json.dumps(eq_result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        fix_run.compile_passed = compile_passed
        fix_run.equivalence_passed = eq_result.passed
        fix_run.formal_crosscheck_passed = None
        fix_plan_path.write_text(json.dumps(fix_run.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        session_service.upsert_lint_run(post_run)
        session_service.upsert_fix_run(fix_run)
        session_service.add_artifact(
            ArtifactVersion(
                artifact_id="fixed_verilog_v2",
                kind="verilog",
                language="verilog",
                path=str(fixed_verilog_path),
                source_stage="lint_fix",
                source_iteration=design_session.current_iteration,
                version=2,
                metadata={"source_path": str(verilog_path)},
            )
        )
        for artifact_id, path_text in [
            ("fix_plan_v1", str(fix_plan_path)),
            ("lint_validate_v1", str(validate_report_path)),
            ("equivalence_v1", str(equivalence_path)),
        ]:
            session_service.add_artifact(
                ArtifactVersion(
                    artifact_id=artifact_id,
                    kind="report",
                    language="json",
                    path=path_text,
                    source_stage="lint_fix",
                    source_iteration=design_session.current_iteration,
                    version=1,
                    metadata={},
                )
            )
        session_service.set_status(
            status=("success" if compile_passed else "failed"),
            current_stage="lint_fix",
        )

        if compile_passed:
            promoted_path = request.output_dir / "artifacts" / "verilog" / "final_fixed.v"
            promoted_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(fixed_verilog_path, promoted_path)

        response = LintFixResponse(
            session_id=design_session.session_id,
            run_id=fix_run.run_id,
            status=("ok" if compile_passed else "issues_remaining"),
            original_verilog_path=str(verilog_path),
            fixed_verilog_path=str(fixed_verilog_path),
            lint_report_path=str(lint_report_path),
            validate_report_path=str(validate_report_path),
            fix_plan_path=str(fix_plan_path),
            equivalence_path=str(equivalence_path),
            diff_path=str(diff_path),
            issue_count_before=len(filtered_issues),
            issue_count_after=len(post_run.issues),
            compile_passed=compile_passed,
            equivalence_passed=eq_result.passed,
            proposals=[proposal.to_dict() for proposal in fix_run.proposals],
            diff_preview=diff_text[:8000],
            design_session_path=str(request.output_dir / "design_session.json"),
        )
        session_service.set_workflow_context(
            context_after_lint_fix(
                session_service.get_workflow_context(),
                session_id=response.session_id,
                output_dir=request.output_dir,
                verilog_path=(
                    response.fixed_verilog_path
                    if compile_passed
                    else response.original_verilog_path
                ),
                top_module=request.top_module,
                compile_passed=compile_passed,
            )
        )
        return response

    def _load_or_create_session(
        self,
        *,
        output_dir: Path,
        session_id: str | None,
        execution_config: ExecutionConfig,
    ) -> tuple[DesignSessionService, DesignSession]:
        service = self._design_session_service_cls(output_dir)
        design_session = service.load()
        if design_session is not None:
            return service, design_session

        fallback_session_id = (session_id or uuid.uuid4().hex[:12]).strip()
        design_session = service.create(
            prompt="",
            run_id=fallback_session_id,
            session_id=fallback_session_id,
            execution_config=execution_config,
            workflow={},
        )
        return service, design_session

    @staticmethod
    def _persist_lint_run(output_dir: Path, lint_run: LintRun, report_name: str) -> Path:
        report_path = output_dir / "lint" / report_name
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(lint_run.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return report_path

    @staticmethod
    def _enrich_issues_with_grading(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
        enriched: list[dict[str, Any]] = []
        for issue in issues:
            rule_id = issue.get("rule_id", "")
            message = issue.get("message", "")
            grade = classify_issue(rule_id, message)
            enriched.append({
                **issue,
                "priority": grade.priority,
                "category": grade.category,
                "auto_fixable": grade.auto_fixable,
                "exemption_candidate": grade.exemption_candidate,
                "requires_review": grade.requires_review,
                "rule_description": grade.description,
            })
        return enriched

    @staticmethod
    def _apply_auto_fixes(
        original_text: str,
        issues: list[LintIssue],
    ) -> tuple[str, list[dict[str, Any]]]:
        fixed_text = original_text
        proposals: list[dict[str, Any]] = []
        applied_rules: set[str] = set()

        for issue in issues:
            if not issue.can_auto_fix or issue.rule_id in applied_rules:
                continue
            before = fixed_text

            if issue.rule_id == "trailing_comma_port_list":
                fixed_text = fixed_text.replace(", );", " );")
                fixed_text = fixed_text.replace(",);", ");")
                fixed_text = re.sub(r",(\s*\)\s*;)", r"\1", fixed_text)
            elif issue.rule_id == "duplicate_semicolon":
                while ";;" in fixed_text:
                    fixed_text = fixed_text.replace(";;", ";")
            elif issue.rule_id == "missing_endmodule":
                if not re.search(r"\bendmodule\b", fixed_text):
                    fixed_text = fixed_text.rstrip() + "\nendmodule\n"
            elif issue.rule_id == "empty_assign_rhs":
                fixed_text = fixed_text.replace("= ;", "= 1'b0;")
                fixed_text = fixed_text.replace("=;", "= 1'b0;")
            elif issue.rule_id == "unused_signal":
                continue
            else:
                continue

            applied = fixed_text != before
            applied_rules.add(issue.rule_id)
            grade = classify_issue(issue.rule_id, issue.message)
            proposals.append({
                "proposal_id": uuid.uuid4().hex[:12],
                "issue_ids": [issue.issue_id],
                "risk_level": grade.priority,
                "rationale": issue.suggestion or issue.message,
                "applied": applied,
            })

        return fixed_text, proposals
