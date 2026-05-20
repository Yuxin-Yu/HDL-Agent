from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.api.request_builders import (
    build_lint_analyze_request,
    build_property_validate_request,
)
from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.workflow_context import WorkflowContext


class RequestBuildersTest(unittest.TestCase):
    def test_lint_request_inherits_shared_workflow_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "code_run_demo"
            verilog_path = output_dir / "lint" / "fixed.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text("module Demo; endmodule\n", encoding="utf-8")

            service = DesignSessionService(output_dir)
            service.create(
                prompt="",
                run_id="run123",
                session_id="sess123",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )
            service.set_workflow_context(
                WorkflowContext(
                    session_id="sess123",
                    output_dir=str(output_dir.resolve()),
                    current_mode="lint",
                    selected_verilog_path=str(verilog_path.resolve()),
                    top_module="Demo",
                )
            )

            request = build_lint_analyze_request({"output_dir": str(output_dir)})

            self.assertEqual(request.session_id, "sess123")
            self.assertEqual(request.output_dir.resolve(), output_dir.resolve())
            self.assertIsNotNone(request.verilog_path)
            self.assertEqual(request.verilog_path.resolve(), verilog_path.resolve())
            self.assertEqual(request.top_module, "Demo")

    def test_property_validate_request_drops_stale_inherited_property_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "code_run_demo"
            property_set = output_dir / "property" / "property_set.json"
            property_set.parent.mkdir(parents=True, exist_ok=True)
            property_set.write_text("{}", encoding="utf-8")

            service = DesignSessionService(output_dir)
            service.create(
                prompt="",
                run_id="run123",
                session_id="sess123",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )
            service.set_workflow_context(
                WorkflowContext(
                    session_id="sess123",
                    output_dir=str(output_dir.resolve()),
                    current_mode="code",
                    selected_property_set_path=str(property_set.resolve()),
                    property_set_path_stale=True,
                )
            )

            request = build_property_validate_request({"output_dir": str(output_dir)})

            self.assertEqual(request.session_id, "sess123")
            self.assertIsNone(request.property_set_path)


if __name__ == "__main__":
    unittest.main()
