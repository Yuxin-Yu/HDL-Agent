"""Symphony-inspired runtime helpers for workflow prompts and turn sessions."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import yaml
except Exception:  # pragma: no cover - optional dependency fallback
    yaml = None


DEFAULT_WORKFLOW_PROMPT = """
# HDLAgent Workflow

You are operating inside a verified HDL generation loop.

- Stage: {stage}
- HDL target: {hdl_target}
- Iteration: {iteration}/{max_iterations}
- Run ID: {run_id}

Execution rules:
- Preserve stable module interfaces across retries unless the latest failure proves an interface bug.
- Prefer minimal fixes over full rewrites when retrying after syntax or simulation failures.
- Treat verification logs and tool outputs as source-of-truth over assumptions.
- Reuse recent artifacts and failure history before inventing a new design direction.
- When retrying, continue from the current run state rather than restarting from scratch.
""".strip()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def _coerce_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def _clip_text(text: str, max_len: int) -> str:
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len] + "\n...[truncated]..."


class _SafeFormatDict(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


@dataclass(frozen=True)
class WorkflowSettings:
    topic_count: int = 4
    context_max_snippets: int = 4
    history_window: int = 2
    persist_prompts: bool = True
    persist_session: bool = True

    @classmethod
    def from_map(cls, data: Any) -> "WorkflowSettings":
        root = data if isinstance(data, dict) else {}
        agent_cfg = root.get("agent") if isinstance(root.get("agent"), dict) else {}
        return cls(
            topic_count=_coerce_int(agent_cfg.get("topic_count"), 4, 3, 8),
            context_max_snippets=_coerce_int(agent_cfg.get("context_max_snippets"), 4, 1, 8),
            history_window=_coerce_int(agent_cfg.get("history_window"), 2, 1, 6),
            persist_prompts=_coerce_bool(agent_cfg.get("persist_prompts"), True),
            persist_session=_coerce_bool(agent_cfg.get("persist_session"), True),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WorkflowSpec:
    path: str
    exists: bool
    prompt_template: str
    settings: WorkflowSettings
    load_error: str = ""

    def render(self, **context: Any) -> str:
        template = self.prompt_template or DEFAULT_WORKFLOW_PROMPT
        safe_context = _SafeFormatDict(
            {key: "" if value is None else value for key, value in context.items()}
        )
        return template.format_map(safe_context).strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "exists": self.exists,
            "prompt_template": self.prompt_template,
            "settings": self.settings.to_dict(),
            "load_error": self.load_error,
        }


def load_workflow(
    project_root: Path | None = None,
    workflow_file: str | Path | None = None,
) -> WorkflowSpec:
    project_root = project_root or Path(__file__).resolve().parents[2]
    configured_path = str(workflow_file or "").strip() or os.getenv("SPINALHDL_WORKFLOW_FILE", "").strip()
    workflow_path = Path(configured_path).expanduser() if configured_path else project_root / "WORKFLOW.md"

    if not workflow_path.exists():
        return WorkflowSpec(
            path=str(workflow_path),
            exists=False,
            prompt_template=DEFAULT_WORKFLOW_PROMPT,
            settings=WorkflowSettings(),
            load_error="",
        )

    try:
        content = workflow_path.read_text(encoding="utf-8")
    except Exception as exc:  # pragma: no cover - filesystem guard
        return WorkflowSpec(
            path=str(workflow_path),
            exists=True,
            prompt_template=DEFAULT_WORKFLOW_PROMPT,
            settings=WorkflowSettings(),
            load_error=f"read_failed: {exc}",
        )

    front_matter, prompt_body, error = _parse_workflow_markdown(content)
    settings = WorkflowSettings.from_map(front_matter)
    prompt_template = prompt_body.strip() or DEFAULT_WORKFLOW_PROMPT
    return WorkflowSpec(
        path=str(workflow_path),
        exists=True,
        prompt_template=prompt_template,
        settings=settings,
        load_error=error,
    )


def _parse_workflow_markdown(content: str) -> tuple[dict[str, Any], str, str]:
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, content, ""

    end_index = None
    for idx, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            end_index = idx
            break
    if end_index is None:
        return {}, content, "front_matter_terminator_missing"

    raw_front_matter = "\n".join(lines[1:end_index]).strip()
    prompt_body = "\n".join(lines[end_index + 1 :])
    if not raw_front_matter:
        return {}, prompt_body, ""

    if yaml is None:
        return {}, prompt_body, "yaml_unavailable"

    try:
        loaded = yaml.safe_load(raw_front_matter)
    except Exception as exc:
        return {}, prompt_body, f"yaml_parse_failed: {exc}"

    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        return {}, prompt_body, "front_matter_not_mapping"
    return loaded, prompt_body, ""


@dataclass
class TurnRecord:
    iteration: int
    status: str = "pending"
    started_at: str = field(default_factory=_utc_now_iso)
    ended_at: str = ""
    continuation_guidance: str = ""
    topics: list[str] = field(default_factory=list)
    context_preview: str = ""
    feedback_preview: str = ""
    prompt_files: dict[str, str] = field(default_factory=dict)
    source_path: str = ""
    verilog_path: str = ""
    testbench_path: str = ""
    module_name: str = ""
    failure_type: str = ""
    error: str = ""
    simulation_output_preview: str = ""

    def finish(self, status: str, error: str = "", simulation_output: str = "") -> None:
        self.status = status
        self.ended_at = _utc_now_iso()
        self.error = _clip_text(error, 2000)
        self.simulation_output_preview = _clip_text(simulation_output, 2000)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunSessionState:
    run_id: str
    prompt_preview: str
    hdl_target: str
    max_iterations: int
    workflow: WorkflowSpec
    created_at: str = field(default_factory=_utc_now_iso)
    updated_at: str = field(default_factory=_utc_now_iso)
    current_iteration: int = 0
    turns: list[TurnRecord] = field(default_factory=list)

    def ensure_turn(self, iteration: int) -> TurnRecord:
        for turn in self.turns:
            if turn.iteration == iteration:
                self.current_iteration = iteration
                self.updated_at = _utc_now_iso()
                return turn
        turn = TurnRecord(iteration=iteration)
        self.turns.append(turn)
        self.current_iteration = iteration
        self.updated_at = _utc_now_iso()
        return turn

    def recent_turns(self, limit: int) -> list[TurnRecord]:
        if limit <= 0:
            return []
        return self.turns[-limit:]

    def snapshot(self, include_artifacts: bool = False) -> dict[str, Any]:
        turns_payload: list[dict[str, Any]] = []
        for turn in self.recent_turns(self.workflow.settings.history_window):
            turn_payload = turn.to_dict()
            if include_artifacts:
                artifact_previews = {}
                for key, path_text in {
                    "source": turn.source_path,
                    "verilog": turn.verilog_path,
                    "testbench": turn.testbench_path,
                }.items():
                    if path_text and Path(path_text).exists():
                        try:
                            artifact_previews[key] = _clip_text(
                                Path(path_text).read_text(encoding="utf-8"),
                                3000,
                            )
                        except Exception:
                            artifact_previews[key] = ""
                turn_payload["artifact_previews"] = artifact_previews
            turns_payload.append(turn_payload)

        return {
            "run_id": self.run_id,
            "hdl_target": self.hdl_target,
            "max_iterations": self.max_iterations,
            "current_iteration": self.current_iteration,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "prompt_preview": self.prompt_preview,
            "workflow": self.workflow.to_dict(),
            "turns": turns_payload,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "prompt_preview": self.prompt_preview,
            "hdl_target": self.hdl_target,
            "max_iterations": self.max_iterations,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "current_iteration": self.current_iteration,
            "workflow": self.workflow.to_dict(),
            "turns": [turn.to_dict() for turn in self.turns],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)
