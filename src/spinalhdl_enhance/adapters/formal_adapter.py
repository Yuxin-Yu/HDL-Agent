from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Any

from spinalhdl_enhance.domain.models import PropertySpec
from spinalhdl_enhance.utils.shared import extract_module_name, extract_signal_names


@dataclass(frozen=True)
class PropertyCheckRequest:
    verilog_path: Path
    properties: list[PropertySpec]
    top_module: str = ""


@dataclass(frozen=True)
class FormalResult:
    tool: str
    passed: bool
    syntax_passed: bool
    formal_status: str
    vacuous_count: int
    failed_properties: list[str]
    messages: list[str]
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MockFormalAdapter:
    """MVP property checker using syntax and scope validation."""

    def run_property_check(self, request: PropertyCheckRequest) -> FormalResult:
        verilog_text = request.verilog_path.read_text(encoding="utf-8")
        signals = extract_signal_names(verilog_text)
        failed_properties: list[str] = []
        messages: list[str] = []
        syntax_passed = True
        seen_names: set[str] = set()

        for prop in request.properties:
            if not prop.name.strip():
                failed_properties.append(prop.property_id or "<unnamed>")
                messages.append("Property missing name.")
                syntax_passed = False
                continue
            if prop.name in seen_names:
                failed_properties.append(prop.name)
                messages.append(f"Duplicate property name: {prop.name}")
                syntax_passed = False
                continue
            seen_names.add(prop.name)

            if prop.kind not in {"assert", "assume", "cover"}:
                failed_properties.append(prop.name)
                messages.append(f"Unsupported property kind: {prop.kind}")
                syntax_passed = False
                continue

            code = (prop.sva_code or "").strip()
            if not code:
                failed_properties.append(prop.name)
                messages.append(f"Property `{prop.name}` has empty SVA code.")
                syntax_passed = False
                continue

            if not self._looks_like_supported_property(code):
                failed_properties.append(prop.name)
                messages.append(f"Property `{prop.name}` uses unsupported syntax for MVP checker.")
                syntax_passed = False
                continue

            missing_signals = [signal for signal in prop.scope_signals if signal not in signals]
            if missing_signals:
                failed_properties.append(prop.name)
                messages.append(
                    f"Property `{prop.name}` references missing signals: {', '.join(missing_signals)}"
                )
                syntax_passed = False
                continue

        passed = not failed_properties
        return FormalResult(
            tool="mock_formal",
            passed=passed,
            syntax_passed=syntax_passed,
            formal_status="passed" if passed else "failed",
            vacuous_count=0,
            failed_properties=failed_properties,
            messages=messages,
            metadata={
                "signal_count": len(signals),
                "signals": sorted(signals),
                "top_module": request.top_module or extract_module_name(verilog_text),
            },
        )

    @staticmethod
    def _looks_like_supported_property(code: str) -> bool:
        lowered = code.lower()
        return (
            "assert" in lowered
            or "assume" in lowered
            or "cover" in lowered
            or lowered.startswith("always @")
        )

