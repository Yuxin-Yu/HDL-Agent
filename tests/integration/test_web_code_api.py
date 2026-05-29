from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.services.lint_assist_service import LintAnalyzeResponse, LintFixResponse
from spinalhdl_enhance.services.property_assist_service import (
    PropertyGenerateResponse,
    PropertyValidateResponse,
)
from spinalhdl_enhance.services.code_assist_service import CodeAssistResponse, QuickLintResult
from spinalhdl_enhance.web.server import _SESSIONS, app
from spinalhdl_enhance.web.sessions import RunSession
from spinalhdl_enhance.workflow_context import WorkflowContext


async def _call_http(
    method: str,
    path: str,
    *,
    query: dict[str, object] | None = None,
    body: bytes = b"",
) -> tuple[int, dict[str, str], bytes]:
    request_messages = [
        {
            "type": "http.request",
            "body": body,
            "more_body": False,
        }
    ]
    sent: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        if request_messages:
            return request_messages.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    await app(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "path": path,
            "query_string": urlencode(query or {}, doseq=True).encode("utf-8"),
            "headers": [],
        },
        receive,
        send,
    )

    start = next(item for item in sent if item["type"] == "http.response.start")
    body_message = next(item for item in sent if item["type"] == "http.response.body")
    headers = {
        k.decode("utf-8"): v.decode("utf-8")
        for k, v in start.get("headers", [])
    }
    return int(start["status"]), headers, body_message["body"]


async def _call_app(method: str, path: str, body: dict[str, object]) -> tuple[int, dict[str, object]]:
    status, _, raw = await _call_http(
        method,
        path,
        body=json.dumps(body).encode("utf-8"),
    )
    payload = json.loads(raw.decode("utf-8"))
    return status, payload


async def _call_html(method: str, path: str) -> tuple[int, str]:
    status, _, raw = await _call_http(method, path)
    return status, raw.decode("utf-8")


class _SessionFixture:
    def __init__(self, run_dir: Path, session_id: str = "sessfile") -> None:
        self.run_dir = run_dir
        self.session_id = session_id
        self.session = RunSession(session_id=session_id)
        self.session.status = {"output_dir": str(run_dir)}

    def __enter__(self) -> RunSession:
        _SESSIONS._sessions[self.session_id] = self.session
        return self.session

    def __exit__(self, exc_type, exc, tb) -> None:
        _SESSIONS._sessions.pop(self.session_id, None)


class WebCodeApiTest(unittest.TestCase):
    def test_root_endpoint_serves_homepage_shell_landmarks(self) -> None:
        status, payload = asyncio.run(_call_html("GET", "/"))

        self.assertEqual(status, 200)
        self.assertIn("HDLAgent Session Console", payload)
        self.assertIn('/static/index.css', payload)
        self.assertIn('/static/index.js', payload)
        self.assertIn("Agent Graph", payload)
        self.assertIn("Run Status", payload)
        self.assertIn("ACTIVE ASSIST", payload)
        self.assertIn("Workspace Dock", payload)
        self.assertIn('id="languageSelect"', payload)
        self.assertIn('id="runBtn"', payload)
        self.assertIn('id="stopBtn"', payload)
        self.assertIn('id="statusPanelToggle"', payload)
        self.assertIn('id="editorModePanel"', payload)
        self.assertIn('id="editorTextarea"', payload)

    def test_static_assets_are_served_from_web_root(self) -> None:
        css_status, css_payload = asyncio.run(_call_html("GET", "/static/index.css"))
        js_status, js_payload = asyncio.run(_call_html("GET", "/static/index.js"))

        self.assertEqual(css_status, 200)
        self.assertEqual(js_status, 200)
        self.assertIn(".editorSurface{", css_payload)
        self.assertIn("async function saveEditorTab", js_payload)
        self.assertIn('if(isTabDirty(tab) && !window.confirm(t("editor.alert.unsaved")))', js_payload)

    def test_session_file_json_read_returns_revision_for_text_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            file_path = run_dir / "final.scala"
            file_path.write_text('object Demo { val x = 1 }\\n', encoding="utf-8")
            with _SessionFixture(run_dir):
                status, headers, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/sessions/sessfile/file",
                        query={"path": "final.scala", "format": "json"},
                    )
                )

        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assertEqual(payload["path"], "final.scala")
        self.assertTrue(payload["is_text"])
        self.assertIn("content", payload)
        self.assertIn("revision", payload)
        self.assertGreater(payload["revision"]["mtime_ns"], 0)
        self.assertTrue(payload["revision"]["sha256"])

    def test_session_file_put_persists_when_revision_matches(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            file_path = run_dir / "module.v"
            file_path.write_text("module Demo; endmodule\\n", encoding="utf-8")
            with _SessionFixture(run_dir):
                _, _, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/sessions/sessfile/file",
                        query={"path": "module.v", "format": "json"},
                    )
                )
                initial = json.loads(raw.decode("utf-8"))
                status, _, save_raw = asyncio.run(
                    _call_http(
                        "PUT",
                        "/api/sessions/sessfile/file",
                        body=json.dumps(
                            {
                                "path": "module.v",
                                "content": "module Demo; wire ok; endmodule\\n",
                                "expected_revision": initial["revision"],
                            }
                        ).encode("utf-8"),
                    )
                )

            save_payload = json.loads(save_raw.decode("utf-8"))
            persisted = file_path.read_text(encoding="utf-8")

        self.assertEqual(status, 200)
        self.assertTrue(save_payload["saved"])
        self.assertIn("revision", save_payload)
        self.assertIn("wire ok", persisted)

    def test_session_file_put_rejects_stale_revision_with_server_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            file_path = run_dir / "final.v"
            file_path.write_text("module Demo; endmodule\\n", encoding="utf-8")
            with _SessionFixture(run_dir):
                _, _, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/sessions/sessfile/file",
                        query={"path": "final.v", "format": "json"},
                    )
                )
                initial = json.loads(raw.decode("utf-8"))
                file_path.write_text("module Demo; wire newer; endmodule\\n", encoding="utf-8")
                status, _, conflict_raw = asyncio.run(
                    _call_http(
                        "PUT",
                        "/api/sessions/sessfile/file",
                        body=json.dumps(
                            {
                                "path": "final.v",
                                "content": "module Demo; wire local; endmodule\\n",
                                "expected_revision": initial["revision"],
                            }
                        ).encode("utf-8"),
                    )
                )

        payload = json.loads(conflict_raw.decode("utf-8"))
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"], "stale_revision")
        self.assertIn("wire newer", payload["server_content"])
        self.assertIn("revision", payload)

    def test_session_file_route_rejects_paths_outside_run_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            (run_dir / "safe.txt").write_text("safe\\n", encoding="utf-8")
            with _SessionFixture(run_dir):
                status, _, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/sessions/sessfile/file",
                        query={"path": "../outside.txt", "format": "json"},
                    )
                )

        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "file not found")

    def test_session_file_json_marks_binary_payload_non_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            blob_path = run_dir / "wave.bin"
            blob_path.write_bytes(b"\x00\xff\x10\x80")
            with _SessionFixture(run_dir):
                status, _, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/sessions/sessfile/file",
                        query={"path": "wave.bin", "format": "json"},
                    )
                )

        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertFalse(payload["is_text"])
        self.assertNotIn("content", payload)

    def test_session_file_json_treats_utf8_unknown_extension_as_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            file_path = run_dir / "notes.custom"
            file_path.write_text("plain utf8 text\\n", encoding="utf-8")
            with _SessionFixture(run_dir):
                status, _, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/sessions/sessfile/file",
                        query={"path": "notes.custom", "format": "json"},
                    )
                )

        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(payload["is_text"])
        self.assertEqual(payload["content"], "plain utf8 text\\n")

    def test_agent_runs_create_returns_async_payload_and_forwards_config(self) -> None:
        fake_session = RunSession(session_id="apirun123")
        fake_session.status = {
            "run_status": "idle",
            "hdl_target": "verilog",
            "max_iterations": 2,
            "verilator_syntax": False,
            "verilator_simulation": True,
            "workflow_file": "workflow.yaml",
            "agent_name": "HDLAgent",
            "prompt": "Implement a UART",
        }
        with patch(
            "spinalhdl_enhance.web.server._SESSIONS.create",
            return_value=fake_session,
        ) as create_mock:
            status, payload = asyncio.run(
                _call_app(
                    "POST",
                    "/api/v1/agent/runs",
                    {
                        "prompt": "Implement a UART",
                        "hdl_target": "verilog",
                        "max_iterations": 2,
                        "syntax_check": False,
                        "simulation": True,
                        "workflow_file": "workflow.yaml",
                        "agent_name": "HDLAgent",
                    },
                )
            )

        self.assertEqual(status, 202)
        self.assertEqual(payload["session_id"], "apirun123")
        self.assertEqual(payload["run_status"], "idle")
        self.assertEqual(payload["status_url"], "/api/v1/agent/runs/apirun123")
        self.assertEqual(payload["events_url"], "/api/v1/agent/runs/apirun123/events")
        create_mock.assert_called_once_with(
            prompt="Implement a UART",
            max_iterations=2,
            hdl_target="verilog",
            verilator_syntax=False,
            verilator_simulation=True,
            verilator_waveform=True,
            workflow_file="workflow.yaml",
            agent_name="HDLAgent",
        )

    def test_agent_runs_create_rejects_invalid_body_and_missing_prompt(self) -> None:
        invalid_status, invalid_payload = asyncio.run(
            _call_app("POST", "/api/v1/agent/runs", [])
        )
        missing_status, missing_payload = asyncio.run(
            _call_app("POST", "/api/v1/agent/runs", {})
        )

        self.assertEqual(invalid_status, 400)
        self.assertEqual(invalid_payload["error"], "Invalid body: expected JSON object")
        self.assertEqual(missing_status, 400)
        self.assertEqual(missing_payload["error"], "prompt is required")

    def test_agent_runs_status_returns_details_and_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            (run_dir / "pipeline_result.json").write_text('{"success": true}', encoding="utf-8")
            with _SessionFixture(run_dir, session_id="apistatus") as session:
                session.status.update(
                    {
                        "run_status": "success",
                        "output_dir": str(run_dir),
                        "hdl_target": "spinalhdl",
                    }
                )
                session.done = True
                session.result = {"success": True, "module_name": "DemoTop"}
                status, payload = asyncio.run(
                    _call_app("GET", "/api/v1/agent/runs/apistatus", {})
                )

        self.assertEqual(status, 200)
        self.assertEqual(payload["session_id"], "apistatus")
        self.assertEqual(payload["run_status"], "success")
        self.assertTrue(payload["done"])
        self.assertEqual(payload["result"]["module_name"], "DemoTop")
        self.assertEqual(payload["files_url"], "/api/v1/agent/runs/apistatus/file")
        self.assertIn("details", payload)
        self.assertEqual(payload["details"]["pipeline_result"], {"success": True})

    def test_agent_runs_stop_requests_session_stop(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            with _SessionFixture(run_dir, session_id="apistop") as session:
                session.status.update({"run_status": "running", "output_dir": str(run_dir)})
                status, payload = asyncio.run(
                    _call_app("POST", "/api/v1/agent/runs/apistop/stop", {})
                )
                snapshot = session.snapshot()

        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["stop_url"], "/api/v1/agent/runs/apistop/stop")
        self.assertTrue(snapshot["stop_requested"])
        self.assertEqual(snapshot["status"]["run_status"], "stopping")

    def test_agent_runs_file_json_reads_session_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            file_path = run_dir / "final.v"
            file_path.write_text("module Demo; endmodule\\n", encoding="utf-8")
            with _SessionFixture(run_dir, session_id="apifile"):
                status, _, raw = asyncio.run(
                    _call_http(
                        "GET",
                        "/api/v1/agent/runs/apifile/file",
                        query={"path": "final.v", "format": "json"},
                    )
                )

        payload = json.loads(raw.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(payload["is_text"])
        self.assertEqual(payload["content"], "module Demo; endmodule\\n")

    def test_agent_runs_unknown_session_returns_404(self) -> None:
        status, payload = asyncio.run(
            _call_app("GET", "/api/v1/agent/runs/missing", {})
        )

        self.assertEqual(status, 404)
        self.assertEqual(payload["error"], "session not found")

    def test_code_generate_endpoint_returns_service_payload(self) -> None:
        mocked_response = CodeAssistResponse(
            session_id="sess123",
            run_id="run123",
            status="ok",
            artifact_id="rtl_v1",
            rtl_path="/tmp/final_src.v",
            verilog_path="/tmp/final.v",
            testbench_path="/tmp/final_tb.v",
            design_session_path="/tmp/design_session.json",
            quick_lint=QuickLintResult(passed=True, issue_count=0, log="skipped"),
            result={"success": True},
        )
        with patch(
            "spinalhdl_enhance.api.code_api.CAPABILITY_WORKFLOW_COORDINATOR.generate_code",
            return_value=mocked_response,
        ):
            status, payload = asyncio.run(
                _call_app(
                    "POST",
                    "/api/code/generate",
                    {
                        "prompt": "Implement an APB slave register block",
                        "hdl_target": "verilog",
                        "generate_testbench": True,
                    },
                )
            )

        self.assertEqual(status, 200)
        self.assertEqual(payload["session_id"], "sess123")
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["quick_lint"]["issue_count"], 0)

    def test_code_generate_materializes_markdown_prompt_path_preserving_newlines(self) -> None:
        mocked_response = CodeAssistResponse(
            session_id="sessmd",
            run_id="runmd",
            status="ok",
            artifact_id="rtl_v1",
            rtl_path="/tmp/final_src.v",
            verilog_path="/tmp/final.v",
            testbench_path="/tmp/final_tb.v",
            design_session_path="/tmp/design_session.json",
            quick_lint=QuickLintResult(passed=True, issue_count=0, log="skipped"),
            result={"success": True},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_path = Path(tmpdir) / "riscv.md"
            prompt_path.write_text("# RISC-V\n\n---\n\n## 6.2 指令存储器模块\n", encoding="utf-8")
            with patch(
                "spinalhdl_enhance.api.code_api.CAPABILITY_WORKFLOW_COORDINATOR.generate_code",
                return_value=mocked_response,
            ) as generate_mock:
                status, payload = asyncio.run(
                    _call_app(
                        "POST",
                        "/api/code/generate",
                        {
                            "prompt": str(prompt_path),
                            "hdl_target": "verilog",
                        },
                    )
                )

        sent_payload = generate_mock.call_args.args[0]
        self.assertEqual(status, 200)
        self.assertEqual(payload["session_id"], "sessmd")
        self.assertIn("# RISC-V\n\n---\n\n## 6.2", sent_payload["prompt"])
        self.assertEqual(sent_payload["prompt_source_path"], str(prompt_path.resolve()))

    def test_agent_runs_materializes_markdown_prompt_path(self) -> None:
        fake_session = RunSession(session_id="apimd")
        fake_session.status = {"run_status": "idle"}
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_path = Path(tmpdir) / "doc.md"
            prompt_path.write_text("# Title\n\n## 6.1 PC\n", encoding="utf-8")
            with patch(
                "spinalhdl_enhance.web.server._SESSIONS.create",
                return_value=fake_session,
            ) as create_mock:
                status, payload = asyncio.run(
                    _call_app(
                        "POST",
                        "/api/v1/agent/runs",
                        {
                            "prompt": str(prompt_path),
                            "hdl_target": "verilog",
                        },
                    )
                )

        self.assertEqual(status, 202)
        self.assertEqual(payload["session_id"], "apimd")
        self.assertIn("# Title\n\n## 6.1 PC", create_mock.call_args.kwargs["prompt"])

    def test_lint_endpoints_return_service_payloads(self) -> None:
        analyze_response = LintAnalyzeResponse(
            session_id="sesslint",
            run_id="runlint",
            status="issues_found",
            verilog_path="/tmp/final.v",
            lint_report_path="/tmp/lint_report.json",
            issue_count=2,
            summary={"error": 1, "warning": 1, "info": 0, "total": 2},
            issues=[{"rule_id": "trailing_comma_port_list"}],
            design_session_path="/tmp/design_session.json",
        )
        fix_response = LintFixResponse(
            session_id="sesslint",
            run_id="fixrun",
            status="ok",
            original_verilog_path="/tmp/final.v",
            fixed_verilog_path="/tmp/fixed.v",
            lint_report_path="/tmp/lint_report.json",
            validate_report_path="/tmp/validate_report.json",
            fix_plan_path="/tmp/fix_plan.json",
            equivalence_path="/tmp/equivalence.json",
            diff_path="/tmp/fix.diff",
            issue_count_before=2,
            issue_count_after=0,
            compile_passed=True,
            equivalence_passed=True,
            proposals=[{"proposal_id": "p1"}],
            design_session_path="/tmp/design_session.json",
        )
        with patch(
            "spinalhdl_enhance.api.lint_api.CAPABILITY_WORKFLOW_COORDINATOR.analyze_lint",
            return_value=analyze_response,
        ), patch(
            "spinalhdl_enhance.api.lint_api.CAPABILITY_WORKFLOW_COORDINATOR.fix_lint",
            return_value=fix_response,
        ):
            analyze_status, analyze_payload = asyncio.run(
                _call_app(
                    "POST",
                    "/api/lint/analyze",
                    {"session_id": "sesslint"},
                )
            )
            fix_status, fix_payload = asyncio.run(
                _call_app(
                    "POST",
                    "/api/lint/fix",
                    {"session_id": "sesslint"},
                )
            )

        self.assertEqual(analyze_status, 200)
        self.assertEqual(analyze_payload["issue_count"], 2)
        self.assertEqual(fix_status, 200)
        self.assertTrue(fix_payload["compile_passed"])

    def test_capability_routes_inherit_workflow_context_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_sesslint"
            verilog_path = run_dir / "lint" / "fixed.v"
            property_set_path = run_dir / "property" / "property_set.json"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            property_set_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text("module Demo; endmodule\n", encoding="utf-8")
            property_set_path.write_text("{}", encoding="utf-8")

            service = DesignSessionService(run_dir)
            service.create(
                prompt="",
                run_id="sesslint",
                session_id="sesslint",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )
            service.set_workflow_context(
                WorkflowContext(
                    session_id="sesslint",
                    output_dir=str(run_dir.resolve()),
                    current_mode="property",
                    selected_verilog_path=str(verilog_path.resolve()),
                    selected_property_set_path=str(property_set_path.resolve()),
                    top_module="Demo",
                )
            )

            analyze_response = LintAnalyzeResponse(
                session_id="sesslint",
                run_id="runlint",
                status="issues_found",
                verilog_path=str(verilog_path),
                lint_report_path=str(run_dir / "lint" / "lint_report.json"),
                issue_count=2,
                summary={"error": 1, "warning": 1, "info": 0, "total": 2},
                issues=[{"rule_id": "demo"}],
                design_session_path=str(run_dir / "design_session.json"),
            )
            validate_response = PropertyValidateResponse(
                session_id="sesslint",
                run_id="runprop",
                status="ok",
                property_set_path=str(property_set_path),
                property_check_path=str(run_dir / "property" / "property_check.json"),
                property_count=1,
                syntax_passed=True,
                formal_status="passed",
                vacuous_count=0,
                failed_properties=[],
                messages=[],
                design_session_path=str(run_dir / "design_session.json"),
            )
            with patch(
                "spinalhdl_enhance.api.lint_api.CAPABILITY_WORKFLOW_COORDINATOR.analyze_lint",
                return_value=analyze_response,
            ) as analyze_mock, patch(
                "spinalhdl_enhance.api.property_api.CAPABILITY_WORKFLOW_COORDINATOR.validate_property",
                return_value=validate_response,
            ) as validate_mock:
                asyncio.run(
                    _call_app(
                        "POST",
                        "/api/lint/analyze",
                        {"output_dir": str(run_dir)},
                    )
                )
                asyncio.run(
                    _call_app(
                        "POST",
                        "/api/property/validate",
                        {"output_dir": str(run_dir)},
                    )
                )

            analyze_payload = analyze_mock.call_args.args[0]
            validate_payload = validate_mock.call_args.args[0]
            self.assertEqual(analyze_payload["output_dir"], str(run_dir))
            self.assertEqual(validate_payload["output_dir"], str(run_dir))

    def test_property_endpoints_return_service_payloads(self) -> None:
        generate_response = PropertyGenerateResponse(
            session_id="sessprop",
            run_id="runprop",
            status="ok",
            verilog_path="/tmp/final.v",
            property_set_path="/tmp/property_set.json",
            property_count=2,
            properties=[{"name": "reset_clears_outputs"}],
            design_session_path="/tmp/design_session.json",
        )
        validate_response = PropertyValidateResponse(
            session_id="sessprop",
            run_id="runprop",
            status="ok",
            property_set_path="/tmp/property_set.json",
            property_check_path="/tmp/property_check.json",
            property_count=2,
            syntax_passed=True,
            formal_status="passed",
            vacuous_count=0,
            failed_properties=[],
            messages=[],
            design_session_path="/tmp/design_session.json",
        )
        with patch(
            "spinalhdl_enhance.api.property_api.CAPABILITY_WORKFLOW_COORDINATOR.generate_property",
            return_value=generate_response,
        ), patch(
            "spinalhdl_enhance.api.property_api.CAPABILITY_WORKFLOW_COORDINATOR.validate_property",
            return_value=validate_response,
        ):
            generate_status, generate_payload = asyncio.run(
                _call_app(
                    "POST",
                    "/api/property/generate",
                    {"session_id": "sessprop"},
                )
            )
            validate_status, validate_payload = asyncio.run(
                _call_app(
                    "POST",
                    "/api/property/validate",
                    {"session_id": "sessprop"},
                )
            )

        self.assertEqual(generate_status, 200)
        self.assertEqual(generate_payload["property_count"], 2)
        self.assertEqual(validate_status, 200)
        self.assertEqual(validate_payload["formal_status"], "passed")


if __name__ == "__main__":
    unittest.main()
