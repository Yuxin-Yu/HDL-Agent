from __future__ import annotations

import unittest

from spinalhdl_enhance.utils.lint_rules import (
    LINT_RULE_REGISTRY,
    build_exemption_suggestion,
    build_fix_candidates,
    classify_issue,
    rule_summary_by_priority,
)


class LintRulesTest(unittest.TestCase):
    def test_classify_known_rule(self) -> None:
        grade = classify_issue("trailing_comma_port_list", "")
        self.assertEqual(grade.rule_id, "trailing_comma_port_list")
        self.assertEqual(grade.priority, "P0")
        self.assertTrue(grade.auto_fixable)
        self.assertFalse(grade.exemption_candidate)

    def test_classify_unknown_rule_falls_back(self) -> None:
        grade = classify_issue("unknown_rule_xyz", "")
        self.assertEqual(grade.rule_id, "lint_issue")
        self.assertEqual(grade.priority, "P1")
        self.assertTrue(grade.exemption_candidate)

    def test_classify_by_message_keywords(self) -> None:
        self.assertEqual(
            classify_issue("blah", "signal X is unused").rule_id,
            "unused_signal",
        )
        self.assertEqual(
            classify_issue("blah", "inferred latch detected").rule_id,
            "inferred_latch",
        )
        self.assertEqual(
            classify_issue("blah", "width mismatch 8 vs 16").rule_id,
            "width_mismatch",
        )

    def test_rule_summary_by_priority(self) -> None:
        issues = [
            {"rule_id": "trailing_comma_port_list", "message": "trailing"},
            {"rule_id": "syntax_error", "message": "syntax error"},
            {"rule_id": "unused_signal", "message": "unused"},
            {"rule_id": "missing_default_case", "message": "missing default"},
        ]
        summary = rule_summary_by_priority(issues)
        self.assertEqual(summary["P0"], 2)
        self.assertEqual(summary["P1"], 1)
        self.assertEqual(summary["P2"], 1)

    def test_build_fix_candidates_auto_fixable(self) -> None:
        issues = [
            {"issue_id": "1", "rule_id": "trailing_comma_port_list", "message": ""},
            {"issue_id": "2", "rule_id": "syntax_error", "message": ""},
        ]
        candidates = build_fix_candidates(issues)
        self.assertEqual(len(candidates), 2)
        self.assertTrue(candidates[0].auto_fixable)
        self.assertFalse(candidates[1].auto_fixable)

    def test_exemption_for_eligible_rule(self) -> None:
        suggestion = build_exemption_suggestion("lint_issue", "some warning", line=42)
        self.assertTrue(suggestion["suggest_exemption"])
        self.assertTrue(suggestion["requires_approval"])
        self.assertEqual(suggestion["line"], 42)

    def test_exemption_for_ineligible_rule(self) -> None:
        suggestion = build_exemption_suggestion("syntax_error", "syntax error")
        self.assertFalse(suggestion["suggest_exemption"])

    def test_all_registry_rules_have_required_fields(self) -> None:
        for rule_id, grade in LINT_RULE_REGISTRY.items():
            with self.subTest(rule_id=rule_id):
                self.assertIn(grade.severity, {"error", "warning", "info"})
                self.assertIn(grade.priority, {"P0", "P1", "P2"})
                self.assertIn(grade.category, {"syntax", "style", "semantic", "synthesis", "simulation", "clock_reset"})


if __name__ == "__main__":
    unittest.main()
