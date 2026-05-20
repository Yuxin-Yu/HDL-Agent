from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import os
from typing import Any, Mapping


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_hdl_target(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value in {"spinal", "spinalhdl", "spinal-hdl"}:
        return "spinalhdl"
    if value in {"verilog", "systemverilog", "sv"}:
        return "verilog"
    if value in {"chisel", "chisel3"}:
        return "chisel"
    return "spinalhdl"


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return default


def _coerce_int(value: Any, default: int, minimum: int = 1, maximum: int = 20) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


@dataclass(frozen=True)
class ExecutionConfig:
    hdl_target: str = "spinalhdl"
    max_iterations: int = 3
    syntax_check: bool = True
    simulation: bool = True
    waveform: bool = True
    workflow_file: str | None = None
    agent_name: str = "HDLAgent"
    enable_status_ui: bool = False

    def normalized(self) -> "ExecutionConfig":
        workflow_file = (self.workflow_file or "").strip() or None
        agent_name = (self.agent_name or "").strip() or "HDLAgent"
        return ExecutionConfig(
            hdl_target=_normalize_hdl_target(self.hdl_target),
            max_iterations=_coerce_int(self.max_iterations, 3),
            syntax_check=_coerce_bool(self.syntax_check, True),
            simulation=_coerce_bool(self.simulation, True),
            waveform=_coerce_bool(self.waveform, True),
            workflow_file=workflow_file,
            agent_name=agent_name,
            enable_status_ui=_coerce_bool(self.enable_status_ui, False),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_env_patch(self) -> dict[str, str]:
        normalized = self.normalized()
        patch = {
            "HDL_TARGET": normalized.hdl_target,
            "MAX_ITERATIONS": str(normalized.max_iterations),
            "ENABLE_VERILATOR_SYNTAX_CHECK": "1" if normalized.syntax_check else "0",
            "ENABLE_VERILATOR_SIMULATION": "1" if normalized.simulation else "0",
            "ENABLE_WAVEFORM": "1" if normalized.waveform else "0",
            "HDL_AGENT_STATUS_UI": "1" if normalized.enable_status_ui else "0",
            "HDL_AGENT_NAME": normalized.agent_name,
        }
        if normalized.workflow_file:
            patch["SPINALHDL_WORKFLOW_FILE"] = normalized.workflow_file
        return patch

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "ExecutionConfig":
        env = environ or os.environ
        return cls(
            hdl_target=str(env.get("HDL_TARGET", "spinalhdl")),
            max_iterations=_coerce_int(env.get("MAX_ITERATIONS", "3"), 3),
            syntax_check=_coerce_bool(env.get("ENABLE_VERILATOR_SYNTAX_CHECK", "1"), True),
            simulation=_coerce_bool(env.get("ENABLE_VERILATOR_SIMULATION", "1"), True),
            waveform=_coerce_bool(env.get("ENABLE_WAVEFORM", "1"), True),
            workflow_file=(str(env.get("SPINALHDL_WORKFLOW_FILE", "")).strip() or None),
            agent_name=str(env.get("HDL_AGENT_NAME", "HDLAgent")),
            enable_status_ui=_coerce_bool(env.get("HDL_AGENT_STATUS_UI", "0"), False),
        ).normalized()


@dataclass
class ArtifactVersion:
    artifact_id: str
    kind: str
    language: str
    path: str
    source_stage: str
    source_iteration: int
    version: int
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ArtifactVersion":
        return cls(
            artifact_id=str(data.get("artifact_id", "") or ""),
            kind=str(data.get("kind", "") or ""),
            language=str(data.get("language", "") or ""),
            path=str(data.get("path", "") or ""),
            source_stage=str(data.get("source_stage", "") or ""),
            source_iteration=int(data.get("source_iteration", 0) or 0),
            version=int(data.get("version", 1) or 1),
            metadata=dict(data.get("metadata", {}) or {}),
        )


@dataclass
class LintIssue:
    issue_id: str
    rule_id: str
    severity: str
    category: str
    file_path: str
    line: int | None
    column: int | None
    message: str
    suggestion: str
    can_auto_fix: bool
    can_exempt: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LintIssue":
        return cls(
            issue_id=str(data.get("issue_id", "") or ""),
            rule_id=str(data.get("rule_id", "") or ""),
            severity=str(data.get("severity", "") or ""),
            category=str(data.get("category", "") or ""),
            file_path=str(data.get("file_path", "") or ""),
            line=(int(data["line"]) if data.get("line") is not None else None),
            column=(int(data["column"]) if data.get("column") is not None else None),
            message=str(data.get("message", "") or ""),
            suggestion=str(data.get("suggestion", "") or ""),
            can_auto_fix=bool(data.get("can_auto_fix", False)),
            can_exempt=bool(data.get("can_exempt", False)),
        )


@dataclass
class LintRun:
    run_id: str
    tool: str
    status: str
    issues: list[LintIssue] = field(default_factory=list)
    summary: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["issues"] = [issue.to_dict() for issue in self.issues]
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LintRun":
        return cls(
            run_id=str(data.get("run_id", "") or ""),
            tool=str(data.get("tool", "") or ""),
            status=str(data.get("status", "") or ""),
            issues=[
                LintIssue.from_dict(item)
                for item in data.get("issues", [])
                if isinstance(item, Mapping)
            ],
            summary={str(k): int(v) for k, v in dict(data.get("summary", {}) or {}).items()},
        )


@dataclass
class FixProposal:
    proposal_id: str
    issue_ids: list[str]
    risk_level: str
    rationale: str
    diff_path: str
    applied: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "FixProposal":
        return cls(
            proposal_id=str(data.get("proposal_id", "") or ""),
            issue_ids=[str(item) for item in data.get("issue_ids", []) if str(item)],
            risk_level=str(data.get("risk_level", "") or ""),
            rationale=str(data.get("rationale", "") or ""),
            diff_path=str(data.get("diff_path", "") or ""),
            applied=bool(data.get("applied", False)),
        )


@dataclass
class FixRun:
    run_id: str
    proposals: list[FixProposal] = field(default_factory=list)
    compile_passed: bool = False
    equivalence_passed: bool | None = None
    formal_crosscheck_passed: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["proposals"] = [proposal.to_dict() for proposal in self.proposals]
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "FixRun":
        return cls(
            run_id=str(data.get("run_id", "") or ""),
            proposals=[
                FixProposal.from_dict(item)
                for item in data.get("proposals", [])
                if isinstance(item, Mapping)
            ],
            compile_passed=bool(data.get("compile_passed", False)),
            equivalence_passed=data.get("equivalence_passed"),
            formal_crosscheck_passed=data.get("formal_crosscheck_passed"),
        )


@dataclass
class PropertySpec:
    property_id: str
    name: str
    kind: str
    source: str
    intent: str
    sva_code: str
    scope_signals: list[str] = field(default_factory=list)
    preconditions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PropertySpec":
        return cls(
            property_id=str(data.get("property_id", "") or ""),
            name=str(data.get("name", "") or ""),
            kind=str(data.get("kind", "") or ""),
            source=str(data.get("source", "") or ""),
            intent=str(data.get("intent", "") or ""),
            sva_code=str(data.get("sva_code", "") or ""),
            scope_signals=[str(item) for item in data.get("scope_signals", []) if str(item)],
            preconditions=[str(item) for item in data.get("preconditions", []) if str(item)],
        )


@dataclass
class PropertyRun:
    run_id: str
    properties: list[PropertySpec] = field(default_factory=list)
    syntax_passed: bool = False
    formal_status: str = "not_run"
    vacuous_count: int = 0
    failed_properties: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["properties"] = [prop.to_dict() for prop in self.properties]
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PropertyRun":
        return cls(
            run_id=str(data.get("run_id", "") or ""),
            properties=[
                PropertySpec.from_dict(item)
                for item in data.get("properties", [])
                if isinstance(item, Mapping)
            ],
            syntax_passed=bool(data.get("syntax_passed", False)),
            formal_status=str(data.get("formal_status", "not_run") or "not_run"),
            vacuous_count=int(data.get("vacuous_count", 0) or 0),
            failed_properties=[str(item) for item in data.get("failed_properties", []) if str(item)],
        )


@dataclass
class VerificationRun:
    run_id: str
    tool: str
    status: str
    iteration: int
    syntax_passed: bool | None = None
    simulation_passed: bool | None = None
    error: str = ""
    output_preview: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "VerificationRun":
        return cls(
            run_id=str(data.get("run_id", "") or ""),
            tool=str(data.get("tool", "") or ""),
            status=str(data.get("status", "") or ""),
            iteration=int(data.get("iteration", 0) or 0),
            syntax_passed=data.get("syntax_passed"),
            simulation_passed=data.get("simulation_passed"),
            error=str(data.get("error", "") or ""),
            output_preview=str(data.get("output_preview", "") or ""),
            metadata=dict(data.get("metadata", {}) or {}),
        )


@dataclass
class DesignSession:
    session_id: str
    run_id: str
    project_id: str | None
    prompt: str
    hdl_target: str
    status: str
    current_stage: str
    current_iteration: int
    max_iterations: int
    workflow: dict[str, Any] = field(default_factory=dict)
    artifacts: list[ArtifactVersion] = field(default_factory=list)
    lint_runs: list[LintRun] = field(default_factory=list)
    fix_runs: list[FixRun] = field(default_factory=list)
    property_runs: list[PropertyRun] = field(default_factory=list)
    verification_runs: list[VerificationRun] = field(default_factory=list)
    created_at: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)

    def touch(self) -> None:
        self.updated_at = _utc_now_iso()

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "project_id": self.project_id,
            "prompt": self.prompt,
            "hdl_target": self.hdl_target,
            "status": self.status,
            "current_stage": self.current_stage,
            "current_iteration": self.current_iteration,
            "max_iterations": self.max_iterations,
            "workflow": dict(self.workflow),
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
            "lint_runs": [run.to_dict() for run in self.lint_runs],
            "fix_runs": [run.to_dict() for run in self.fix_runs],
            "property_runs": [run.to_dict() for run in self.property_runs],
            "verification_runs": [run.to_dict() for run in self.verification_runs],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DesignSession":
        return cls(
            session_id=str(data.get("session_id", "") or ""),
            run_id=str(data.get("run_id", "") or ""),
            project_id=(str(data.get("project_id")).strip() if data.get("project_id") is not None else None),
            prompt=str(data.get("prompt", "") or ""),
            hdl_target=str(data.get("hdl_target", "spinalhdl") or "spinalhdl"),
            status=str(data.get("status", "") or ""),
            current_stage=str(data.get("current_stage", "") or ""),
            current_iteration=int(data.get("current_iteration", 0) or 0),
            max_iterations=int(data.get("max_iterations", 0) or 0),
            workflow=dict(data.get("workflow", {}) or {}),
            artifacts=[
                ArtifactVersion.from_dict(item)
                for item in data.get("artifacts", [])
                if isinstance(item, Mapping)
            ],
            lint_runs=[
                LintRun.from_dict(item)
                for item in data.get("lint_runs", [])
                if isinstance(item, Mapping)
            ],
            fix_runs=[
                FixRun.from_dict(item)
                for item in data.get("fix_runs", [])
                if isinstance(item, Mapping)
            ],
            property_runs=[
                PropertyRun.from_dict(item)
                for item in data.get("property_runs", [])
                if isinstance(item, Mapping)
            ],
            verification_runs=[
                VerificationRun.from_dict(item)
                for item in data.get("verification_runs", [])
                if isinstance(item, Mapping)
            ],
            created_at=str(data.get("created_at", _utc_now_iso()) or _utc_now_iso()),
            updated_at=str(data.get("updated_at", _utc_now_iso()) or _utc_now_iso()),
        )
