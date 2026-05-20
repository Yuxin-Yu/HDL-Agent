"""RAG MCP retrieval tool for HDL snippets.

This tool supports:
1) Local fallback snippets (offline)
2) Generic HTTP endpoint mode (legacy compatibility)
3) RAG MCP HTTP mode: POST /api/tools
4) RAG MCP SSE mode: GET /sse + POST /messages
"""

from __future__ import annotations

import json
import os
import re
from typing import Type

from crewai.tools import BaseTool
from pydantic import BaseModel, Field, PrivateAttr


class RAGMCPInput(BaseModel):
    """Input schema for RAG MCP retrieval."""

    topic: str = Field(..., description="Topic keywords, separated by commas or spaces.")
    max_snippets: int = Field(default=3, description="Maximum snippets to return.")


class RAGMCPTool(BaseTool):
    """Retrieve relevant HDL snippets for prompt enhancement via RAG MCP."""

    name: str = "RAG MCP Retrieval"
    description: str = (
        "Returns HDL syntax snippets and best-practice notes that match the "
        "input topic keywords. Uses local snippets by default and can call an "
        "external API when RAG_MCP_API_URL or RAG_MCP_URL is configured."
    )
    args_schema: Type[BaseModel] = RAGMCPInput
    _last_status: dict[str, str | bool] = PrivateAttr(default_factory=dict)

    _LOCAL_KB = [
        {
            "title": "Counter with async reset",
            "tags": ["counter", "async reset", "asynchronous", "reset", "increment"],
            "snippet": """import spinal.core._
import spinal.lib._

case class Counter8() extends Component {
  val io = new Bundle {
    val enable = in Bool()
    val value  = out UInt(8 bits)
  }

  val cnt = Reg(UInt(8 bits)) init(0)
  when(io.enable) {
    cnt := cnt + 1
  }
  io.value := cnt
}""",
        },
        {
            "title": "FSM skeleton",
            "tags": ["fsm", "state machine", "state", "transition"],
            "snippet": """import spinal.core._
import spinal.lib._

case class ExampleFsm() extends Component {
  val io = new Bundle {
    val start = in Bool()
    val done  = out Bool()
  }
  val fsm = new StateMachine {
    val idle: State = new State with EntryPoint
    val busy: State = new State
    io.done := False
    idle.whenIsActive {
      when(io.start) { goto(busy) }
    }
    busy.whenIsActive {
      io.done := True
      goto(idle)
    }
  }
}""",
        },
        {
            "title": "Combinational logic",
            "tags": ["mux", "combinational", "logic", "switch", "when"],
            "snippet": """import spinal.core._
import spinal.lib._

case class MuxExample() extends Component {
  val io = new Bundle {
    val sel = in UInt(2 bits)
    val a   = in UInt(8 bits)
    val b   = in UInt(8 bits)
    val y   = out UInt(8 bits)
  }
  io.y := io.a
  switch(io.sel) {
    is(0) { io.y := io.a }
    is(1) { io.y := io.b }
    default { io.y := 0 }
  }
}""",
        },
        {
            "title": "Clock domain and register style",
            "tags": ["clock", "register", "reg", "synchronous", "pipeline"],
            "snippet": """import spinal.core._
import spinal.lib._

case class PipeReg() extends Component {
  val io = new Bundle {
    val din  = in UInt(16 bits)
    val dout = out UInt(16 bits)
  }
  val stage = RegNext(io.din) init(0)
  io.dout := stage
}""",
        },
        {
            "title": "Chisel module skeleton",
            "tags": ["chisel", "module", "io", "bundle", "uint", "clock", "reset"],
            "snippet": """package projectname

import chisel3._
import chisel3.util._

class GeneratedTop extends Module {
  val io = IO(new Bundle {
    val din = Input(UInt(8.W))
    val dout = Output(UInt(8.W))
  })

  io.dout := io.din
}""",
        },
        {
            "title": "Chisel template main object",
            "tags": ["chisel", "template", "chisel-template", "emit verilog", "circt", "stage"],
            "snippet": """package projectname

import chisel3._
import chisel3.util._
import _root_.circt.stage.ChiselStage

object GeneratedTopMain extends App {
  ChiselStage.emitSystemVerilogFile(
    new GeneratedTop,
    firtoolOpts = Array("-disable-all-randomization", "-strip-debug-info")
  )
}""",
        },
    ]

    def _run(self, topic: str, max_snippets: int = 3) -> str:
        enabled_raw = os.getenv("RAG_MCP_ENABLED", "true").strip().lower()
        if enabled_raw in {"0", "false", "no", "off"}:
            self._set_status(
                ok=False,
                mode="disabled",
                protocol="disabled",
                endpoint="",
                message="RAG MCP is disabled",
            )
            return ""
        remote = self._fetch_remote(topic=topic, max_snippets=max_snippets)
        if remote:
            return remote
        local = self._fetch_local(topic=topic, max_snippets=max_snippets)
        if not self._last_status:
            self._set_status(
                ok=True,
                mode="local",
                protocol="local",
                endpoint="",
                message="Using local fallback snippets",
            )
        return local

    def get_last_status(self) -> dict[str, str | bool]:
        return dict(self._last_status)

    def _set_status(
        self,
        ok: bool,
        mode: str,
        protocol: str,
        endpoint: str,
        message: str,
    ) -> None:
        self._last_status = {
            "ok": ok,
            "mode": mode,
            "protocol": protocol,
            "endpoint": endpoint,
            "message": message,
        }

    def _fetch_remote(self, topic: str, max_snippets: int) -> str:
        protocol = self._resolve_mcp_protocol()
        if protocol in {"http", "sse"}:
            return self._fetch_rag_mcp(topic=topic, protocol=protocol)
        endpoint = os.getenv("RAG_MCP_API_URL", "").strip()
        if not endpoint and protocol != "api":
            endpoint = os.getenv("RAG_MCP_URL", "").strip()
        if not endpoint:
            return ""

        token = os.getenv("RAG_MCP_API_TOKEN", "").strip() or os.getenv("RAG_MCP_TOKEN", "").strip()
        timeout = self._resolve_timeout(default=20)
        try:
            import requests

            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            payload = {"topic": topic, "max_snippets": max_snippets}
            response = requests.post(endpoint, headers=headers, json=payload, timeout=timeout)
            response.raise_for_status()
            data = response.json()
            self._set_status(
                ok=True,
                mode="remote",
                protocol="api",
                endpoint=endpoint,
                message="Generic API retrieval succeeded",
            )
            return json.dumps(data, ensure_ascii=False, indent=2)
        except Exception as exc:  # pragma: no cover - best effort remote call
            self._set_status(
                ok=False,
                mode="remote",
                protocol="api",
                endpoint=endpoint,
                message=str(exc),
            )
            return ""

    def _fetch_rag_mcp(self, topic: str, protocol: str) -> str:
        base_url = self._resolve_rag_mcp_base_url(protocol=protocol)
        if not base_url:
            self._set_status(
                ok=False,
                mode="rag_mcp",
                protocol=protocol,
                endpoint="",
                message="Missing RAG_MCP_BASE_URL/RAG_MCP_URL",
            )
            return ""

        token = os.getenv("RAG_MCP_TOKEN", "").strip() or os.getenv("RAG_MCP_API_TOKEN", "").strip()
        timeout = self._resolve_timeout(default=20)
        arguments = self._build_rag_mcp_args(topic=topic)

        try:
            import requests

            if protocol == "http":
                response = self._rag_mcp_http_call(
                    requests_module=requests,
                    base_url=base_url,
                    token=token,
                    timeout=timeout,
                    arguments=arguments,
                )
            else:
                response = self._rag_mcp_sse_call(
                    requests_module=requests,
                    base_url=base_url,
                    token=token,
                    timeout=timeout,
                    arguments=arguments,
                )

            text = self._extract_rag_mcp_text(response)
            self._set_status(
                ok=True,
                mode="rag_mcp",
                protocol=protocol,
                endpoint=base_url,
                message="RAG MCP retrieval succeeded",
            )
            return text
        except Exception as exc:  # pragma: no cover - network/runtime variability
            self._set_status(
                ok=False,
                mode="rag_mcp",
                protocol=protocol,
                endpoint=base_url,
                message=str(exc),
            )
            return ""

    @staticmethod
    def _resolve_timeout(default: int) -> int:
        timeout_raw = os.getenv("RAG_MCP_TIMEOUT", str(default)).strip() or str(default)
        try:
            return max(1, int(timeout_raw))
        except ValueError:
            return default

    @staticmethod
    def _resolve_mcp_protocol() -> str:
        raw = (
            os.getenv("RAG_MCP_TRANSPORT", "").strip().lower()
            or os.getenv("RAG_MCP_PROTOCOL", "").strip().lower()
        )
        if raw in {"http", "sse", "api"}:
            return raw

        mcp_url = os.getenv("RAG_MCP_URL", "").strip().lower()
        if mcp_url.endswith("/sse"):
            return "sse"
        if mcp_url.endswith("/api/tools") or mcp_url:
            return "http"
        if os.getenv("RAG_MCP_BASE_URL", "").strip():
            return "http"
        if os.getenv("RAG_MCP_API_URL", "").strip():
            return "api"
        return "local"

    @staticmethod
    def _resolve_rag_mcp_base_url(protocol: str) -> str:
        base_url = os.getenv("RAG_MCP_BASE_URL", "").strip()
        if not base_url:
            mcp_url = os.getenv("RAG_MCP_URL", "").strip()
            if mcp_url:
                if mcp_url.endswith("/sse"):
                    base_url = mcp_url[: -len("/sse")]
                elif mcp_url.endswith("/messages"):
                    base_url = mcp_url[: -len("/messages")]
                elif mcp_url.endswith("/api/tools"):
                    base_url = mcp_url[: -len("/api/tools")]
                else:
                    base_url = mcp_url

        if not base_url:
            host = os.getenv("RAG_MCP_HOST", "").strip()
            port = os.getenv("RAG_MCP_PORT", "").strip()
            scheme = os.getenv("RAG_MCP_SCHEME", "http").strip() or "http"
            if host:
                base_url = f"{scheme}://{host}:{port or '8080'}"

        if not base_url:
            return ""
        if base_url.endswith("/"):
            base_url = base_url[:-1]
        return base_url

    def _build_rag_mcp_args(self, topic: str) -> dict[str, str | int]:
        library_name = self._select_library(topic=topic)
        version = os.getenv("RAG_MCP_LIBRARY_VERSION", "latest").strip() or "latest"
        topic_match = os.getenv("RAG_MCP_TOPIC_MATCH", "literal").strip() or "literal"
        max_chars_raw = os.getenv("RAG_MCP_MAX_CHARACTERS", "6000").strip() or "6000"
        try:
            max_characters = max(500, int(max_chars_raw))
        except ValueError:
            max_characters = 6000
        return {
            "name": library_name,
            "version": version,
            "max_characters": max_characters,
            "topic": topic,
            "topic_match": topic_match,
        }

    def _select_library(self, topic: str) -> str:
        lowered = topic.lower()
        by_target = {
            "chisel": os.getenv("RAG_MCP_LIBRARY_CHISEL", "").strip(),
            "verilog": os.getenv("RAG_MCP_LIBRARY_VERILOG", "").strip(),
            "spinalhdl": os.getenv("RAG_MCP_LIBRARY_SPINALHDL", "").strip(),
        }
        if "chisel" in lowered and by_target["chisel"]:
            return by_target["chisel"]
        if "verilog" in lowered and by_target["verilog"]:
            return by_target["verilog"]
        if "spinal" in lowered and by_target["spinalhdl"]:
            return by_target["spinalhdl"]
        return os.getenv("RAG_MCP_LIBRARY", "spinalhdl").strip() or "spinalhdl"

    @staticmethod
    def _rag_mcp_http_call(
        requests_module: object,
        base_url: str,
        token: str,
        timeout: int,
        arguments: dict[str, str | int],
    ) -> dict:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        # RAG MCP deployments may expose one of several HTTP action endpoints.
        # Try compatibility paths first, then fallback to MCP JSON-RPC root.
        payload = {"tool": "get_library_docs", "arguments": arguments}
        for path in ("/api/tools", "/ui/actions"):
            response = requests_module.post(
                f"{base_url}{path}",
                headers=headers,
                json=payload,
                timeout=timeout,
            )
            if response.status_code == 404:
                continue
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict) and isinstance(data.get("result"), dict):
                return data["result"]
            return data

        rpc_payload = {
            "jsonrpc": "2.0",
            "id": "rag-mcp-http-call",
            "method": "tools/call",
            "params": {
                "toolName": "get_library_docs",
                "arguments": arguments,
            },
        }
        response = requests_module.post(
            f"{base_url}/",
            headers=headers,
            json=rpc_payload,
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("result"), dict):
            return data["result"]
        return data

    def _rag_mcp_sse_call(
        self,
        requests_module: object,
        base_url: str,
        token: str,
        timeout: int,
        arguments: dict[str, str | int],
    ) -> dict:
        headers = {"Accept": "text/event-stream"}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        with requests_module.get(
            f"{base_url}/sse",
            headers=headers,
            stream=True,
            timeout=(timeout, timeout * 4),
        ) as stream_resp:
            stream_resp.raise_for_status()
            session_id = ""
            iterator = stream_resp.iter_lines(chunk_size=1, decode_unicode=True)
            event_name = ""
            data_lines: list[str] = []
            for raw_line in iterator:
                line = (raw_line or "").strip()
                if not line:
                    if event_name == "session" and data_lines:
                        session_id = "\n".join(data_lines).strip()
                    event_name = ""
                    data_lines = []
                    if session_id:
                        break
                    continue
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event_name = line.split("event:", 1)[1].strip()
                    continue
                if line.startswith("data:"):
                    data_lines.append(line.split("data:", 1)[1].strip())
                    continue
                data_lines.append(line)

            if not session_id:
                raise RuntimeError("RAG MCP SSE handshake failed: session id not received")

            msg_headers = {
                "Content-Type": "application/json",
                "Mcp-Session-Id": session_id,
            }
            if token:
                msg_headers["Authorization"] = f"Bearer {token}"

            payload = {
                "sessionId": session_id,
                "tool": "get_library_docs",
                "arguments": arguments,
            }
            post_resp = requests_module.post(
                f"{base_url}/messages",
                headers=msg_headers,
                json=payload,
                timeout=timeout,
            )
            post_resp.raise_for_status()

            event_name = ""
            data_lines: list[str] = []
            for raw_line in iterator:
                line = (raw_line or "").strip()
                if not line:
                    if event_name == "message" and data_lines:
                        data = "\n".join(data_lines)
                        return json.loads(data)
                    event_name = ""
                    data_lines = []
                    continue
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event_name = line.split("event:", 1)[1].strip()
                    continue
                if line.startswith("data:"):
                    data_lines.append(line.split("data:", 1)[1].strip())
                    continue
                data_lines.append(line)
            raise RuntimeError("RAG MCP SSE call timed out waiting for message event")

    @staticmethod
    def _extract_rag_mcp_text(response: dict) -> str:
        if not isinstance(response, dict):
            return json.dumps(response, ensure_ascii=False, indent=2)
        if response.get("isError"):
            text = ""
            content = response.get("content")
            if isinstance(content, list) and content:
                first = content[0]
                if isinstance(first, dict):
                    text = str(first.get("text", "")).strip()
            raise RuntimeError(text or "RAG MCP returned tool error")
        content = response.get("content")
        if isinstance(content, list) and content:
            texts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    txt = str(item.get("text", "")).strip()
                    if txt:
                        texts.append(txt)
            if texts:
                return "\n\n".join(texts)
        return json.dumps(response, ensure_ascii=False, indent=2)

    def _fetch_local(self, topic: str, max_snippets: int) -> str:
        tokens = self._tokenize(topic)
        scored = []
        for item in self._LOCAL_KB:
            score = 0
            joined = " ".join(item["tags"]).lower()
            for tk in tokens:
                if tk in joined:
                    score += 1
            if score > 0:
                scored.append((score, item))
        if not scored:
            scored = [(1, self._LOCAL_KB[0])]
        scored.sort(key=lambda pair: pair[0], reverse=True)

        selected = [item for _, item in scored[: max(1, max_snippets)]]
        lines = []
        for idx, snippet in enumerate(selected, start=1):
            lines.append(f"[Snippet {idx}] {snippet['title']}")
            lines.append(snippet["snippet"])
        return "\n\n".join(lines)

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return [token for token in re.split(r"[\s,;:/]+", text.lower()) if token]
