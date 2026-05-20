from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping


def _path_text(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return str(Path(text).expanduser().resolve())
    except Exception:
        return text


@dataclass(frozen=True)
class WorkflowContext:
    session_id: str = ""
    output_dir: str = ""
    current_mode: str = "code"
    selected_verilog_path: str = ""
    selected_property_set_path: str = ""
    top_module: str = ""
    verilog_path_stale: bool = False
    property_set_path_stale: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "WorkflowContext":
        payload = dict(data or {})
        return cls(
            session_id=str(payload.get("session_id", "") or "").strip(),
            output_dir=_path_text(payload.get("output_dir", "")),
            current_mode=str(payload.get("current_mode", "code") or "code").strip() or "code",
            selected_verilog_path=_path_text(payload.get("selected_verilog_path", "")),
            selected_property_set_path=_path_text(payload.get("selected_property_set_path", "")),
            top_module=str(payload.get("top_module", "") or "").strip(),
            verilog_path_stale=bool(payload.get("verilog_path_stale", False)),
            property_set_path_stale=bool(payload.get("property_set_path_stale", False)),
        )

    def with_updates(self, **updates: Any) -> "WorkflowContext":
        payload = self.to_dict()
        payload.update(updates)
        return WorkflowContext.from_dict(payload)


def workflow_context_from_session_workflow(workflow: Mapping[str, Any] | None) -> WorkflowContext:
    payload = dict(workflow or {})
    shared_context = payload.get("shared_context", {})
    if not isinstance(shared_context, Mapping):
        shared_context = {}
    return WorkflowContext.from_dict(shared_context)


def workflow_context_into_session_workflow(
    workflow: Mapping[str, Any] | None,
    workflow_context: WorkflowContext,
) -> dict[str, Any]:
    payload = dict(workflow or {})
    payload["shared_context"] = workflow_context.to_dict()
    return payload


def context_after_code_generate(
    current: WorkflowContext | None,
    *,
    session_id: str,
    output_dir: Path,
    verilog_path: str,
    top_module: str = "",
) -> WorkflowContext:
    base = current or WorkflowContext()
    return base.with_updates(
        session_id=session_id,
        output_dir=str(output_dir.resolve()),
        current_mode="code",
        selected_verilog_path=verilog_path,
        selected_property_set_path="",
        top_module=top_module or base.top_module,
        verilog_path_stale=False,
        property_set_path_stale=True,
    )


def context_after_lint_analyze(
    current: WorkflowContext | None,
    *,
    session_id: str,
    output_dir: Path,
    verilog_path: str,
    top_module: str = "",
) -> WorkflowContext:
    base = current or WorkflowContext()
    return base.with_updates(
        session_id=session_id,
        output_dir=str(output_dir.resolve()),
        current_mode="lint",
        selected_verilog_path=verilog_path or base.selected_verilog_path,
        top_module=top_module or base.top_module,
        verilog_path_stale=False,
    )


def context_after_lint_fix(
    current: WorkflowContext | None,
    *,
    session_id: str,
    output_dir: Path,
    verilog_path: str,
    top_module: str = "",
    compile_passed: bool,
) -> WorkflowContext:
    base = current or WorkflowContext()
    selected_verilog = verilog_path if compile_passed and verilog_path else base.selected_verilog_path
    return base.with_updates(
        session_id=session_id,
        output_dir=str(output_dir.resolve()),
        current_mode="lint",
        selected_verilog_path=selected_verilog,
        selected_property_set_path="",
        top_module=top_module or base.top_module,
        verilog_path_stale=False,
        property_set_path_stale=bool(compile_passed),
    )


def context_after_property_generate(
    current: WorkflowContext | None,
    *,
    session_id: str,
    output_dir: Path,
    property_set_path: str,
    verilog_path: str = "",
    top_module: str = "",
) -> WorkflowContext:
    base = current or WorkflowContext()
    return base.with_updates(
        session_id=session_id,
        output_dir=str(output_dir.resolve()),
        current_mode="property",
        selected_verilog_path=verilog_path or base.selected_verilog_path,
        selected_property_set_path=property_set_path,
        top_module=top_module or base.top_module,
        verilog_path_stale=False,
        property_set_path_stale=False,
    )


def context_after_property_validate(
    current: WorkflowContext | None,
    *,
    session_id: str,
    output_dir: Path,
    property_set_path: str,
    verilog_path: str = "",
    top_module: str = "",
) -> WorkflowContext:
    base = current or WorkflowContext()
    return base.with_updates(
        session_id=session_id,
        output_dir=str(output_dir.resolve()),
        current_mode="property",
        selected_verilog_path=verilog_path or base.selected_verilog_path,
        selected_property_set_path=property_set_path or base.selected_property_set_path,
        top_module=top_module or base.top_module,
        verilog_path_stale=False,
    )
