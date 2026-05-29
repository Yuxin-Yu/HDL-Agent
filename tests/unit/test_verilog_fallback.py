from __future__ import annotations

import unittest

from spinalhdl_enhance.crew import SpinalHDLCodeGeneratorOrchestrator


class VerilogFallbackTest(unittest.TestCase):
    def test_non_counter_verilog_fallback_is_not_passthrough_module(self) -> None:
        raw = SpinalHDLCodeGeneratorOrchestrator._fallback_verilog_from_prompt(
            "Design an instruction memory module named instr_mem",
            "",
        )

        self.assertIn("FALLBACK_VERILOG_PLACEHOLDER", raw)
        self.assertNotIn("assign dout = din", raw)
        self.assertNotIn("module GeneratedTop", raw)


if __name__ == "__main__":
    unittest.main()
