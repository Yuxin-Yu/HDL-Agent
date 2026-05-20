from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.services.property_assist_service import (
    PropertyAssistService,
    PropertyGenerateRequest,
    PropertyValidateRequest,
)


class PropertyAssistServiceIntegrationTest(unittest.TestCase):
    def test_generate_and_validate_property_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_prop"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text(
                "module Counter(\n"
                "  input wire clk,\n"
                "  input wire reset,\n"
                "  input wire enable,\n"
                "  output reg [7:0] value\n"
                ");\n"
                "endmodule\n",
                encoding="utf-8",
            )
            DesignSessionService(run_dir).create(
                prompt="Implement an 8-bit counter with asynchronous reset in Verilog",
                run_id="propcase",
                session_id="propcase",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )

            service = PropertyAssistService()
            generate_response = service.generate(
                PropertyGenerateRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="propcase",
                    prompt="Implement an 8-bit counter with asynchronous reset in Verilog",
                )
            )
            validate_response = service.validate(
                PropertyValidateRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="propcase",
                )
            )

            design_session = json.loads((run_dir / "design_session.json").read_text(encoding="utf-8"))

            self.assertGreaterEqual(generate_response.property_count, 2)
            self.assertTrue((run_dir / "property" / "property_set.json").exists())
            self.assertTrue((run_dir / "property" / "property_check.json").exists())
            self.assertEqual(validate_response.status, "ok")
            self.assertEqual(validate_response.formal_status, "passed")
            self.assertEqual(design_session["property_runs"][-1]["formal_status"], "passed")
            shared_context = design_session["workflow"]["shared_context"]
            self.assertEqual(shared_context["current_mode"], "property")
            self.assertTrue(shared_context["selected_property_set_path"].endswith("property/property_set.json"))
            self.assertFalse(shared_context["property_set_path_stale"])

    def test_validate_reports_failed_property_when_scope_signal_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_prop_fail"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text(
                "module Demo(input wire clk, output wire done); assign done = clk; endmodule\n",
                encoding="utf-8",
            )
            DesignSessionService(run_dir).create(
                prompt="",
                run_id="propfail",
                session_id="propfail",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )
            bad_property_set = run_dir / "property" / "property_set.json"
            bad_property_set.parent.mkdir(parents=True, exist_ok=True)
            bad_property_set.write_text(
                json.dumps(
                    {
                        "property_run": {
                            "run_id": "propbad",
                            "properties": [
                                {
                                    "property_id": "p1",
                                    "name": "bad_scope",
                                    "kind": "assert",
                                    "source": "manual_refine",
                                    "intent": "references missing signal",
                                    "sva_code": "always @* assert (missing_sig == 1'b0);",
                                    "scope_signals": ["missing_sig"],
                                    "preconditions": [],
                                }
                            ],
                            "syntax_passed": False,
                            "formal_status": "not_run",
                            "vacuous_count": 0,
                            "failed_properties": [],
                        }
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            response = PropertyAssistService().validate(
                PropertyValidateRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="propfail",
                    property_set_path=bad_property_set,
                )
            )

            self.assertEqual(response.status, "failed")
            self.assertIn("bad_scope", response.failed_properties)
            self.assertGreater(len(response.debugs), 0)
            debug = response.debugs[0]
            self.assertEqual(debug["failure_type"], "scope_error")

    def test_generate_includes_classification_and_grouping(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_classify"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text(
                "module Counter(input wire clk, input wire reset, input wire enable, output reg [7:0] value); endmodule\n",
                encoding="utf-8",
            )
            DesignSessionService(run_dir).create(
                prompt="counter with reset",
                run_id="classify",
                session_id="classify",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )

            response = PropertyAssistService().generate(
                PropertyGenerateRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="classify",
                    prompt="counter with reset",
                )
            )

            self.assertIn("assert_rtl", response.classification)
            self.assertGreater(response.classification.get("assert_rtl", 0), 0)
            self.assertIn("assert", response.properties_by_kind)
            self.assertIn("cover", response.properties_by_kind)
            self.assertGreater(len(response.properties_by_kind["assert"]), 0)
            self.assertGreater(len(response.properties_by_kind["cover"]), 0)

    def test_fifo_prompt_generates_fifo_property(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_fifo"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text(
                "module Fifo(input wire clk, input wire reset, input wire wr_en, input wire rd_en, "
                "input wire [7:0] din, output wire [7:0] dout, output wire empty, output wire full); endmodule\n",
                encoding="utf-8",
            )
            DesignSessionService(run_dir).create(
                prompt="a fifo buffer",
                run_id="fifo",
                session_id="fifo",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )

            response = PropertyAssistService().generate(
                PropertyGenerateRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="fifo",
                    prompt="a fifo buffer",
                )
            )

            prop_names = [p["name"] for p in response.properties]
            self.assertIn("fifo_not_both_empty_full", prop_names)


if __name__ == "__main__":
    unittest.main()
