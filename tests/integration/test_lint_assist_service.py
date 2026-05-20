from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.services.lint_assist_service import (
    LintAnalyzeRequest,
    LintAssistService,
    LintFixRequest,
)


class LintAssistServiceIntegrationTest(unittest.TestCase):
    def test_analyze_and_fix_persist_lint_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_lintcase"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text(
                "module Broken(\n"
                "  input wire a,\n"
                "  output wire y,\n"
                ");\n"
                "assign y = a;;\n",
                encoding="utf-8",
            )
            DesignSessionService(run_dir).create(
                prompt="",
                run_id="lintcase",
                session_id="lintcase",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )

            service = LintAssistService()
            analyze_response = service.analyze(
                LintAnalyzeRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="lintcase",
                )
            )
            fix_response = service.fix(
                LintFixRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="lintcase",
                )
            )

            design_session = json.loads((run_dir / "design_session.json").read_text(encoding="utf-8"))

            self.assertEqual(analyze_response.status, "issues_found")
            self.assertTrue((run_dir / "lint" / "lint_report.json").exists())
            self.assertTrue((run_dir / "lint" / "fix_plan.json").exists())
            self.assertTrue((run_dir / "lint" / "validate_report.json").exists())
            self.assertTrue((run_dir / "lint" / "equivalence.json").exists())
            self.assertTrue((run_dir / "lint" / "fixed.v").exists())
            self.assertTrue(fix_response.compile_passed)
            self.assertGreaterEqual(fix_response.issue_count_before, 1)
            self.assertEqual(fix_response.issue_count_after, 0)
            self.assertGreaterEqual(len(design_session["lint_runs"]), 2)
            self.assertEqual(design_session["fix_runs"][0]["compile_passed"], True)
            shared_context = design_session["workflow"]["shared_context"]
            self.assertEqual(shared_context["current_mode"], "lint")
            self.assertTrue(shared_context["selected_verilog_path"].endswith("lint/fixed.v"))
            self.assertTrue(shared_context["property_set_path_stale"])

    def test_analyze_response_includes_grading_and_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_grading"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            verilog_path.write_text(
                "module Demo(\n  input wire a,\n  output wire y,\n);\nassign y = ;;\n",
                encoding="utf-8",
            )
            DesignSessionService(run_dir).create(
                prompt="",
                run_id="grading",
                session_id="grading",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )

            response = LintAssistService().analyze(
                LintAnalyzeRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="grading",
                )
            )

            self.assertIn("priority_summary", response.to_dict())
            self.assertIn("fix_candidates", response.to_dict())
            self.assertIn("exemption_suggestions", response.to_dict())

            for issue in response.issues:
                self.assertIn("priority", issue)
                self.assertIn("auto_fixable", issue)
                self.assertIn("exemption_candidate", issue)
                self.assertIn("requires_review", issue)

            auto_fixable = [c for c in response.fix_candidates if c["auto_fixable"]]
            self.assertGreater(len(auto_fixable), 0, "Should have at least one auto-fixable candidate")

    def test_dry_run_returns_diff_preview_without_modifying(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            run_dir = Path(tmpdir) / "code_run_dryrun"
            verilog_path = run_dir / "artifacts" / "verilog" / "final.v"
            verilog_path.parent.mkdir(parents=True, exist_ok=True)
            original = "module Demo(input wire a, output wire y,);\nassign y = a;;\n"
            verilog_path.write_text(original, encoding="utf-8")
            DesignSessionService(run_dir).create(
                prompt="",
                run_id="dryrun",
                session_id="dryrun",
                execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                workflow={},
            )

            response = LintAssistService().fix(
                LintFixRequest(
                    output_dir=run_dir,
                    execution_config=ExecutionConfig(hdl_target="verilog", max_iterations=1),
                    session_id="dryrun",
                    dry_run=True,
                )
            )

            self.assertEqual(response.status, "dry_run")
            self.assertGreater(len(response.diff_preview), 0)
            self.assertIn("trailing", response.diff_preview.lower() + " " + response.diff_preview)
            self.assertFalse((run_dir / "lint" / "fixed.v").exists())


if __name__ == "__main__":
    unittest.main()
