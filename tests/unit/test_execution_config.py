from __future__ import annotations

import unittest

from spinalhdl_enhance.domain.models import ExecutionConfig


class ExecutionConfigTest(unittest.TestCase):
    def test_from_env_normalizes_values(self) -> None:
        cfg = ExecutionConfig.from_env(
            {
                "HDL_TARGET": "sv",
                "MAX_ITERATIONS": "99",
                "ENABLE_VERILATOR_SYNTAX_CHECK": "0",
                "ENABLE_VERILATOR_SIMULATION": "yes",
                "SPINALHDL_WORKFLOW_FILE": " WORKFLOW.md ",
                "HDL_AGENT_NAME": " HDLAgent Pro ",
                "HDL_AGENT_STATUS_UI": "1",
            }
        )

        self.assertEqual(cfg.hdl_target, "verilog")
        self.assertEqual(cfg.max_iterations, 20)
        self.assertFalse(cfg.syntax_check)
        self.assertTrue(cfg.simulation)
        self.assertEqual(cfg.workflow_file, "WORKFLOW.md")
        self.assertEqual(cfg.agent_name, "HDLAgent Pro")
        self.assertTrue(cfg.enable_status_ui)

    def test_to_env_patch_emits_expected_values(self) -> None:
        cfg = ExecutionConfig(
            hdl_target="SpinalHDL",
            max_iterations=2,
            syntax_check=True,
            simulation=False,
            workflow_file="TRD.md",
            agent_name="Code Assist",
            enable_status_ui=False,
        )

        patch = cfg.to_env_patch()

        self.assertEqual(patch["HDL_TARGET"], "spinalhdl")
        self.assertEqual(patch["MAX_ITERATIONS"], "2")
        self.assertEqual(patch["ENABLE_VERILATOR_SYNTAX_CHECK"], "1")
        self.assertEqual(patch["ENABLE_VERILATOR_SIMULATION"], "0")
        self.assertEqual(patch["SPINALHDL_WORKFLOW_FILE"], "TRD.md")
        self.assertEqual(patch["HDL_AGENT_NAME"], "Code Assist")


if __name__ == "__main__":
    unittest.main()
