from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from spinalhdl_enhance.api import request_builders
from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.services.workflow_coordinator import WORKFLOW_COORDINATOR
from spinalhdl_enhance.web import sessions as web_sessions


class WorkflowCoordinatorTest(unittest.TestCase):
    def test_request_builders_and_web_sessions_share_same_coordinator_singleton(self) -> None:
        self.assertIs(request_builders.WORKFLOW_COORDINATOR, WORKFLOW_COORDINATOR)
        self.assertIs(web_sessions.WORKFLOW_COORDINATOR, WORKFLOW_COORDINATOR)

    def test_detail_snapshot_reads_workflow_context_via_shared_coordinator(self) -> None:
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
            (run_dir / "run_session.json").write_text("{}", encoding="utf-8")

            session = web_sessions.RunSession(session_id="sess123")
            session.status = {"output_dir": str(run_dir)}

            with patch.object(
                web_sessions.WORKFLOW_COORDINATOR,
                "workflow_context_for_output_dir",
                wraps=web_sessions.WORKFLOW_COORDINATOR.workflow_context_for_output_dir,
            ) as workflow_context_mock:
                details = session.detail_snapshot()

            workflow_context_mock.assert_called_once_with(run_dir.resolve())
            self.assertEqual(details["workflow_context"]["session_id"], "sess123")


if __name__ == "__main__":
    unittest.main()
