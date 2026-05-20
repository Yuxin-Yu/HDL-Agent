from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from spinalhdl_enhance.utils.shared import extract_module_name, extract_ports


@dataclass(frozen=True)
class EquivalenceResult:
    passed: bool
    method: str
    top_module: str
    before_path: str
    after_path: str
    reason: str = ""
    metadata: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["metadata"] = dict(self.metadata or {})
        return payload


class WeakEquivalenceAdapter:
    """Best-effort structural equivalence for MVP validation."""

    def check(self, before: Path, after: Path, top: str) -> EquivalenceResult:
        before_text = before.read_text(encoding="utf-8")
        after_text = after.read_text(encoding="utf-8")

        before_module = extract_module_name(before_text)
        after_module = extract_module_name(after_text)
        before_port_list = [p["name"] for p in extract_ports(before_text)]
        after_port_list = [p["name"] for p in extract_ports(after_text)]

        passed = (
            bool(before_module)
            and before_module == after_module
            and before_port_list == after_port_list
        )
        reason = (
            "Module name and ordered port list match."
            if passed
            else "Weak equivalence failed: module or port signature changed."
        )
        return EquivalenceResult(
            passed=passed,
            method="weak_signature",
            top_module=top or after_module or before_module,
            before_path=str(before),
            after_path=str(after),
            reason=reason,
            metadata={
                "before_module": before_module,
                "after_module": after_module,
                "before_ports": before_port_list,
                "after_ports": after_port_list,
            },
        )
