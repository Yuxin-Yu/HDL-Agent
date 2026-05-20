from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.web.sessions import RunSession
from spinalhdl_enhance.workflow_context import WorkflowContext


class WebWorkflowContextTest(unittest.TestCase):
    def test_detail_snapshot_exposes_persisted_workflow_context(self) -> None:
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
                    current_mode="property",
                    selected_verilog_path=str((run_dir / "lint" / "fixed.v").resolve()),
                    selected_property_set_path=str((run_dir / "property" / "property_set.json").resolve()),
                    top_module="Demo",
                    property_set_path_stale=False,
                )
            )

            session = RunSession(session_id="sess123")
            session.status = {"output_dir": str(run_dir)}

            details = session.detail_snapshot()

            self.assertEqual(details["workflow_context"]["current_mode"], "property")
            self.assertEqual(details["workflow_context"]["top_module"], "Demo")
            self.assertEqual(details["workflow_context"]["session_id"], "sess123")


if __name__ == "__main__":
    unittest.main()
