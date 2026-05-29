from __future__ import annotations

import argparse
import asyncio
import concurrent.futures
import hashlib
import json
import mimetypes
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import parse_qs

import uvicorn

from spinalhdl_enhance.api.code_api import handle_code_generate_request
from spinalhdl_enhance.api.lint_api import (
    handle_lint_analyze_request,
    handle_lint_fix_request,
)
from spinalhdl_enhance.api.property_api import (
    handle_property_generate_request,
    handle_property_validate_request,
)
from spinalhdl_enhance.web.envfile import env_lines_to_dict, read_env_file, write_env_file
from spinalhdl_enhance.web.sessions import SessionManager, json_dumps


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_PATH = PROJECT_ROOT / ".env"
WEB_ROOT = Path(__file__).resolve().parent
SUPPORTED_PROMPT_TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".mdx", ".prompt", ".json"}
_BLOCKING_API_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=max(1, int(os.getenv("HDL_AGENT_WEB_API_WORKERS", "4")))
)


_SESSIONS = SessionManager()


INDEX_HTML = (WEB_ROOT / "index.html").read_text(encoding="utf-8")


def _resp_bytes(status: int, body: bytes, *, content_type: str) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    headers = [
        (b"content-type", content_type.encode("utf-8")),
        (b"cache-control", b"no-store"),
    ]
    return status, headers, body


def _json_response(status: int, data: Any) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
    raw = json_dumps(data).encode("utf-8")
    return _resp_bytes(status, raw, content_type="application/json; charset=utf-8")


def _read_body(body: bytes) -> Any:
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except Exception:
        return None


def _bool_from_value(value: Any, default: bool) -> bool:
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


def _coerce_max_iterations(value: Any) -> int:
    try:
        parsed = int(value)
    except Exception:
        parsed = 3
    return max(1, min(20, parsed))


def _strip_path_quotes(path_text: str) -> str:
    return (path_text or "").strip().strip('"').strip("'")


def _windows_path_to_wsl(path_text: str) -> Path | None:
    cleaned = _strip_path_quotes(path_text)
    if not re.match(r"^[a-zA-Z]:[\\/]", cleaned):
        return None
    win_path = PureWindowsPath(cleaned)
    drive = win_path.drive.rstrip(":").lower()
    if not drive:
        return None
    return Path("/mnt") / drive / Path(*win_path.parts[1:])


def _resolve_existing_prompt_path(path_text: str) -> Path | None:
    cleaned = _strip_path_quotes(path_text)
    if not cleaned:
        return None
    # Paths longer than 4096 chars exceed typical filesystem limits (PATH_MAX).
    # Skip resolution to avoid unnecessary stat calls on prompt text that was
    # already materialized from a file.
    if len(cleaned) > 4096:
        return None
    candidates = [Path(cleaned).expanduser()]
    wsl_path = _windows_path_to_wsl(cleaned)
    if wsl_path is not None:
        candidates.append(wsl_path)

    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate.resolve()
        except OSError:
            continue
    return None


def _materialize_text_prompt_payload(data: Any) -> Any:
    """Resolve text prompt paths for synchronous assist endpoints.

    Background agent runs resolve paths inside the runner so they can preserve
    file labels. The direct assist endpoints do not go through that path, so we
    expand lightweight text files here before handing off to the service layer.
    """
    if not isinstance(data, dict):
        return data
    prompt = str(data.get("prompt", "") or "").strip()
    if not prompt:
        return data
    prompt_path = _resolve_existing_prompt_path(prompt)
    if prompt_path is None or not prompt_path.is_file():
        return data
    if prompt_path.suffix.lower() not in SUPPORTED_PROMPT_TEXT_SUFFIXES:
        return data
    resolved = dict(data)
    resolved["prompt"] = prompt_path.read_text(encoding="utf-8").strip()
    resolved["prompt_source_path"] = str(prompt_path)
    return resolved


async def _run_blocking_api(handler, data: Any) -> tuple[int, dict[str, Any]]:
    loop = asyncio.get_running_loop()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        return await loop.run_in_executor(executor, handler, data)


def _agent_run_links(session_id: str) -> dict[str, str]:
    base = f"/api/v1/agent/runs/{session_id}"
    return {
        "status_url": base,
        "events_url": f"{base}/events",
        "stop_url": f"{base}/stop",
        "files_url": f"{base}/file",
    }


def _agent_run_payload(sess, *, include_details: bool) -> dict[str, Any]:
    snapshot = sess.snapshot()
    status = snapshot.get("status", {})
    payload = {
        "session_id": snapshot.get("session_id"),
        "created_at": snapshot.get("created_at"),
        "run_status": status.get("run_status") if isinstance(status, dict) else None,
        "status": status,
        "done": snapshot.get("done", False),
        "error": snapshot.get("error", ""),
        "result": snapshot.get("result"),
        **_agent_run_links(str(snapshot.get("session_id") or "")),
    }
    if include_details:
        payload["details"] = sess.detail_snapshot()
    return payload


async def _send_session_events(sess, send) -> None:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=2000)
    sess.add_subscriber(loop=loop, queue=queue)

    headers = [
        (b"content-type", b"text/event-stream; charset=utf-8"),
        (b"cache-control", b"no-store"),
        (b"connection", b"keep-alive"),
    ]
    await send({"type": "http.response.start", "status": 200, "headers": headers})

    snap = sess.snapshot()
    init_payload = json_dumps(
        {
            "status": snap.get("status", {}),
            "logs": snap.get("logs", []),
            "done": snap.get("done", False),
            "error": snap.get("error", ""),
            "details": sess.detail_snapshot(),
        }
    )
    await send(
        {
            "type": "http.response.body",
            "body": f"event: snapshot\ndata: {init_payload}\n\n".encode("utf-8"),
            "more_body": True,
        }
    )

    async def _pump() -> None:
        next_keepalive = time.time() + 12.0
        try:
            while True:
                timeout = max(0.2, next_keepalive - time.time())
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=timeout)
                except asyncio.TimeoutError:
                    ev = {"type": "keepalive"}
                if ev.get("type") == "keepalive":
                    next_keepalive = time.time() + 12.0
                    await send(
                        {
                            "type": "http.response.body",
                            "body": b": keepalive\n\n",
                            "more_body": True,
                        }
                    )
                    continue
                ev_type = str(ev.get("type", "message"))
                data = json_dumps(ev)
                payload = f"event: {ev_type}\ndata: {data}\n\n".encode("utf-8")
                await send({"type": "http.response.body", "body": payload, "more_body": True})
        finally:
            sess.remove_subscriber(queue)

    await _pump()


def _content_type_for_path(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "text/plain; charset=utf-8"


def _resolve_web_asset(path_text: str) -> Path | None:
    rel = path_text.removeprefix("/static/").strip("/")
    if not rel:
        return None
    asset = (WEB_ROOT / rel).resolve()
    try:
        asset.relative_to(WEB_ROOT.resolve())
    except ValueError:
        return None
    if not asset.is_file():
        return None
    return asset


def _decode_text(raw: bytes) -> str | None:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _file_revision(path: Path, raw: bytes | None = None) -> dict[str, Any]:
    stat = path.stat()
    data = raw if raw is not None else path.read_bytes()
    return {
        "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _is_text_path(path: Path, raw: bytes, content_type: str) -> tuple[bool, str | None]:
    text = _decode_text(raw)
    if text is None:
        return False, None
    lowered_type = content_type.lower()
    ext = path.suffix.lower().lstrip(".")
    if lowered_type.startswith("text/") or any(token in lowered_type for token in ("json", "javascript", "xml", "yaml", "toml", "x-sh")):
        return True, text
    if ext in {"scala", "sc", "v", "sv", "vh", "txt", "log", "py", "sh", "yaml", "yml", "toml", "cfg", "conf", "ini", "csv", "xml", "html", "js", "ts", "tsx", "jsx", "css", "json", "md", "markdown", "mdx"}:
        return True, text
    if b"\x00" not in raw:
        return True, text
    return False, text


async def app(scope, receive, send) -> None:
    if scope["type"] != "http":
        return

    method = scope.get("method", "GET").upper()
    path = scope.get("path", "/")
    query = parse_qs(scope.get("query_string", b"").decode("utf-8"))

    body = b""
    more = True
    while more:
        msg = await receive()
        if msg["type"] != "http.request":
            continue
        body += msg.get("body", b"")
        more = msg.get("more_body", False)

    if method == "GET" and path == "/":
        status, headers, payload = _resp_bytes(200, INDEX_HTML.encode("utf-8"), content_type="text/html; charset=utf-8")
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if method == "GET" and path.startswith("/static/"):
        asset = _resolve_web_asset(path)
        if asset is None:
            status, headers, payload = _json_response(404, {"error": "static asset not found"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return
        status, headers, payload = _resp_bytes(200, asset.read_bytes(), content_type=_content_type_for_path(asset))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/env":
        if method == "GET":
            lines = read_env_file(ENV_PATH)
            values = env_lines_to_dict(lines)
            status, headers, payload = _json_response(200, {"path": str(ENV_PATH), "values": values})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return
        if method == "POST":
            data = _read_body(body) or {}
            values = data.get("values")
            persist = data.get("persist", True)
            if not isinstance(values, dict):
                status, headers, payload = _json_response(400, {"error": "Invalid body: expected {values:{...}}"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            updates: dict[str, str] = {str(k): str(v) for k, v in values.items()}
            if persist is not False:
                write_env_file(ENV_PATH, updates)
            for k, v in updates.items():
                os.environ[k] = v
            status, headers, payload = _json_response(200, {"ok": True, "persisted": persist is not False})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

    if path == "/api/rag-mcp/test" and method == "POST":
        try:
            from spinalhdl_enhance.tools.rag_mcp_tool import RAGMCPTool

            tool = RAGMCPTool()
            # Use a lightweight test topic to probe connectivity
            result = tool._run(topic="counter", max_snippets=1)
            last_status = tool.get_last_status()
            status, headers, payload = _json_response(200, {
                "ok": bool(last_status.get("ok")),
                "protocol": last_status.get("protocol", "local"),
                "endpoint": last_status.get("endpoint", ""),
                "message": last_status.get("message", ""),
                "has_snippets": bool(result and len(result) > 0),
            })
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
        except Exception as exc:
            status, headers, payload = _json_response(200, {
                "ok": False,
                "protocol": "local",
                "endpoint": "",
                "message": str(exc),
                "has_snippets": False,
            })
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/upload-prompt" and method == "POST":
        if not body:
            status, headers, payload = _json_response(400, {"error": "empty upload"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return
            
        # First try to decode as UTF-8 text (for .md, .txt)
        try:
            # Simple heuristic: if it contains null bytes, it's probably binary
            if b"\x00" not in body:
                text = body.decode("utf-8")
                # Exclude common binary headers that might happen to decode
                if not (text.startswith("%PDF-") or text.startswith("\x89PNG")):
                    status, headers, payload = _json_response(200, {"text": text, "file_size": len(body)})
                    await send({"type": "http.response.start", "status": status, "headers": headers})
                    await send({"type": "http.response.body", "body": payload})
                    return
        except UnicodeDecodeError:
            pass

        tmp_path = None
        try:
            from spinalhdl_enhance.prompt_entry import MinerUPromptExtractor, MinerUPromptOptions

            suffix = ".pdf"
            tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
            tmp.write(body)
            tmp.close()
            tmp_path = Path(tmp.name)

            if not MinerUPromptExtractor.is_document(tmp_path):
                status, headers, payload = _json_response(400, {"error": "unsupported file type; use PDF or common image formats"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return

            extractor = MinerUPromptExtractor(
                output_root=PROJECT_ROOT / "output",
                options=MinerUPromptOptions(),
            )
            text = extractor.extract_prompt(tmp_path)
            status, headers, payload = _json_response(200, {"text": text, "file_size": len(body)})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
        except Exception as exc:
            status, headers, payload = _json_response(500, {"error": f"extraction failed: {exc}"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        return

    if path == "/api/v1/agent/runs" and method == "POST":
        try:
            data = _materialize_text_prompt_payload(_read_body(body))
        except Exception as exc:
            status, headers, payload = _json_response(400, {"error": f"Failed to read prompt file: {exc}"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return
        if not isinstance(data, dict):
            status, headers, payload = _json_response(400, {"error": "Invalid body: expected JSON object"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        prompt = str(data.get("prompt", "")).strip()
        if not prompt:
            status, headers, payload = _json_response(400, {"error": "prompt is required"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        max_iterations = _coerce_max_iterations(data.get("max_iterations", os.getenv("MAX_ITERATIONS", "3")))
        hdl_target = str(data.get("hdl_target", os.getenv("HDL_TARGET", "spinalhdl"))).strip() or "spinalhdl"
        syntax_value = data.get("syntax_check", data.get("verilator_syntax", os.getenv("ENABLE_VERILATOR_SYNTAX_CHECK", "1")))
        simulation_value = data.get("simulation", data.get("verilator_simulation", os.getenv("ENABLE_VERILATOR_SIMULATION", "1")))
        waveform_value = data.get("waveform", data.get("verilator_waveform", os.getenv("ENABLE_WAVEFORM", "1")))
        workflow_raw = data.get("workflow_file")
        if workflow_raw is None:
            workflow_raw = os.getenv("SPINALHDL_WORKFLOW_FILE", "")
        agent_raw = data.get("agent_name")
        if agent_raw is None:
            agent_raw = os.getenv("HDL_AGENT_NAME", "HDLAgent")

        sess = _SESSIONS.create(
            prompt=prompt,
            max_iterations=max_iterations,
            hdl_target=hdl_target,
            verilator_syntax=_bool_from_value(syntax_value, True),
            verilator_simulation=_bool_from_value(simulation_value, True),
            verilator_waveform=_bool_from_value(waveform_value, True),
            workflow_file=(str(workflow_raw).strip() or None),
            agent_name=(str(agent_raw).strip() or None),
        )
        status, headers, payload = _json_response(202, _agent_run_payload(sess, include_details=False))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path.startswith("/api/v1/agent/runs/"):
        parts = path.split("/")
        session_id = parts[5] if len(parts) >= 6 else ""
        sess = _SESSIONS.get(session_id)
        if sess is None:
            status, headers, payload = _json_response(404, {"error": "session not found"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        subpath = parts[6] if len(parts) >= 7 else ""
        if method == "GET" and subpath in {"", "status"}:
            status, headers, payload = _json_response(200, _agent_run_payload(sess, include_details=True))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        if method == "GET" and subpath == "events":
            await _send_session_events(sess, send)
            return

        if method == "POST" and subpath == "stop":
            ok, message = _SESSIONS.stop(session_id)
            status_code = 200 if ok else 409
            status, headers, payload = _json_response(status_code, {"ok": ok, "message": message, **_agent_run_links(session_id)})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        if method == "GET" and subpath == "file":
            path_text = (query.get("path") or [""])[0]
            file_path = sess.resolve_session_file(path_text)
            if file_path is None:
                status, headers, payload = _json_response(404, {"error": "file not found"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            try:
                raw = file_path.read_bytes()
            except Exception as exc:
                status, headers, payload = _json_response(500, {"error": str(exc)})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            content_type = _content_type_for_path(file_path)
            format_mode = (query.get("format") or ["raw"])[0]
            if format_mode == "json":
                revision = _file_revision(file_path, raw)
                is_text, text = _is_text_path(file_path, raw, content_type)
                payload_data = {
                    "path": path_text,
                    "content_type": content_type,
                    "is_text": is_text,
                    "revision": revision,
                }
                if is_text and text is not None:
                    payload_data["content"] = text
                status, headers, payload = _json_response(200, payload_data)
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            headers = [
                (b"content-type", content_type.encode("utf-8")),
                (b"cache-control", b"no-store"),
            ]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            await send({"type": "http.response.body", "body": raw})
            return

        if method == "POST" and subpath == "open-waveform":
            data = _read_body(body) or {}
            path_text = str(data.get("path", ""))
            file_path = sess.resolve_session_file(path_text)
            if file_path is None:
                status, headers, payload = _json_response(404, {"error": "vcd file not found"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            if file_path.suffix.lower() != ".vcd":
                status, headers, payload = _json_response(400, {"error": "not a vcd file"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            try:
                subprocess.Popen(
                    ["gtkwave", str(file_path.resolve())],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                status, headers, payload = _json_response(200, {"ok": True, "message": f"GTKWave launched for {path_text}"})
            except FileNotFoundError:
                status, headers, payload = _json_response(500, {"error": "gtkwave not found on server"})
            except Exception as exc:
                status, headers, payload = _json_response(500, {"error": f"failed to launch GTKWave: {exc}"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

    if path == "/api/sessions" and method == "POST":
        try:
            data = _materialize_text_prompt_payload(_read_body(body) or {})
        except Exception as exc:
            status, headers, payload = _json_response(400, {"error": f"Failed to read prompt file: {exc}"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return
        prompt = str(data.get("prompt", "")).strip()
        if not prompt:
            status, headers, payload = _json_response(400, {"error": "prompt is required"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return
        max_iterations = _coerce_max_iterations(data.get("max_iterations", os.getenv("MAX_ITERATIONS", "3")))
        hdl_target = str(data.get("hdl_target", os.getenv("HDL_TARGET", "spinalhdl"))).strip() or "spinalhdl"
        syntax_value = data.get("syntax_check", data.get("verilator_syntax", os.getenv("ENABLE_VERILATOR_SYNTAX_CHECK", "1")))
        simulation_value = data.get("simulation", data.get("verilator_simulation", os.getenv("ENABLE_VERILATOR_SIMULATION", "1")))
        waveform_value = data.get("waveform", data.get("verilator_waveform", os.getenv("ENABLE_WAVEFORM", "1")))
        workflow_raw = data.get("workflow_file")
        if workflow_raw is None:
            workflow_raw = os.getenv("SPINALHDL_WORKFLOW_FILE", "")
        agent_raw = data.get("agent_name")
        if agent_raw is None:
            agent_raw = os.getenv("HDL_AGENT_NAME", "HDLAgent")

        sess = _SESSIONS.create(
            prompt=prompt,
            max_iterations=max_iterations,
            hdl_target=hdl_target,
            verilator_syntax=_bool_from_value(syntax_value, True),
            verilator_simulation=_bool_from_value(simulation_value, True),
            verilator_waveform=_bool_from_value(waveform_value, True),
            workflow_file=(str(workflow_raw).strip() or None),
            agent_name=(str(agent_raw).strip() or None),
        )
        status, headers, payload = _json_response(200, {"session_id": sess.session_id})
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/code/generate" and method == "POST":
        request_data = _materialize_text_prompt_payload(_read_body(body) or {})
        status_code, payload_data = await _run_blocking_api(handle_code_generate_request, request_data)
        status, headers, payload = _json_response(status_code, payload_data)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/lint/analyze" and method == "POST":
        status_code, payload_data = await _run_blocking_api(handle_lint_analyze_request, _read_body(body) or {})
        status, headers, payload = _json_response(status_code, payload_data)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/lint/fix" and method == "POST":
        status_code, payload_data = await _run_blocking_api(handle_lint_fix_request, _read_body(body) or {})
        status, headers, payload = _json_response(status_code, payload_data)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/property/generate" and method == "POST":
        request_data = _materialize_text_prompt_payload(_read_body(body) or {})
        status_code, payload_data = await _run_blocking_api(handle_property_generate_request, request_data)
        status, headers, payload = _json_response(status_code, payload_data)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path == "/api/property/validate" and method == "POST":
        status_code, payload_data = await _run_blocking_api(handle_property_validate_request, _read_body(body) or {})
        status, headers, payload = _json_response(status_code, payload_data)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path.startswith("/api/sessions/") and path.endswith("/stop") and method == "POST":
        parts = path.split("/")
        session_id = parts[3] if len(parts) >= 5 else ""
        ok, message = _SESSIONS.stop(session_id)
        status_code = 200 if ok else (404 if message == "session not found" else 409)
        status, headers, payload = _json_response(status_code, {"ok": ok, "message": message})
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})
        return

    if path.startswith("/api/sessions/") and path.endswith("/events") and method == "GET":
        parts = path.split("/")
        session_id = parts[3] if len(parts) >= 5 else ""
        sess = _SESSIONS.get(session_id)
        if sess is None:
            status, headers, payload = _json_response(404, {"error": "session not found"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=2000)
        sess.add_subscriber(loop=loop, queue=queue)

        headers = [
            (b"content-type", b"text/event-stream; charset=utf-8"),
            (b"cache-control", b"no-store"),
            (b"connection", b"keep-alive"),
        ]
        await send({"type": "http.response.start", "status": 200, "headers": headers})

        # Initial snapshot
        snap = sess.snapshot()
        init_payload = json_dumps(
            {
                "status": snap.get("status", {}),
                "logs": snap.get("logs", []),
                "done": snap.get("done", False),
                "error": snap.get("error", ""),
                "details": sess.detail_snapshot(),
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": f"event: snapshot\ndata: {init_payload}\n\n".encode("utf-8"),
                "more_body": True,
            }
        )

        async def _pump() -> None:
            # Keepalive to prevent proxies closing idle connections
            next_keepalive = time.time() + 12.0
            try:
                while True:
                    timeout = max(0.2, next_keepalive - time.time())
                    try:
                        ev = await asyncio.wait_for(queue.get(), timeout=timeout)
                    except asyncio.TimeoutError:
                        ev = {"type": "keepalive"}
                    if ev.get("type") == "keepalive":
                        next_keepalive = time.time() + 12.0
                        await send(
                            {
                                "type": "http.response.body",
                                "body": b": keepalive\n\n",
                                "more_body": True,
                            }
                        )
                        continue
                    ev_type = str(ev.get("type", "message"))
                    data = json_dumps(ev)
                    payload = f"event: {ev_type}\ndata: {data}\n\n".encode("utf-8")
                    await send({"type": "http.response.body", "body": payload, "more_body": True})
            finally:
                sess.remove_subscriber(queue)

        await _pump()
        return

    if path.startswith("/api/sessions/") and method in {"GET", "PUT"}:
        parts = path.split("/")
        session_id = parts[3] if len(parts) >= 4 else ""
        sess = _SESSIONS.get(session_id)
        if sess is None:
            status, headers, payload = _json_response(404, {"error": "session not found"})
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        if len(parts) == 4 or (len(parts) == 5 and parts[4] == ""):
            view_mode = (query.get("view") or ["full"])[0]
            snapshot = sess.snapshot()
            if view_mode == "details":
                payload_data = {
                    "session_id": snapshot.get("session_id"),
                    "created_at": snapshot.get("created_at"),
                    "status": snapshot.get("status", {}),
                    "done": snapshot.get("done", False),
                    "error": snapshot.get("error", ""),
                    "details": sess.detail_snapshot(),
                }
            else:
                payload_data = {
                    **snapshot,
                    "details": sess.detail_snapshot(),
                }
            status, headers, payload = _json_response(
                200,
                payload_data,
            )
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        if len(parts) >= 5 and parts[4] == "file" and method == "GET":
            path_text = (query.get("path") or [""])[0]
            file_path = sess.resolve_session_file(path_text)
            if file_path is None:
                status, headers, payload = _json_response(404, {"error": "file not found"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            try:
                raw = file_path.read_bytes()
            except Exception as exc:
                status, headers, payload = _json_response(500, {"error": str(exc)})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            content_type = _content_type_for_path(file_path)
            format_mode = (query.get("format") or ["raw"])[0]
            if format_mode == "json":
                revision = _file_revision(file_path, raw)
                is_text, text = _is_text_path(file_path, raw, content_type)
                payload_data = {
                    "path": path_text,
                    "content_type": content_type,
                    "is_text": is_text,
                    "revision": revision,
                }
                if is_text and text is not None:
                    payload_data["content"] = text
                status, headers, payload = _json_response(200, payload_data)
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            headers = [
                (b"content-type", content_type.encode("utf-8")),
                (b"cache-control", b"no-store"),
            ]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
            await send({"type": "http.response.body", "body": raw})
            return

        if len(parts) >= 5 and parts[4] == "file" and method == "PUT":
            data = _read_body(body) or {}
            path_text = str(data.get("path", "") or "").strip()
            file_path = sess.resolve_session_file(path_text)
            if file_path is None:
                status, headers, payload = _json_response(404, {"error": "file not found"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            try:
                current_raw = file_path.read_bytes()
                current_revision = _file_revision(file_path, current_raw)
                content_type = _content_type_for_path(file_path)
                is_text, _ = _is_text_path(file_path, current_raw, content_type)
            except Exception as exc:
                status, headers, payload = _json_response(500, {"error": str(exc)})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            if not is_text:
                status, headers, payload = _json_response(400, {"error": "file is not editable text"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return

            expected_revision = {
                "mtime_ns": int(((data.get("expected_revision") or {}).get("mtime_ns") or 0) or 0),
                "sha256": str(((data.get("expected_revision") or {}).get("sha256") or "")),
            }
            force = bool(data.get("force"))
            if not force and expected_revision != current_revision:
                status, headers, payload = _json_response(
                    409,
                    {
                        "error": "stale_revision",
                        "path": path_text,
                        "revision": current_revision,
                        "server_content": _decode_text(current_raw) or "",
                        "content_type": content_type,
                    },
                )
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return

            content = data.get("content")
            if not isinstance(content, str):
                status, headers, payload = _json_response(400, {"error": "content must be a string"})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            try:
                file_path.write_text(content, encoding="utf-8")
                new_raw = file_path.read_bytes()
                new_revision = _file_revision(file_path, new_raw)
            except Exception as exc:
                status, headers, payload = _json_response(500, {"error": str(exc)})
                await send({"type": "http.response.start", "status": status, "headers": headers})
                await send({"type": "http.response.body", "body": payload})
                return
            status, headers, payload = _json_response(
                200,
                {
                    "path": path_text,
                    "saved": True,
                    "revision": new_revision,
                },
            )
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

    # fallthrough
    status, headers, payload = _json_response(404, {"error": f"Not found: {method} {path}"})
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": payload})


def run(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="HDLAgent web GUI (ASGI via uvicorn)")
    parser.add_argument("--host", default=os.getenv("HDL_AGENT_WEB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("HDL_AGENT_WEB_PORT", "8011")))
    args = parser.parse_args(argv)

    uvicorn.run(
        "spinalhdl_enhance.web.server:app",
        host=args.host,
        port=args.port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    run()
