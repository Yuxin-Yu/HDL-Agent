"""Lint rule grading and classification system for enterprise lint workflows."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class LintRuleGrade:
    """Enterprise-grade lint rule classification.

    Maps industry-standard severity to actionable workflow recommendations.
    """

    rule_id: str
    severity: str  # error, warning, info
    priority: str  # P0, P1, P2
    category: str  # syntax, style, semantic, synthesis, simulation, clock_reset
    auto_fixable: bool
    exemption_candidate: bool
    requires_review: bool
    description: str = ""
    fix_template: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "priority": self.priority,
            "category": self.category,
            "auto_fixable": self.auto_fixable,
            "exemption_candidate": self.exemption_candidate,
            "requires_review": self.requires_review,
            "description": self.description,
            "fix_template": self.fix_template,
        }


# Comprehensive lint rule registry covering common Verilog lint issues.
LINT_RULE_REGISTRY: dict[str, LintRuleGrade] = {
    # ---- Syntax errors (P0, auto-fixable) ----
    "trailing_comma_port_list": LintRuleGrade(
        rule_id="trailing_comma_port_list",
        severity="error",
        priority="P0",
        category="syntax",
        auto_fixable=True,
        exemption_candidate=False,
        requires_review=False,
        description="Trailing comma before closing parenthesis in port list.",
        fix_template="remove_trailing_comma",
    ),
    "duplicate_semicolon": LintRuleGrade(
        rule_id="duplicate_semicolon",
        severity="warning",
        priority="P0",
        category="syntax",
        auto_fixable=True,
        exemption_candidate=False,
        requires_review=False,
        description="Duplicate semicolons in statement.",
        fix_template="collapse_semicolons",
    ),
    "missing_endmodule": LintRuleGrade(
        rule_id="missing_endmodule",
        severity="error",
        priority="P0",
        category="syntax",
        auto_fixable=True,
        exemption_candidate=False,
        requires_review=False,
        description="Module missing endmodule keyword.",
        fix_template="append_endmodule",
    ),
    "empty_assign_rhs": LintRuleGrade(
        rule_id="empty_assign_rhs",
        severity="error",
        priority="P0",
        category="syntax",
        auto_fixable=True,
        exemption_candidate=False,
        requires_review=False,
        description="Assign statement with empty right-hand side.",
        fix_template="default_rhs_zero",
    ),
    "syntax_error": LintRuleGrade(
        rule_id="syntax_error",
        severity="error",
        priority="P0",
        category="syntax",
        auto_fixable=False,
        exemption_candidate=False,
        requires_review=True,
        description="General syntax error reported by linter.",
    ),
    # ---- Semantic / structural issues (P1) ----
    "lint_issue": LintRuleGrade(
        rule_id="lint_issue",
        severity="warning",
        priority="P1",
        category="semantic",
        auto_fixable=False,
        exemption_candidate=True,
        requires_review=True,
        description="Unclassified lint issue requiring review.",
    ),
    "unused_signal": LintRuleGrade(
        rule_id="unused_signal",
        severity="warning",
        priority="P1",
        category="semantic",
        auto_fixable=False,
        exemption_candidate=True,
        requires_review=True,
        description="Signal declared but never used.",
    ),
    "inferred_latch": LintRuleGrade(
        rule_id="inferred_latch",
        severity="warning",
        priority="P1",
        category="semantic",
        auto_fixable=False,
        exemption_candidate=False,
        requires_review=True,
        description="Combinational always block infers a latch.",
    ),
    "width_mismatch": LintRuleGrade(
        rule_id="width_mismatch",
        severity="warning",
        priority="P1",
        category="semantic",
        auto_fixable=False,
        exemption_candidate=False,
        requires_review=True,
        description="Assignment width mismatch between LHS and RHS.",
    ),
    "multiple_drivers": LintRuleGrade(
        rule_id="multiple_drivers",
        severity="error",
        priority="P1",
        category="semantic",
        auto_fixable=False,
        exemption_candidate=False,
        requires_review=True,
        description="Signal driven from multiple always/assign blocks.",
    ),
    # ---- Style issues (P2, often auto-fixable) ----
    "missing_default_case": LintRuleGrade(
        rule_id="missing_default_case",
        severity="warning",
        priority="P2",
        category="style",
        auto_fixable=False,
        exemption_candidate=True,
        requires_review=False,
        description="Case statement missing default branch.",
    ),
    "non_blocking_in_comb": LintRuleGrade(
        rule_id="non_blocking_in_comb",
        severity="warning",
        priority="P2",
        category="style",
        auto_fixable=False,
        exemption_candidate=False,
        requires_review=True,
        description="Non-blocking assignment used in combinational block.",
    ),
    "blocking_in_seq": LintRuleGrade(
        rule_id="blocking_in_seq",
        severity="warning",
        priority="P2",
        category="style",
        auto_fixable=False,
        exemption_candidate=False,
        requires_review=True,
        description="Blocking assignment used in sequential block.",
    ),
}


def classify_issue(rule_id: str, message: str) -> LintRuleGrade:
    """Classify a lint issue to its enterprise rule grade.

    Falls back to a default grade if the rule_id is unknown.
    """
    if rule_id in LINT_RULE_REGISTRY:
        return LINT_RULE_REGISTRY[rule_id]

    lowered = (rule_id + " " + message).lower()

    if any(kw in lowered for kw in ["unused", "unreferenced", "never used"]):
        return LINT_RULE_REGISTRY["unused_signal"]
    if any(kw in lowered for kw in ["latch", "inferred", "incomplete sensitivity"]):
        return LINT_RULE_REGISTRY["inferred_latch"]
    if any(kw in lowered for kw in ["width", "mismatch", "truncat"]):
        return LINT_RULE_REGISTRY["width_mismatch"]
    if any(kw in lowered for kw in ["multiple", "multi-driver", "driver conflict"]):
        return LINT_RULE_REGISTRY["multiple_drivers"]
    if any(kw in lowered for kw in ["default", "full_case", "parallel_case"]):
        return LINT_RULE_REGISTRY["missing_default_case"]

    return LINT_RULE_REGISTRY["lint_issue"]


def build_exemption_suggestion(rule_id: str, message: str, line: int | None = None) -> dict[str, Any]:
    """Generate an automated exemption suggestion for a lint issue."""
    grade = classify_issue(rule_id, message)

    if not grade.exemption_candidate:
        return {
            "suggest_exemption": False,
            "reason": f"Rule '{rule_id}' is not an exemption candidate (priority: {grade.priority}).",
        }

    return {
        "suggest_exemption": True,
        "rule_id": rule_id,
        "rule_description": grade.description,
        "risk_level": grade.priority,
        "exemption_rationale": (
            f"Rule '{rule_id}' ({grade.description}) is classified as {grade.priority} "
            f"and is eligible for exemption review. Manual sign-off required."
        ),
        "requires_approval": True,
        "suggested_reviewer": "quality_lead",
        "line": line,
        "message": message,
    }


def rule_summary_by_priority(issues: list[dict[str, Any]]) -> dict[str, int]:
    """Aggregate issue counts by priority (P0/P1/P2)."""
    summary: dict[str, int] = {"P0": 0, "P1": 0, "P2": 0}
    for issue in issues:
        grade = classify_issue(issue.get("rule_id", ""), issue.get("message", ""))
        summary[grade.priority] = summary.get(grade.priority, 0) + 1
    return summary


@dataclass
class LintFixCandidate:
    issue_id: str
    rule_id: str
    auto_fixable: bool
    priority: str
    fix_description: str
    fix_script: str  # Human-readable description of what the fix does


def build_fix_candidates(issues: list[dict[str, Any]]) -> list[LintFixCandidate]:
    """Build structured fix candidates from lint issues."""
    candidates: list[LintFixCandidate] = []
    for issue in issues:
        rule_id = issue.get("rule_id", "")
        message = issue.get("message", "")
        grade = classify_issue(rule_id, message)

        if grade.auto_fixable:
            fix_desc = {
                "trailing_comma_port_list": "Remove trailing comma before closing port list `);`",
                "duplicate_semicolon": "Collapse duplicate semicolons to single `;`",
                "missing_endmodule": "Append `endmodule` at end of file",
                "empty_assign_rhs": "Replace empty RHS with `1'b0`",
            }.get(rule_id, f"Auto-fix: {grade.description}")

            candidates.append(
                LintFixCandidate(
                    issue_id=issue.get("issue_id", ""),
                    rule_id=rule_id,
                    auto_fixable=True,
                    priority=grade.priority,
                    fix_description=fix_desc,
                    fix_script=fix_desc,
                )
            )
        else:
            candidates.append(
                LintFixCandidate(
                    issue_id=issue.get("issue_id", ""),
                    rule_id=rule_id,
                    auto_fixable=False,
                    priority=grade.priority,
                    fix_description=f"Manual review required: {grade.description}",
                    fix_script="",
                )
            )

    return candidates
