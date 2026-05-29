from __future__ import annotations

import asyncio
import io
import json
import os
import re
import threading
import time
import uuid
from collections import deque
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.workflow_coordinator import WORKFLOW_COORDINATOR
from spinalhdl_enhance.workflow_context import WorkflowContext


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
STATUS_PROMPT_PREVIEW_CHARS = 2000


def _bool_from_env(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    return default


def _stage_from_step(step: str) -> str:
    s = (step or "").lower()
    if "preparing prompt" in s:
        return "prepare"
    if "extracting prompt topics" in s:
        return "topics"
    if "retrieving rag mcp" in s or "context snippets" in s:
        return "context"
    if "generating" in s and "source" in s:
        return "generate"
    if "converting source to verilog" in s or "conversion" in s:
        return "convert"
    if "generating verilog testbench" in s or "testbench" in s:
        return "testbench"
    if "syntax check" in s:
        return "syntax"
    if "simulation" in s:
        return "sim"
    if "running verilator verification" in s or "verilator verification" in s:
        return "verify"
    if "analyzing verification failure" in s:
        return "analyze"
    return "idle"


def _safe_json_load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _safe_file_under(root: Path, path_text: str) -> Path | None:
    if not path_text:
        return None
    candidate = Path(path_text)
    if not candidate.is_absolute():
        candidate = root / candidate
    try:
        resolved_root = root.resolve()
        resolved_candidate = candidate.resolve()
    except Exception:
        return None
    try:
        resolved_candidate.relative_to(resolved_root)
    except ValueError:
        return None
    if not resolved_candidate.exists() or not resolved_candidate.is_file():
        return None
    return resolved_candidate


def _clip_status_prompt(prompt: str) -> str:
    if len(prompt) <= STATUS_PROMPT_PREVIEW_CHARS:
        return prompt
    return (
        prompt[:STATUS_PROMPT_PREVIEW_CHARS]
        + f"\n\n[... clipped for status payload, original length: {len(prompt)} chars ...]"
    )


class _EventStream(io.TextIOBase):
    def __init__(self, sink: "RunSession") -> None:
        self._sink = sink
        self._buffer = ""

    def write(self, data: str) -> int:
        if not data:
            return 0
        self._buffer += data.replace("\r", "\n")
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._sink.append_log(line)
        return len(data)

    def flush(self) -> None:
        if self._buffer:
            self._sink.append_log(self._buffer)
            self._buffer = ""


@dataclass
class RunSession:
    session_id: str
    created_at: float = field(default_factory=lambda: time.time())
    status: dict[str, Any] = field(default_factory=dict)
    logs: deque[str] = field(default_factory=lambda: deque(maxlen=2000))
    done: bool = False
    result: dict[str, Any] | None = None
    error: str = ""
    stop_requested: bool = False
    _thread: threading.Thread | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = field(default_factory=list)

    def add_subscriber(self, *, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.append((loop, queue))

    def remove_subscriber(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers = [(loop, q) for loop, q in self._subscribers if q is not queue]

    def emit(self, event: dict[str, Any]) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for loop, queue in subscribers:
            asyncio.run_coroutine_threadsafe(queue.put(event), loop)

    def append_log(self, line: str) -> None:
        clean = ANSI_ESCAPE_RE.sub("", (line or "")).rstrip("\r")
        if clean == "":
            return
        with self._lock:
            self.logs.append(clean)
        self.emit({"type": "log", "line": clean, "ts": time.time()})

    def update_status(self, patch: dict[str, Any]) -> None:
        with self._lock:
            self.status.update(patch)
            snapshot = dict(self.status)
        self.emit({"type": "status", "data": snapshot, "ts": time.time()})

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "session_id": self.session_id,
                "created_at": self.created_at,
                "status": dict(self.status),
                "logs": list(self.logs),
                "done": self.done,
                "error": self.error,
                "result": self.result,
                "stop_requested": self.stop_requested,
            }

    def is_stop_requested(self) -> bool:
        with self._lock:
            return self.stop_requested

    def clear_stop_request(self) -> None:
        with self._lock:
            self.stop_requested = False

    def request_stop(self) -> tuple[bool, str]:
        with self._lock:
            if self.done:
                return False, "Session already finished."
            if self.stop_requested:
                return False, "Stop already requested."
            self.stop_requested = True
            current_status = str(self.status.get("run_status", "") or "")
        self.append_log("Stop requested from Web UI. Waiting for the current stage boundary.")
        patch = {
            "stop_requested": True,
            "stop_message": "Stop requested. Waiting for the current stage to finish.",
        }
        if current_status not in {"success", "failed", "stopped"}:
            patch["run_status"] = "stopping"
        self.update_status(patch)
        return True, "Stop requested."

    def run_dir(self) -> Path | None:
        with self._lock:
            output_dir = str(self.status.get("output_dir", "") or "").strip()
        if not output_dir:
            return None
        path = Path(output_dir)
        try:
            resolved = path.resolve()
        except Exception:
            return None
        if not resolved.exists() or not resolved.is_dir():
            return None
        return resolved

    def resolve_session_file(self, path_text: str) -> Path | None:
        run_dir = self.run_dir()
        if run_dir is None:
            return None
        return _safe_file_under(run_dir, path_text)

    def detail_snapshot(self) -> dict[str, Any]:
        run_dir = self.run_dir()
        details: dict[str, Any] = {
            "run_dir": str(run_dir) if run_dir is not None else "",
            "design_session": None,
            "run_manifest": None,
            "run_session": None,
            "handoff_summary": None,
            "pipeline_result": None,
            "workflow_context": WorkflowContext().to_dict(),
            "graph_stats": {},
            "timeline": [],
            "artifacts": [],
        }
        if run_dir is None:
            return details

        design_session = _safe_json_load(run_dir / "design_session.json")
        run_manifest = _safe_json_load(run_dir / "run_manifest.json")
        run_session = _safe_json_load(run_dir / "run_session.json")
        handoff_summary = _safe_json_load(run_dir / "handoff_summary.json")
        pipeline_result = _safe_json_load(run_dir / "pipeline_result.json")
        stage_timeline = _safe_json_load(run_dir / "stage_timeline.json")

        details["design_session"] = design_session
        details["run_manifest"] = run_manifest
        details["run_session"] = run_session
        details["handoff_summary"] = handoff_summary
        details["pipeline_result"] = pipeline_result
        details["workflow_context"] = WORKFLOW_COORDINATOR.workflow_context_for_output_dir(run_dir).to_dict()
        details["graph_stats"] = self._build_graph_stats(run_session, stage_timeline)
        details["timeline"] = self._build_timeline_entries(run_dir, run_session)
        details["artifacts"] = self._build_artifact_entries(run_dir, handoff_summary, design_session)
        return details

    def _build_graph_stats(self, run_session: Any, stage_timeline: Any) -> dict[str, dict[str, Any]]:
        if not isinstance(stage_timeline, list):
            return {}

        stats: dict[str, dict[str, Any]] = {}
        verify_iterations: dict[int, dict[str, int]] = {}
        active_stage = ""
        active_start = 0.0
        active_iteration = 0

        def _ensure(stage: str) -> dict[str, Any]:
            return stats.setdefault(
                stage,
                {
                    "count": 0,
                    "last_iteration": 0,
                    "last_duration_ms": 0,
                    "total_duration_ms": 0,
                },
            )

        def _commit(stage: str, start_ts: float, end_ts: float, iteration: int) -> None:
            if not stage or end_ts <= start_ts:
                return
            bucket = _ensure(stage)
            duration_ms = max(0, int((end_ts - start_ts) * 1000))
            bucket["count"] = int(bucket["count"]) + 1
            bucket["last_iteration"] = iteration
            bucket["last_duration_ms"] = duration_ms
            bucket["total_duration_ms"] = int(bucket["total_duration_ms"]) + duration_ms
            if stage in {"verify", "syntax", "sim"} and iteration > 0:
                verify_bucket = verify_iterations.setdefault(
                    iteration,
                    {
                        "total_duration_ms": 0,
                    },
                )
                verify_bucket["total_duration_ms"] = int(verify_bucket["total_duration_ms"]) + duration_ms

        for record in stage_timeline:
            if not isinstance(record, dict):
                continue
            try:
                ts = float(record.get("ts") or 0.0)
            except Exception:
                ts = 0.0
            event = str(record.get("event", "") or "")
            payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
            if event == "step":
                stage = _stage_from_step(str(payload.get("step", "") or ""))
                iteration = int(payload.get("iteration", 0) or 0)
                if active_stage:
                    _commit(active_stage, active_start, ts, active_iteration)
                active_stage = stage if stage != "idle" else ""
                active_start = ts
                active_iteration = iteration
                continue
            if event in {"iteration_failed", "iteration_passed", "run_success", "run_failed", "run_stopped"} and active_stage:
                _commit(active_stage, active_start, ts, active_iteration)
                active_stage = ""
                active_start = 0.0
                active_iteration = 0

        if active_stage:
            current_status = str(self.status.get("run_status", "") or "")
            end_ts = time.time() if current_status in {"running", "stopping"} else active_start
            _commit(active_stage, active_start, end_ts, active_iteration)

        if "prepare" not in stats and isinstance(run_session, dict):
            try:
                created_at = str(run_session.get("created_at", "") or "")
                if created_at:
                    start_ts = datetime.fromisoformat(created_at.replace("Z", "+00:00")).timestamp()
                    first_step_ts = None
                    for record in stage_timeline:
                        if isinstance(record, dict) and str(record.get("event", "")) == "step":
                            first_step_ts = float(record.get("ts") or 0.0)
                            break
                    if first_step_ts and first_step_ts > start_ts:
                        _commit("prepare", start_ts, first_step_ts, 0)
            except Exception:
                pass

        if verify_iterations:
            last_iteration = max(verify_iterations)
            stats["verify"] = {
                "count": len(verify_iterations),
                "last_iteration": last_iteration,
                "last_duration_ms": int(verify_iterations[last_iteration]["total_duration_ms"]),
                "total_duration_ms": sum(int(item["total_duration_ms"]) for item in verify_iterations.values()),
            }

        return stats

    def _build_artifact_entries(self, run_dir: Path, handoff_summary: Any, design_session: Any) -> list[dict[str, Any]]:
        artifact_paths: list[tuple[str, str]] = [
            ("design_session", str(run_dir / "design_session.json")),
            ("generation_report", str(run_dir / "generation_report.md")),
            ("run_session", str(run_dir / "run_session.json")),
            ("run_manifest", str(run_dir / "run_manifest.json")),
            ("pipeline_result", str(run_dir / "pipeline_result.json")),
            ("handoff_summary", str(run_dir / "handoff_summary.json")),
            ("final_scala", str(run_dir / "final.scala")),
            ("final_src_v", str(run_dir / "final_src.v")),
            ("final_v", str(run_dir / "final.v")),
            ("final_tb_v", str(run_dir / "final_tb.v")),
            ("waveform_vcd", str(run_dir / "waveform.vcd")),
        ]
        if isinstance(handoff_summary, dict):
            artifacts = handoff_summary.get("artifacts")
            if isinstance(artifacts, dict):
                for label, path_text in artifacts.items():
                    artifact_paths.append((str(label), str(path_text or "")))
        if isinstance(design_session, dict):
            artifacts = design_session.get("artifacts")
            if isinstance(artifacts, list):
                for item in artifacts:
                    if not isinstance(item, dict):
                        continue
                    artifact_paths.append(
                        (
                            str(item.get("artifact_id", item.get("kind", "artifact")) or "artifact"),
                            str(item.get("path", "") or ""),
                        )
                    )

        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for label, path_text in artifact_paths:
            meta = self._file_meta(run_dir, path_text, label)
            if meta is not None and meta["path"] not in seen:
                seen.add(meta["path"])
                entries.append(meta)
        return entries

    def _build_timeline_entries(self, run_dir: Path, run_session: Any) -> list[dict[str, Any]]:
        if not isinstance(run_session, dict):
            return []
        turns = run_session.get("turns")
        if not isinstance(turns, list):
            return []

        timeline: list[dict[str, Any]] = []
        for raw_turn in turns:
            if not isinstance(raw_turn, dict):
                continue
            prompt_map = raw_turn.get("prompt_files")
            prompt_links: dict[str, dict[str, Any]] = {}
            if isinstance(prompt_map, dict):
                for stage_name, path_text in sorted(prompt_map.items()):
                    meta = self._file_meta(run_dir, str(path_text or ""), str(stage_name))
                    if meta is not None:
                        prompt_links[str(stage_name)] = meta

            timeline.append(
                {
                    "iteration": int(raw_turn.get("iteration", 0) or 0),
                    "status": str(raw_turn.get("status", "unknown") or "unknown"),
                    "started_at": str(raw_turn.get("started_at", "") or ""),
                    "ended_at": str(raw_turn.get("ended_at", "") or ""),
                    "module_name": str(raw_turn.get("module_name", "") or ""),
                    "failure_type": str(raw_turn.get("failure_type", "") or ""),
                    "topics": raw_turn.get("topics") if isinstance(raw_turn.get("topics"), list) else [],
                    "continuation_guidance": str(raw_turn.get("continuation_guidance", "") or ""),
                    "context_preview": str(raw_turn.get("context_preview", "") or ""),
                    "feedback_preview": str(raw_turn.get("feedback_preview", "") or ""),
                    "error": str(raw_turn.get("error", "") or ""),
                    "simulation_output_preview": str(raw_turn.get("simulation_output_preview", "") or ""),
                    "prompt_links": prompt_links,
                    "source_file": self._file_meta(run_dir, str(raw_turn.get("source_path", "") or ""), "source"),
                    "verilog_file": self._file_meta(run_dir, str(raw_turn.get("verilog_path", "") or ""), "verilog"),
                    "testbench_file": self._file_meta(run_dir, str(raw_turn.get("testbench_path", "") or ""), "testbench"),
                }
            )

        return timeline

    def _file_meta(self, run_dir: Path, path_text: str, label: str) -> dict[str, Any] | None:
        file_path = _safe_file_under(run_dir, path_text)
        if file_path is None:
            return None
        try:
            rel_path = str(file_path.relative_to(run_dir))
        except ValueError:
            rel_path = file_path.name
        return {
            "label": label,
            "name": file_path.name,
            "path": str(file_path),
            "relative_path": rel_path,
            "size": int(file_path.stat().st_size),
            "url": f"/api/sessions/{self.session_id}/file?path={quote(rel_path)}",
        }


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, RunSession] = {}
        self._lock = threading.Lock()
        # Environment mutation affects global process; we serialize runs.
        self._run_lock = threading.Lock()

    def get(self, session_id: str) -> RunSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def list_sessions(self) -> list[RunSession]:
        with self._lock:
            return list(self._sessions.values())

    def create(
        self,
        *,
        prompt: str,
        max_iterations: int,
        hdl_target: str,
        verilator_syntax: bool,
        verilator_simulation: bool,
        verilator_waveform: bool = True,
        workflow_file: str | None = None,
        agent_name: str | None = None,
    ) -> RunSession:
        session_id = uuid.uuid4().hex[:12]
        execution_config = ExecutionConfig(
            hdl_target=hdl_target,
            max_iterations=max_iterations,
            syntax_check=verilator_syntax,
            simulation=verilator_simulation,
            waveform=verilator_waveform,
            workflow_file=workflow_file,
            agent_name=agent_name or os.getenv("HDL_AGENT_NAME", "HDLAgent"),
            enable_status_ui=False,
        ).normalized()
        sess = RunSession(session_id=session_id)
        sess.status = {
            "run_status": "idle",
            "current_step": "Idle",
            "current_agent": "-",
            "run_id": "",
            "output_dir": "",
            "prompt_count": 1,
            "current_prompt": 0,
            "max_iterations": execution_config.max_iterations,
            "current_iteration": 0,
            "hdl_target": execution_config.hdl_target,
            "verilator_syntax": execution_config.syntax_check,
            "verilator_simulation": execution_config.simulation,
            "verilator_waveform": execution_config.waveform,
            "workflow_file": execution_config.workflow_file or "",
            "agent_name": execution_config.agent_name,
            "mcp_ok": None,
            "mcp_protocol": os.getenv("RAG_MCP_PROTOCOL", "local"),
            "mcp_message": "Not attempted",
            "mcp_endpoint": "-",
            "last_error": "",
            "stop_requested": False,
            "stop_message": "",
            "active_stage": "idle",
            "prompt": _clip_status_prompt(prompt),
            "prompt_chars": len(prompt),
        }
        with self._lock:
            self._sessions[session_id] = sess

        sess._thread = threading.Thread(
            target=self._run_session,
            args=(sess, prompt, execution_config),
            daemon=True,
        )
        sess._thread.start()
        return sess

    def _run_session(
        self,
        sess: RunSession,
        prompt: str,
        execution_config: ExecutionConfig,
    ) -> None:
        # Import heavy dependencies lazily so the web server can start instantly.
        from spinalhdl_enhance.main import run_with_prompt

        stream_out = _EventStream(sess)
        stream_err = _EventStream(sess)

        def on_status(event: str, payload: dict[str, Any]) -> None:
            patch: dict[str, Any] = {}
            if event == "run_start":
                patch["run_status"] = "running"
                if "run_id" in payload:
                    patch["run_id"] = str(payload.get("run_id") or "")
                if "output_dir" in payload:
                    patch["output_dir"] = str(payload.get("output_dir") or "")
            elif event == "step":
                patch["run_status"] = "running"
                patch["current_step"] = str(payload.get("step", sess.status.get("current_step", "")))
                patch["current_agent"] = str(payload.get("agent", sess.status.get("current_agent", "-")))
            elif event == "iteration_start":
                patch["run_status"] = "running"
                patch["current_iteration"] = int(payload.get("iteration", sess.status.get("current_iteration", 0)))
            elif event == "mcp_status":
                ok = payload.get("ok")
                patch["mcp_ok"] = bool(ok) if ok is not None else None
                patch["mcp_protocol"] = str(payload.get("protocol", sess.status.get("mcp_protocol", "local")))
                patch["mcp_message"] = str(payload.get("message", sess.status.get("mcp_message", "")))
                patch["mcp_endpoint"] = str(payload.get("endpoint", sess.status.get("mcp_endpoint", "-")))
            elif event == "iteration_failed":
                patch["last_error"] = str(payload.get("error", ""))[:200]
            elif event == "run_success":
                patch["run_status"] = "success"
                patch["stop_requested"] = False
                patch["stop_message"] = ""
            elif event == "run_failed":
                patch["run_status"] = "failed"
                patch["last_error"] = str(payload.get("feedback", ""))[:200]
                patch["stop_requested"] = False
                patch["stop_message"] = ""
            elif event == "run_stopped":
                patch["run_status"] = "stopped"
                patch["current_step"] = "Stopped"
                patch["current_agent"] = "-"
                patch["last_error"] = str(payload.get("feedback", ""))[:200]
                patch["stop_requested"] = False
                patch["stop_message"] = str(payload.get("feedback", "") or "Run stopped by user request.")

            if "current_step" in patch:
                patch["active_stage"] = _stage_from_step(str(patch["current_step"]))
            sess.update_status(patch)

        # Keep serialized execution for now even with explicit config.
        with self._run_lock:
            if sess.is_stop_requested():
                sess.done = True
                sess.clear_stop_request()
                sess.result = {
                    "success": False,
                    "stopped": True,
                    "iterations": 0,
                    "feedback": "Run stopped before execution started.",
                }
                sess.update_status(
                    {
                        "run_status": "stopped",
                        "current_step": "Stopped before start",
                        "current_agent": "-",
                        "active_stage": "idle",
                        "stop_requested": False,
                        "stop_message": "Run stopped before execution started.",
                        "last_error": "Run stopped before execution started.",
                    }
                )
                return
            try:
                sess.update_status(
                    {
                        "current_prompt": 1,
                        "run_status": "running",
                        "current_step": "Preparing prompt",
                        "current_agent": "orchestrator",
                        "active_stage": "prepare",
                    }
                )
                out_dir = Path("output") / f"web_run_{sess.session_id}"
                out_dir.mkdir(parents=True, exist_ok=True)
                with redirect_stdout(stream_out), redirect_stderr(stream_err):
                    result = run_with_prompt(
                        prompt,
                        label=f"web_{sess.session_id}",
                        output_dir=out_dir,
                        execution_config=execution_config,
                        status_callback=on_status,
                        should_stop=sess.is_stop_requested,
                        enable_status_ui=False,
                    )
                sess.result = result
                sess.done = True
                sess.clear_stop_request()
                sess.update_status(
                    {
                        "run_status": (
                            "stopped"
                            if bool(result.get("stopped"))
                            else ("success" if bool(result.get("success")) else "failed")
                        ),
                        "current_step": "Stopped" if bool(result.get("stopped")) else "Done",
                        "current_agent": "-",
                        "active_stage": "idle",
                        "stop_requested": False,
                        "stop_message": (
                            str(result.get("feedback", "") or "Run stopped by user request.")
                            if bool(result.get("stopped"))
                            else ""
                        ),
                    }
                )
            except Exception as exc:
                sess.error = f"{type(exc).__name__}: {exc}"
                sess.done = True
                sess.clear_stop_request()
                sess.update_status(
                    {
                        "run_status": "failed",
                        "last_error": sess.error[:200],
                        "active_stage": "idle",
                        "stop_requested": False,
                    }
                )

    def stop(self, session_id: str) -> tuple[bool, str]:
        sess = self.get(session_id)
        if sess is None:
            return False, "session not found"
        return sess.request_stop()


def json_dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
