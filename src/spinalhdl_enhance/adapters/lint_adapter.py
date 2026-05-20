from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import uuid
from typing import Any

from spinalhdl_enhance.domain.models import LintIssue, LintRun


@dataclass(frozen=True)
class LintRequest:
    verilog_path: Path
    top_module: str = ""
    tool: str = "verilator"
    timeout_sec: int = 30


class VerilatorLintAdapter:
    """Run quick Verilog lint with tool fallback and heuristic parsing."""

    def analyze(self, request: LintRequest) -> LintRun:
        verilog_path = request.verilog_path
        content = verilog_path.read_text(encoding="utf-8")
        if shutil.which("verilator"):
            return self._run_verilator(request, content)
        if shutil.which("iverilog"):
            return self._run_iverilog(request, content)
        return self._run_heuristics(request, content, raw_output="No external lint tool available.")

    def _run_verilator(self, request: LintRequest, content: str) -> LintRun:
        result = subprocess.run(
            [
                "verilator",
                "--lint-only",
                "-Wall",
                "-Wno-fatal",
                str(request.verilog_path),
            ],
            capture_output=True,
            text=True,
            timeout=max(5, request.timeout_sec),
        )
        raw_output = f"{result.stdout}\n{result.stderr}".strip()
        issues = self._parse_tool_output(raw_output, request.verilog_path)
        heuristic_issues = self._heuristic_issues(content, request.verilog_path)
        issues = self._merge_issues(issues, heuristic_issues)
        return self._build_run(
            tool="verilator",
            issues=issues,
            raw_output=raw_output,
        )

    def _run_iverilog(self, request: LintRequest, content: str) -> LintRun:
        result = subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-t",
                "null",
                str(request.verilog_path),
            ],
            capture_output=True,
            text=True,
            timeout=max(5, request.timeout_sec),
        )
        raw_output = f"{result.stdout}\n{result.stderr}".strip()
        issues = self._parse_tool_output(raw_output, request.verilog_path)
        heuristic_issues = self._heuristic_issues(content, request.verilog_path)
        issues = self._merge_issues(issues, heuristic_issues)
        return self._build_run(
            tool="iverilog",
            issues=issues,
            raw_output=raw_output,
        )

    def _run_heuristics(self, request: LintRequest, content: str, raw_output: str) -> LintRun:
        issues = self._heuristic_issues(content, request.verilog_path)
        return self._build_run(
            tool="heuristic",
            issues=issues,
            raw_output=raw_output,
        )

    def _build_run(self, *, tool: str, issues: list[LintIssue], raw_output: str) -> LintRun:
        summary = {
            "error": sum(1 for issue in issues if issue.severity == "error"),
            "warning": sum(1 for issue in issues if issue.severity == "warning"),
            "info": sum(1 for issue in issues if issue.severity == "info"),
            "total": len(issues),
        }
        status = "passed" if summary["error"] == 0 else "failed"
        run = LintRun(
            run_id=uuid.uuid4().hex[:12],
            tool=tool,
            status=status,
            issues=issues,
            summary=summary,
        )
        run.summary["raw_output_present"] = 1 if raw_output else 0
        return run

    def _parse_tool_output(self, raw_output: str, verilog_path: Path) -> list[LintIssue]:
        issues: list[LintIssue] = []
        if not raw_output.strip():
            return issues
        patterns = [
            re.compile(r"%(?P<severity>Error|Warning)(?:-[A-Z0-9_]+)?:\s*(?P<file>[^:\n]+):(?P<line>\d+)(?::(?P<column>\d+))?:\s*(?P<message>.+)"),
            re.compile(r"(?P<file>[^:\n]+):(?P<line>\d+):\s*(?P<message>.+)"),
        ]
        for index, line in enumerate(raw_output.splitlines(), start=1):
            cleaned = line.strip()
            if not cleaned:
                continue
            match = None
            for pattern in patterns:
                match = pattern.search(cleaned)
                if match:
                    break
            if match is None:
                continue
            severity = str(match.groupdict().get("severity") or "Error").lower()
            message = str(match.groupdict().get("message") or cleaned).strip()
            if "does not match MODULE name" in message:
                continue
            issues.append(
                LintIssue(
                    issue_id=f"tool-{index:03d}",
                    rule_id=self._rule_from_message(message),
                    severity="warning" if severity.startswith("warn") else "error",
                    category="syntax",
                    file_path=str(verilog_path),
                    line=self._int_or_none(match.groupdict().get("line")),
                    column=self._int_or_none(match.groupdict().get("column")),
                    message=message,
                    suggestion=self._suggestion_from_rule(self._rule_from_message(message)),
                    can_auto_fix=self._rule_from_message(message) in {
                        "trailing_comma_port_list",
                        "duplicate_semicolon",
                        "missing_endmodule",
                        "empty_assign_rhs",
                    },
                    can_exempt=False,
                )
            )
        return issues

    def _heuristic_issues(self, content: str, verilog_path: Path) -> list[LintIssue]:
        issues: list[LintIssue] = []
        lines = content.splitlines()
        for line_no, line in enumerate(lines, start=1):
            next_line = lines[line_no] if line_no < len(lines) else ""
            if re.search(r",\s*\)\s*;", line) or (
                line.rstrip().endswith(",") and next_line.lstrip().startswith(");")
            ):
                issues.append(
                    self._make_issue(
                        issue_id=f"heuristic-{line_no:03d}-trailing-comma",
                        rule_id="trailing_comma_port_list",
                        severity="error",
                        category="syntax",
                        file_path=str(verilog_path),
                        line=line_no,
                        column=max(1, line.find(",") + 1),
                        message="Trailing comma before closing port list.",
                        suggestion="Remove the trailing comma before `);`.",
                    )
                )
            if ";;" in line:
                issues.append(
                    self._make_issue(
                        issue_id=f"heuristic-{line_no:03d}-double-semicolon",
                        rule_id="duplicate_semicolon",
                        severity="warning",
                        category="style",
                        file_path=str(verilog_path),
                        line=line_no,
                        column=max(1, line.find(";;") + 1),
                        message="Duplicate semicolon detected.",
                        suggestion="Collapse duplicate semicolons to one `;`.",
                    )
                )
            if re.search(r"\bassign\b.+?=\s*;", line):
                issues.append(
                    self._make_issue(
                        issue_id=f"heuristic-{line_no:03d}-empty-assign",
                        rule_id="empty_assign_rhs",
                        severity="error",
                        category="syntax",
                        file_path=str(verilog_path),
                        line=line_no,
                        column=max(1, line.find("=") + 1),
                        message="Assign statement has an empty right-hand side.",
                        suggestion="Provide a constant or signal on the assign RHS.",
                    )
                )

        if re.search(r"\bmodule\b", content) and not re.search(r"\bendmodule\b", content):
            issues.append(
                self._make_issue(
                    issue_id="heuristic-missing-endmodule",
                    rule_id="missing_endmodule",
                    severity="error",
                    category="syntax",
                    file_path=str(verilog_path),
                    line=len(lines) or 1,
                    column=1,
                    message="Missing `endmodule` terminator.",
                    suggestion="Append `endmodule` at the end of the file.",
                )
            )
        return issues

    @staticmethod
    def _make_issue(
        *,
        issue_id: str,
        rule_id: str,
        severity: str,
        category: str,
        file_path: str,
        line: int | None,
        column: int | None,
        message: str,
        suggestion: str,
    ) -> LintIssue:
        return LintIssue(
            issue_id=issue_id,
            rule_id=rule_id,
            severity=severity,
            category=category,
            file_path=file_path,
            line=line,
            column=column,
            message=message,
            suggestion=suggestion,
            can_auto_fix=rule_id in {
                "trailing_comma_port_list",
                "duplicate_semicolon",
                "missing_endmodule",
                "empty_assign_rhs",
            },
            can_exempt=False,
        )

    @staticmethod
    def _merge_issues(primary: list[LintIssue], fallback: list[LintIssue]) -> list[LintIssue]:
        seen: set[tuple[str, int | None, str]] = set()
        merged: list[LintIssue] = []
        for issue in [*primary, *fallback]:
            key = (issue.rule_id, issue.line, issue.message)
            if key in seen:
                continue
            seen.add(key)
            merged.append(issue)
        return merged

    @staticmethod
    def _int_or_none(value: str | None) -> int | None:
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _rule_from_message(message: str) -> str:
        lowered = message.lower()
        if "trailing comma" in lowered:
            return "trailing_comma_port_list"
        if "endmodule" in lowered:
            return "missing_endmodule"
        if "empty right-hand side" in lowered:
            return "empty_assign_rhs"
        if "syntax error" in lowered:
            return "syntax_error"
        if "semicolon" in lowered:
            return "duplicate_semicolon"
        return "lint_issue"

    @staticmethod
    def _suggestion_from_rule(rule_id: str) -> str:
        return {
            "trailing_comma_port_list": "Remove the trailing comma before closing `);`.",
            "duplicate_semicolon": "Collapse duplicate semicolons to one `;`.",
            "missing_endmodule": "Append `endmodule` at file end.",
            "empty_assign_rhs": "Provide a legal RHS expression.",
            "syntax_error": "Fix the syntax error reported by the lint tool.",
        }.get(rule_id, "Review the lint message and adjust the RTL accordingly.")


class NoopLintAdapter:
    def analyze(self, request: LintRequest) -> LintRun:
        return LintRun(
            run_id=uuid.uuid4().hex[:12],
            tool="noop",
            status="passed",
            issues=[],
            summary={"error": 0, "warning": 0, "info": 0, "total": 0},
        )
