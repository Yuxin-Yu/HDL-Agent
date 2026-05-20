from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.services.workflow_context_service import WorkflowContextService
from spinalhdl_enhance.workflow_context import WorkflowContext


class WorkflowContextServiceTest(unittest.TestCase):
    def test_resolve_request_context_prefers_persisted_session_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_demo"
            service = DesignSessionService(run_dir)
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
                    output_dir=str(run_dir.resolve()),
                    current_mode="lint",
                    top_module="Demo",
                )
            )

            resolved = WorkflowContextService().resolve_request_context(
                {"output_dir": str(run_dir)},
                prefix="code_run",
            )

            self.assertEqual(resolved.session_id, "sess123")
            self.assertEqual(resolved.output_dir.resolve(), run_dir.resolve())
            self.assertEqual(resolved.workflow_context.current_mode, "lint")
            self.assertEqual(resolved.workflow_context.top_module, "Demo")


if __name__ == "__main__":
    unittest.main()
