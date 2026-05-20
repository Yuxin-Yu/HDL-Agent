from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.adapters.equivalence_adapter import WeakEquivalenceAdapter
from spinalhdl_enhance.adapters.lint_adapter import LintRequest, VerilatorLintAdapter


class LintAdapterTest(unittest.TestCase):
    def test_heuristics_detect_fixable_syntax_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            verilog_path = Path(tmpdir) / "broken.v"
            verilog_path.write_text(
                "module Broken(\n  input wire a,\n  output wire y,\n);\nassign y = ;;\n",
                encoding="utf-8",
            )

            run = VerilatorLintAdapter().analyze(LintRequest(verilog_path=verilog_path))
            rules = {issue.rule_id for issue in run.issues}

            self.assertIn("trailing_comma_port_list", rules)
            self.assertIn("empty_assign_rhs", rules)
            self.assertIn("missing_endmodule", rules)
            self.assertEqual(run.status, "failed")

    def test_weak_equivalence_checks_signature(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            before = Path(tmpdir) / "before.v"
            after = Path(tmpdir) / "after.v"
            before.write_text(
                "module Demo(input wire a, output wire y); assign y = a; endmodule\n",
                encoding="utf-8",
            )
            after.write_text(
                "module Demo(input wire a, output wire y); assign y = 1'b0; endmodule\n",
                encoding="utf-8",
            )

            result = WeakEquivalenceAdapter().check(before=before, after=after, top="Demo")

            self.assertTrue(result.passed)
            self.assertEqual(result.method, "weak_signature")


if __name__ == "__main__":
    unittest.main()
