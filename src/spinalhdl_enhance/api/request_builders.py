from __future__ import annotations

from pathlib import Path
from typing import Any

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.code_assist_service import CodeAssistRequest
from spinalhdl_enhance.services.lint_assist_service import LintAnalyzeRequest, LintFixRequest
from spinalhdl_enhance.services.property_assist_service import (
    PropertyGenerateRequest,
    PropertyValidateRequest,
)
from spinalhdl_enhance.services.workflow_coordinator import WORKFLOW_COORDINATOR



def build_code_request(data: dict[str, Any]) -> CodeAssistRequest:
    prompt = str(data.get("prompt", "")).strip()
    resolved = WORKFLOW_COORDINATOR.resolve_request_context(data, prefix="code_run")
    return CodeAssistRequest(
        prompt=prompt,
        output_dir=resolved.output_dir,
        execution_config=build_execution_config(
            data,
            default_hdl_target="spinalhdl",
            default_simulation=True,
        ),
        session_id=resolved.session_id,
        generate_testbench=bool_from_value(data.get("generate_testbench", True), True),
    )


def build_lint_analyze_request(data: dict[str, Any]) -> LintAnalyzeRequest:
    resolved = WORKFLOW_COORDINATOR.resolve_request_context(data, prefix="code_run")
    return LintAnalyzeRequest(
        output_dir=resolved.output_dir,
        execution_config=build_execution_config(
            data,
            default_hdl_target="verilog",
            default_simulation=False,
        ),
        session_id=resolved.session_id,
        verilog_path=resolve_requested_path(
            data.get("verilog_path"),
            inherited=WORKFLOW_COORDINATOR.inherited_verilog_path(resolved.workflow_context),
        ),
        top_module=str(data.get("top_module", "")).strip() or WORKFLOW_COORDINATOR.inherited_top_module(resolved.workflow_context),
    )


def build_lint_fix_request(data: dict[str, Any]) -> LintFixRequest:
    resolved = WORKFLOW_COORDINATOR.resolve_request_context(data, prefix="code_run")
    return LintFixRequest(
        output_dir=resolved.output_dir,
        execution_config=build_execution_config(
            data,
            default_hdl_target="verilog",
            default_simulation=False,
        ),
        session_id=resolved.session_id,
        verilog_path=resolve_requested_path(
            data.get("verilog_path"),
            inherited=WORKFLOW_COORDINATOR.inherited_verilog_path(resolved.workflow_context),
        ),
        top_module=str(data.get("top_module", "")).strip() or WORKFLOW_COORDINATOR.inherited_top_module(resolved.workflow_context),
    )


def build_property_generate_request(data: dict[str, Any]) -> PropertyGenerateRequest:
    resolved = WORKFLOW_COORDINATOR.resolve_request_context(data, prefix="code_run")
    return PropertyGenerateRequest(
        output_dir=resolved.output_dir,
        execution_config=build_execution_config(
            data,
            default_hdl_target="verilog",
            default_simulation=False,
        ),
        session_id=resolved.session_id,
        prompt=str(data.get("prompt", "")).strip(),
        verilog_path=resolve_requested_path(
            data.get("verilog_path"),
            inherited=WORKFLOW_COORDINATOR.inherited_verilog_path(resolved.workflow_context),
        ),
        top_module=str(data.get("top_module", "")).strip() or WORKFLOW_COORDINATOR.inherited_top_module(resolved.workflow_context),
    )


def build_property_validate_request(data: dict[str, Any]) -> PropertyValidateRequest:
    resolved = WORKFLOW_COORDINATOR.resolve_request_context(data, prefix="code_run")
    inherited_property_set = WORKFLOW_COORDINATOR.inherited_property_set_path(resolved.workflow_context)
    return PropertyValidateRequest(
        output_dir=resolved.output_dir,
        execution_config=build_execution_config(
            data,
            default_hdl_target="verilog",
            default_simulation=False,
        ),
        session_id=resolved.session_id,
        verilog_path=resolve_requested_path(
            data.get("verilog_path"),
            inherited=WORKFLOW_COORDINATOR.inherited_verilog_path(resolved.workflow_context),
        ),
        property_set_path=resolve_requested_path(
            data.get("property_set_path"),
            inherited=inherited_property_set,
        ),
        top_module=str(data.get("top_module", "")).strip() or WORKFLOW_COORDINATOR.inherited_top_module(resolved.workflow_context),
    )


def build_execution_config(
    data: dict[str, Any],
    *,
    default_hdl_target: str,
    default_simulation: bool,
) -> ExecutionConfig:
    return ExecutionConfig(
        hdl_target=str(data.get("hdl_target", default_hdl_target)),
        max_iterations=coerce_max_iterations(data.get("max_iterations", 3)),
        syntax_check=bool_from_value(data.get("syntax_check", True), True),
        simulation=bool_from_value(data.get("simulation", default_simulation), default_simulation),
        workflow_file=(str(data.get("workflow_file", "")).strip() or None),
        agent_name=str(data.get("agent_name", "HDLAgent")),
        enable_status_ui=False,
    ).normalized()


def bool_from_value(value: Any, default: bool) -> bool:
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


def coerce_max_iterations(value: Any) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = 3
    return max(1, min(20, parsed))


def resolve_requested_path(raw_value: Any, *, inherited: str = "") -> Path | None:
    text = str(raw_value or "").strip()
    if not text:
        text = inherited.strip()
    if not text:
        return None
    return Path(text).expanduser()
