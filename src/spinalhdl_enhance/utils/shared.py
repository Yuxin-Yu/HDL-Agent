"""Shared utilities extracted from duplicate code across services."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from spinalhdl_enhance.workflow_context import WorkflowContext


def resolve_verilog_path(
    output_dir: Path,
    requested_path: Path | None,
    *,
    workflow_context: WorkflowContext | None = None,
) -> Path:
    """Resolve Verilog file path from request, workflow context, or output directory.

    Priority: explicit request > workflow context (if not stale) > standard candidates.
    """
    if requested_path is not None:
        path = requested_path.expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"Verilog path does not exist: {path}")
        return path

    if workflow_context and workflow_context.selected_verilog_path and not workflow_context.verilog_path_stale:
        inherited = Path(workflow_context.selected_verilog_path).expanduser().resolve()
        if inherited.exists():
            return inherited

    candidates = [
        output_dir / "artifacts" / "verilog" / "final_fixed.v",
        output_dir / "artifacts" / "verilog" / "final.v",
        output_dir / "final.v",
        output_dir / "artifacts" / "rtl" / "final_src.v",
        output_dir / "final_src.v",
        output_dir / "lint" / "fixed.v",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()
    raise FileNotFoundError(f"Cannot resolve Verilog artifact under: {output_dir}")


def extract_module_name(verilog_code: str) -> str:
    """Extract top module name from Verilog source."""
    match = re.search(r"\bmodule\s+([A-Za-z_]\w*)\b", verilog_code)
    return match.group(1) if match else ""


def extract_ports(verilog_code: str) -> list[dict[str, str]]:
    """Extract port declarations from Verilog source.

    Returns list of dicts with keys: dir, width, name.
    """
    ports: list[dict[str, str]] = []

    module_match = re.search(r"\bmodule\s+\w+\s*\((.*?)\)\s*;", verilog_code, flags=re.S)
    scan_region = module_match.group(1) if module_match else verilog_code

    # Parse ANSI-style grouped declarations: input wire [7:0] a, b,
    grouped_pattern = re.compile(
        r"\b(input|output|inout)\b(.*?)(?=\b(?:input|output|inout)\b|$)",
        flags=re.I | re.S,
    )
    for direction, body in grouped_pattern.findall(scan_region):
        cleaned = re.sub(r"\b(?:wire|reg|logic|signed|unsigned)\b", " ", body, flags=re.I)
        cleaned = cleaned.strip().rstrip(",")
        if not cleaned:
            continue

        width = ""
        width_match = re.match(r"^\s*(\[[^\]]+\])\s*(.*)$", cleaned, flags=re.S)
        if width_match:
            width = width_match.group(1).strip()
            names_text = width_match.group(2).strip()
        else:
            names_text = cleaned

        for raw_name in names_text.split(","):
            item = raw_name.strip()
            if not item:
                continue
            item = item.split("=")[0].strip()
            name_match = re.search(r"\b([A-Za-z_]\w*)\b", item)
            if not name_match:
                continue
            ports.append({"dir": direction.lower(), "width": width, "name": name_match.group(1)})

    # Fallback for non-ANSI style
    if not ports:
        pattern = re.compile(
            r"\b(input|output|inout)\b(?:\s+(?:wire|reg|logic|signed|unsigned))*\s*(\[[^\]]+\])?\s*([A-Za-z_]\w*)",
            flags=re.I,
        )
        for direction, width, name in pattern.findall(verilog_code):
            ports.append({"dir": direction.lower(), "width": width.strip(), "name": name})

    # Deduplicate by name, preserving order
    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for port in ports:
        if port["name"] not in seen:
            seen.add(port["name"])
            unique.append(port)
    return unique


def extract_signal_names(verilog_code: str) -> set[str]:
    """Extract all signal names (ports + internal wires/regs) from Verilog source."""
    signals: set[str] = set()
    for pattern in [
        re.compile(
            r"\b(?:input|output|inout)\b(?:\s+(?:wire|reg|logic|signed|unsigned))*\s*(?:\[[^\]]+\])?\s*([A-Za-z_]\w*)",
            flags=re.I,
        ),
        re.compile(
            r"\b(?:wire|reg|logic)\b(?:\s+(?:signed|unsigned))*\s*(?:\[[^\]]+\])?\s*([A-Za-z_]\w*)",
            flags=re.I,
        ),
    ]:
        for name in pattern.findall(verilog_code):
            signals.add(str(name))
    return signals


def sanitize_identifier(name: str, default: str = "GeneratedTop") -> str:
    """Sanitize a string to be a valid Verilog/Scala identifier."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", name or "")
    if not cleaned:
        return default
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    return cleaned


def extract_marked_or_fenced_code(raw_text: str) -> str:
    """Extract code between [BEGIN]/[DONE] or markdown fences."""
    if not raw_text:
        return ""
    marked = re.findall(r"\[BEGIN\](.*?)\[DONE\]", raw_text, flags=re.S | re.I)
    if marked:
        return marked[-1].strip()
    fenced = re.findall(r"```(?:scala|verilog|systemverilog)?\s*(.*?)```", raw_text, flags=re.S | re.I)
    if fenced:
        return fenced[-1].strip()
    return raw_text.strip()


def clip_text(text: str, max_len: int) -> str:
    """Truncate text to max_len, appending a truncation marker."""
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len] + "\n...[truncated]..."
