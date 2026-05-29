from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.code_assist_service import CodeAssistRequest, CodeAssistService


class CodeAssistServiceIntegrationTest(unittest.TestCase):
    def test_generate_creates_design_session_with_skip_llm(self) -> None:
        old_skip_llm = os.environ.get("SPINALHDL_ENHANCE_SKIP_LLM")
        os.environ["SPINALHDL_ENHANCE_SKIP_LLM"] = "1"
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                run_dir = Path(tmpdir) / "code_run"
                response = CodeAssistService().generate(
                    CodeAssistRequest(
                        prompt="Implement an 8-bit counter with asynchronous reset in Verilog",
                        output_dir=run_dir,
                        execution_config=ExecutionConfig(
                            hdl_target="verilog",
                            max_iterations=1,
                            syntax_check=False,
                            simulation=False,
                            agent_name="HDLAgentTest",
                        ),
                    )
                )

                payload = json.loads((run_dir / "design_session.json").read_text(encoding="utf-8"))

                self.assertEqual(response.status, "ok")
                self.assertEqual(payload["status"], "success")
                self.assertEqual(payload["hdl_target"], "verilog")
                self.assertTrue(Path(response.rtl_path).exists())
                self.assertTrue(Path(response.verilog_path).exists())
                self.assertTrue(Path(response.testbench_path).exists())
                self.assertTrue(response.quick_lint.passed)
        finally:
            if old_skip_llm is None:
                os.environ.pop("SPINALHDL_ENHANCE_SKIP_LLM", None)
            else:
                os.environ["SPINALHDL_ENHANCE_SKIP_LLM"] = old_skip_llm

    def test_multitask_validation_rejects_generatedtop_for_required_module(self) -> None:
        cfg = ExecutionConfig(
            hdl_target="verilog",
            max_iterations=1,
            syntax_check=False,
            simulation=False,
            agent_name="HDLAgentTest",
        )
        result = {
            "success": True,
            "module_name": "GeneratedTop",
            "verilog_code": (
                "module GeneratedTop (\n"
                "  input wire [7:0] din,\n"
                "  output wire [7:0] dout\n"
                ");\n"
                "  assign dout = din;\n"
                "endmodule\n"
            ),
        }

        error = CodeAssistService._validate_multi_task_subtask_result(
            cfg=cfg,
            task_prompt="Required top module name: instr_mem",
            result=result,
            expected_module="instr_mem",
            is_explicit_passthrough=False,
            is_trivial_passthrough=lambda code: "assign dout = din" in code,
        )

        self.assertIn("Rejected placeholder Verilog", error)


if __name__ == "__main__":
    unittest.main()
