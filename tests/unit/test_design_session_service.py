from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService


class DesignSessionServiceTest(unittest.TestCase):
    def test_finalize_writes_design_session_and_standard_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir)
            (run_dir / "final_src.v").write_text(
                "module GeneratedTop(input wire clk, output wire done); assign done = clk; endmodule\n",
                encoding="utf-8",
            )
            (run_dir / "final.v").write_text(
                "module GeneratedTop(input wire clk, output wire done); assign done = clk; endmodule\n",
                encoding="utf-8",
            )
            (run_dir / "final_tb.v").write_text(
                "module GeneratedTop_tb; reg clk; wire done; GeneratedTop dut(.clk(clk), .done(done)); endmodule\n",
                encoding="utf-8",
            )
            (run_dir / "pipeline_result.json").write_text("{}", encoding="utf-8")
            (run_dir / "run_manifest.json").write_text("{}", encoding="utf-8")
            (run_dir / "run_session.json").write_text("{}", encoding="utf-8")
            (run_dir / "handoff_summary.json").write_text("{}", encoding="utf-8")

            service = DesignSessionService(run_dir)
            cfg = ExecutionConfig(
                hdl_target="verilog",
                max_iterations=2,
                syntax_check=True,
                simulation=False,
            ).normalized()
            service.create(
                prompt="Implement a simple passthrough",
                run_id="run123",
                session_id="session123",
                execution_config=cfg,
                workflow={"path": "WORKFLOW.md"},
            )
            service.apply_event("iteration_start", {"iteration": 1})
            service.apply_event("step", {"step": "Generating Verilog testbench"})
            service.finalize_from_pipeline_result(
                {
                    "success": True,
                    "stopped": False,
                    "iterations": 1,
                    "records": [
                        {
                            "iteration": 1,
                            "conversion_success": True,
                            "verification_success": True,
                            "module_name": "GeneratedTop",
                            "source_path": str(run_dir / "final_src.v"),
                            "verilog_path": str(run_dir / "final.v"),
                            "testbench_path": str(run_dir / "final_tb.v"),
                            "error": "",
                            "simulation_output": "Verification skipped",
                        }
                    ],
                },
                execution_config=cfg,
            )

            payload = json.loads((run_dir / "design_session.json").read_text(encoding="utf-8"))
            artifact_paths = {item["path"] for item in payload["artifacts"]}

            self.assertEqual(payload["status"], "success")
            self.assertEqual(payload["current_iteration"], 1)
            self.assertTrue((run_dir / "artifacts" / "rtl" / "final_src.v").exists())
            self.assertTrue((run_dir / "artifacts" / "verilog" / "final.v").exists())
            self.assertTrue((run_dir / "artifacts" / "testbench" / "final_tb.v").exists())
            self.assertIn(str(run_dir / "artifacts" / "verilog" / "final.v"), artifact_paths)
            self.assertEqual(payload["verification_runs"][0]["status"], "passed")
            self.assertEqual(payload["workflow"]["shared_context"]["session_id"], "session123")
            self.assertEqual(payload["workflow"]["shared_context"]["output_dir"], str(run_dir.resolve()))


if __name__ == "__main__":
    unittest.main()
