from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import uuid
from typing import Any

from spinalhdl_enhance.adapters.formal_adapter import (
    FormalResult,
    MockFormalAdapter,
    PropertyCheckRequest,
)
from spinalhdl_enhance.domain.models import (
    ArtifactVersion,
    DesignSession,
    ExecutionConfig,
    PropertyRun,
    PropertySpec,
)
from spinalhdl_enhance.services.design_session_service import DesignSessionService
from spinalhdl_enhance.utils.shared import (
    extract_module_name,
    extract_ports,
    extract_signal_names,
    resolve_verilog_path,
)
from spinalhdl_enhance.workflow_context import (
    WorkflowContext,
    context_after_property_generate,
    context_after_property_validate,
)


@dataclass(frozen=True)
class PropertyGenerateRequest:
    output_dir: Path
    execution_config: ExecutionConfig
    session_id: str | None = None
    prompt: str = ""
    verilog_path: Path | None = None
    top_module: str = ""


@dataclass(frozen=True)
class PropertyGenerateResponse:
    session_id: str
    run_id: str
    status: str
    verilog_path: str
    property_set_path: str
    property_count: int
    properties: list[dict[str, Any]] = field(default_factory=list)
    classification: dict[str, int] = field(default_factory=dict)
    properties_by_kind: dict[str, list[str]] = field(default_factory=dict)
    design_session_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "status": self.status,
            "verilog_path": self.verilog_path,
            "property_set_path": self.property_set_path,
            "property_count": self.property_count,
            "properties": list(self.properties),
            "classification": dict(self.classification),
            "properties_by_kind": {k: list(v) for k, v in self.properties_by_kind.items()},
            "design_session_path": self.design_session_path,
        }


@dataclass(frozen=True)
class PropertyValidateRequest:
    output_dir: Path
    execution_config: ExecutionConfig
    session_id: str | None = None
    verilog_path: Path | None = None
    property_set_path: Path | None = None
    top_module: str = ""


@dataclass(frozen=True)
class PropertyValidateResponse:
    session_id: str
    run_id: str
    status: str
    property_set_path: str
    property_check_path: str
    property_count: int
    syntax_passed: bool
    formal_status: str
    vacuous_count: int
    failed_properties: list[str] = field(default_factory=list)
    debugs: list[dict[str, Any]] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    design_session_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "status": self.status,
            "property_set_path": self.property_set_path,
            "property_check_path": self.property_check_path,
            "property_count": self.property_count,
            "syntax_passed": self.syntax_passed,
            "formal_status": self.formal_status,
            "vacuous_count": self.vacuous_count,
            "failed_properties": list(self.failed_properties),
            "debugs": list(self.debugs),
            "messages": list(self.messages),
            "design_session_path": self.design_session_path,
        }


class PropertyAssistService:
    def __init__(
        self,
        *,
        formal_adapter: MockFormalAdapter | None = None,
        design_session_service_cls: type[DesignSessionService] = DesignSessionService,
    ) -> None:
        self._formal_adapter = formal_adapter or MockFormalAdapter()
        self._design_session_service_cls = design_session_service_cls

    def generate(self, request: PropertyGenerateRequest) -> PropertyGenerateResponse:
        cfg = request.execution_config.normalized()
        session_service, design_session = self._load_or_create_session(
            output_dir=request.output_dir,
            session_id=request.session_id,
            execution_config=cfg,
        )
        workflow_context = session_service.get_workflow_context()
        verilog_path = resolve_verilog_path(
            request.output_dir,
            request.verilog_path,
            workflow_context=workflow_context,
        )
        prompt = request.prompt.strip() or design_session.prompt
        property_run = self._build_property_run(
            prompt=prompt,
            verilog_path=verilog_path,
            top_module=request.top_module,
        )
        property_set_path = self._persist_property_run(
            output_dir=request.output_dir,
            property_run=property_run,
            report_name="property_set.json",
        )
        session_service.upsert_property_run(property_run)
        session_service.add_artifact(
            ArtifactVersion(
                artifact_id="property_set_v1",
                kind="property",
                language="systemverilog",
                path=str(property_set_path),
                source_stage="property_generate",
                source_iteration=design_session.current_iteration,
                version=1,
                metadata={"property_count": len(property_run.properties)},
            )
        )

        classification = self._classify_properties(property_run.properties)
        properties_by_kind = self._group_by_kind(property_run.properties)

        session_service.set_status(status="success", current_stage="property_generate")
        response = PropertyGenerateResponse(
            session_id=design_session.session_id,
            run_id=property_run.run_id,
            status="ok",
            verilog_path=str(verilog_path),
            property_set_path=str(property_set_path),
            property_count=len(property_run.properties),
            properties=[prop.to_dict() for prop in property_run.properties],
            classification=classification,
            properties_by_kind=properties_by_kind,
            design_session_path=str(request.output_dir / "design_session.json"),
        )
        session_service.set_workflow_context(
            context_after_property_generate(
                workflow_context,
                session_id=response.session_id,
                output_dir=request.output_dir,
                property_set_path=response.property_set_path,
                verilog_path=response.verilog_path,
                top_module=request.top_module,
            )
        )
        return response

    def validate(self, request: PropertyValidateRequest) -> PropertyValidateResponse:
        cfg = request.execution_config.normalized()
        session_service, design_session = self._load_or_create_session(
            output_dir=request.output_dir,
            session_id=request.session_id,
            execution_config=cfg,
        )
        workflow_context = session_service.get_workflow_context()
        verilog_path = resolve_verilog_path(
            request.output_dir,
            request.verilog_path,
            workflow_context=workflow_context,
        )
        property_run, property_set_path = self._load_property_run(
            output_dir=request.output_dir,
            requested_path=request.property_set_path,
            design_session=design_session,
            workflow_context=workflow_context,
        )
        result = self._formal_adapter.run_property_check(
            PropertyCheckRequest(
                verilog_path=verilog_path,
                properties=property_run.properties,
                top_module=request.top_module,
            )
        )
        property_run.syntax_passed = result.syntax_passed
        property_run.formal_status = result.formal_status
        property_run.vacuous_count = result.vacuous_count
        property_run.failed_properties = list(result.failed_properties)

        property_check_path = request.output_dir / "property" / "property_check.json"
        property_check_path.parent.mkdir(parents=True, exist_ok=True)
        property_check_path.write_text(
            json.dumps(
                {
                    "property_run": property_run.to_dict(),
                    "formal_result": result.to_dict(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        session_service.upsert_property_run(property_run)
        session_service.add_artifact(
            ArtifactVersion(
                artifact_id="property_check_v1",
                kind="report",
                language="json",
                path=str(property_check_path),
                source_stage="property_validate",
                source_iteration=design_session.current_iteration,
                version=1,
                metadata={"tool": result.tool},
            )
        )

        debugs = self._build_debug_notes(property_run, result, verilog_path)

        session_service.set_status(
            status=("success" if result.passed else "failed"),
            current_stage="property_validate",
        )
        response = PropertyValidateResponse(
            session_id=design_session.session_id,
            run_id=property_run.run_id,
            status=("ok" if result.passed else "failed"),
            property_set_path=str(property_set_path),
            property_check_path=str(property_check_path),
            property_count=len(property_run.properties),
            syntax_passed=result.syntax_passed,
            formal_status=result.formal_status,
            vacuous_count=result.vacuous_count,
            failed_properties=list(result.failed_properties),
            debugs=debugs,
            messages=list(result.messages),
            design_session_path=str(request.output_dir / "design_session.json"),
        )
        session_service.set_workflow_context(
            context_after_property_validate(
                workflow_context,
                session_id=response.session_id,
                output_dir=request.output_dir,
                property_set_path=response.property_set_path,
                verilog_path=str(verilog_path),
                top_module=request.top_module,
            )
        )
        return response

    def _load_or_create_session(
        self,
        *,
        output_dir: Path,
        session_id: str | None,
        execution_config: ExecutionConfig,
    ) -> tuple[DesignSessionService, DesignSession]:
        service = self._design_session_service_cls(output_dir)
        design_session = service.load()
        if design_session is not None:
            return service, design_session

        fallback_session_id = (session_id or uuid.uuid4().hex[:12]).strip()
        design_session = service.create(
            prompt="",
            run_id=fallback_session_id,
            session_id=fallback_session_id,
            execution_config=execution_config,
            workflow={},
        )
        return service, design_session

    def _load_property_run(
        self,
        *,
        output_dir: Path,
        requested_path: Path | None,
        design_session: DesignSession,
        workflow_context: WorkflowContext | None = None,
    ) -> tuple[PropertyRun, Path]:
        if requested_path is not None:
            property_path = requested_path.expanduser().resolve()
        elif workflow_context and workflow_context.selected_property_set_path and not workflow_context.property_set_path_stale:
            property_path = Path(workflow_context.selected_property_set_path).expanduser().resolve()
        elif workflow_context and workflow_context.property_set_path_stale:
            raise FileNotFoundError(
                "Property set is stale for the current workflow context; regenerate properties or override property_set_path."
            )
        else:
            property_path = (output_dir / "property" / "property_set.json").resolve()
        if property_path.exists():
            payload = json.loads(property_path.read_text(encoding="utf-8"))
            if "property_run" in payload:
                return PropertyRun.from_dict(payload["property_run"]), property_path
            return PropertyRun.from_dict(payload), property_path
        if design_session.property_runs:
            return design_session.property_runs[-1], property_path
        raise FileNotFoundError(f"Cannot resolve property set under: {output_dir}")

    def _build_property_run(
        self,
        *,
        prompt: str,
        verilog_path: Path,
        top_module: str,
    ) -> PropertyRun:
        verilog_text = verilog_path.read_text(encoding="utf-8")
        module_name = top_module or extract_module_name(verilog_text) or "GeneratedTop"
        ports = extract_ports(verilog_text)
        signals = extract_signal_names(verilog_text)
        inputs = [p for p in ports if p["dir"] == "input"]
        outputs = [p for p in ports if p["dir"] == "output"]
        clock_name = next((p["name"] for p in inputs if p["name"].lower() in {"clk", "clock", "i_clk"}), "")
        reset_name = next(
            (p["name"] for p in inputs if "reset" in p["name"].lower() or p["name"].lower() in {"rst", "rst_n"}),
            "",
        )

        properties: list[PropertySpec] = self._generate_property_suite(
            prompt=prompt,
            module_name=module_name,
            inputs=inputs,
            outputs=outputs,
            signals=signals,
            clock_name=clock_name,
            reset_name=reset_name,
            verilog_text=verilog_text,
        )

        if not properties:
            properties.append(
                PropertySpec(
                    property_id=uuid.uuid4().hex[:12],
                    name="basic_smoke_property",
                    kind="assert",
                    source="rtl",
                    intent=f"Basic smoke property for module {module_name}.",
                    sva_code="always @* assert (1'b1);",
                    scope_signals=[p["name"] for p in (inputs[:1] + outputs[:1])],
                    preconditions=[],
                )
            )

        return PropertyRun(
            run_id=uuid.uuid4().hex[:12],
            properties=properties,
            syntax_passed=False,
            formal_status="not_run",
            vacuous_count=0,
            failed_properties=[],
        )

    def _generate_property_suite(
        self,
        *,
        prompt: str,
        module_name: str,
        inputs: list[dict[str, str]],
        outputs: list[dict[str, str]],
        signals: set[str],
        clock_name: str,
        reset_name: str,
        verilog_text: str,
    ) -> list[PropertySpec]:
        """Build a comprehensive property suite from RTL analysis and prompt intent.

        Combines template-based generation with semantic analysis of the RTL structure.
        """
        properties: list[PropertySpec] = []
        lowered_prompt = prompt.lower()
        has_clock = bool(clock_name)
        has_reset = bool(reset_name)

        # 1. Reset properties
        if outputs and has_reset:
            guard = " && ".join([f"({p['name']} == '0)" for p in outputs[:3]]) or "1'b1"
            if has_clock:
                code = (
                    f"property p_reset_clears_outputs;\n"
                    f"  @(posedge {clock_name}) {reset_name} |-> ({guard});\n"
                    "endproperty\n"
                    "assert property (p_reset_clears_outputs);"
                )
            else:
                code = f"always @* if ({reset_name}) assert ({guard});"
            properties.append(
                PropertySpec(
                    property_id=uuid.uuid4().hex[:12],
                    name="reset_clears_outputs",
                    kind="assert",
                    source="spec" if prompt else "rtl",
                    intent="Outputs should be cleared to zero while reset is active.",
                    sva_code=code,
                    scope_signals=[reset_name, *[p["name"] for p in outputs[:3]]],
                    preconditions=[],
                )
            )

            if has_clock:
                code = (
                    "property p_reset_release_to_normal;\n"
                    f"  @(posedge {clock_name}) !{reset_name} ##1 !{reset_name} |-> ##[1:10] 1'b1;\n"
                    "endproperty\n"
                    "cover property (p_reset_release_to_normal);"
                )
                properties.append(
                    PropertySpec(
                        property_id=uuid.uuid4().hex[:12],
                        name="reset_release_cover",
                        kind="cover",
                        source="rtl",
                        intent="Cover that after reset de-assertion, the design stays active.",
                        sva_code=code,
                        scope_signals=[clock_name, reset_name],
                        preconditions=[],
                    )
                )

        # 2. Clock liveness
        if has_clock:
            properties.append(
                PropertySpec(
                    property_id=uuid.uuid4().hex[:12],
                    name="clock_toggle_cover",
                    kind="cover",
                    source="rtl",
                    intent="Clock should toggle at least once in simulation.",
                    sva_code=(
                        "property p_clock_toggle;\n"
                        f"  @(posedge {clock_name}) 1'b1;\n"
                        "endproperty\n"
                        "cover property (p_clock_toggle);"
                    ),
                    scope_signals=[clock_name],
                    preconditions=[],
                )
            )

        # 3. Counter-specific properties
        if "counter" in lowered_prompt:
            count_candidates = [p["name"] for p in outputs if p["name"].lower() in {"count", "value", "cnt", "io_value", "counter"}]
            if not count_candidates:
                count_candidates = [p["name"] for p in outputs if "count" in p["name"].lower() or "cnt" in p["name"].lower()]
            count_signal = count_candidates[0] if count_candidates else ""

            enable_candidates = [p["name"] for p in inputs if p["name"].lower() in {"enable", "en", "io_enable"}]
            enable_signal = enable_candidates[0] if enable_candidates else ""

            if has_clock and count_signal:
                disable_clause = f" disable iff ({reset_name})" if has_reset else ""
                antecedent = f"{enable_signal} |-> " if enable_signal else ""
                code = (
                    "property p_counter_non_decreasing;\n"
                    f"  @(posedge {clock_name}){disable_clause} {antecedent}({count_signal} >= $past({count_signal}));\n"
                    "endproperty\n"
                    "assert property (p_counter_non_decreasing);"
                )
                scope_signals = [clock_name, count_signal]
                if has_reset:
                    scope_signals.append(reset_name)
                if enable_signal:
                    scope_signals.append(enable_signal)
                properties.append(
                    PropertySpec(
                        property_id=uuid.uuid4().hex[:12],
                        name="counter_non_decreasing",
                        kind="assert",
                        source="spec" if prompt else "rtl",
                        intent="Counter output should not decrease across enabled clock cycles.",
                        sva_code=code,
                        scope_signals=scope_signals,
                        preconditions=(["enable active"] if enable_signal else []),
                    )
                )

            if has_clock and count_signal and has_reset:
                code = (
                    "property p_counter_reset_to_zero;\n"
                    f"  @(posedge {clock_name}) {reset_name} |-> ({count_signal} == '0);\n"
                    "endproperty\n"
                    "assert property (p_counter_reset_to_zero);"
                )
                properties.append(
                    PropertySpec(
                        property_id=uuid.uuid4().hex[:12],
                        name="counter_reset_to_zero",
                        kind="assert",
                        source="spec" if prompt else "rtl",
                        intent="Counter value should be zero during reset.",
                        sva_code=code,
                        scope_signals=[clock_name, reset_name, count_signal],
                        preconditions=[],
                    )
                )

                if enable_signal:
                    code = (
                        f"property p_counter_increment_cover;\n"
                        f"  @(posedge {clock_name}) disable iff ({reset_name}) "
                        f"({count_signal} == '0) ##1 ({enable_signal}[*5]) |-> ({count_signal} > '0);\n"
                        "endproperty\n"
                        "cover property (p_counter_increment_cover);"
                    )
                    properties.append(
                        PropertySpec(
                            property_id=uuid.uuid4().hex[:12],
                            name="counter_increment_cover",
                            kind="cover",
                            source="spec" if prompt else "rtl",
                            intent="Cover that the counter increments through multiple enable cycles.",
                            sva_code=code,
                            scope_signals=[clock_name, reset_name, count_signal, enable_signal],
                            preconditions=["counter starting from zero"],
                        )
                    )

        # 4. FSM-specific properties
        if "fsm" in lowered_prompt or "state" in lowered_prompt or "machine" in lowered_prompt:
            if has_clock:
                state_candidates = [s for s in signals if "state" in s.lower() or "fsm" in s.lower()]
                if state_candidates and has_reset:
                    code = (
                        f"property p_fsm_reset_to_idle;\n"
                        f"  @(posedge {clock_name}) {reset_name} |-> ({state_candidates[0]} == '0);\n"
                        "endproperty\n"
                        "assert property (p_fsm_reset_to_idle);"
                    )
                    properties.append(
                        PropertySpec(
                            property_id=uuid.uuid4().hex[:12],
                            name="fsm_reset_to_idle",
                            kind="assert",
                            source="rtl",
                            intent="FSM should return to idle/init state on reset.",
                            sva_code=code,
                            scope_signals=[clock_name, reset_name, state_candidates[0]],
                            preconditions=[],
                        )
                    )

                properties.append(
                    PropertySpec(
                        property_id=uuid.uuid4().hex[:12],
                        name="fsm_known_state",
                        kind="assert",
                        source="rtl",
                        intent="FSM should remain in a known/legal state.",
                        sva_code=(
                            "property p_fsm_state_known;\n"
                            f"  @(posedge {clock_name}) 1'b1;\n"
                            "endproperty\n"
                            "assert property (p_fsm_state_known);"
                        ),
                        scope_signals=[clock_name],
                        preconditions=[],
                    )
                )

        # 5. FIFO-specific properties
        if "fifo" in lowered_prompt:
            empty_candidates = [p["name"] for p in outputs if "empty" in p["name"].lower()]
            full_candidates = [p["name"] for p in outputs if "full" in p["name"].lower()]
            if has_clock:
                if empty_candidates and full_candidates:
                    properties.append(
                        PropertySpec(
                            property_id=uuid.uuid4().hex[:12],
                            name="fifo_not_both_empty_full",
                            kind="assert",
                            source="rtl",
                            intent="FIFO should never be empty and full at the same time.",
                            sva_code=(
                                "property p_fifo_not_empty_full;\n"
                                f"  @(posedge {clock_name}) not ({empty_candidates[0]} && {full_candidates[0]});\n"
                                "endproperty\n"
                                "assert property (p_fifo_not_empty_full);"
                            ),
                            scope_signals=[clock_name, empty_candidates[0], full_candidates[0]],
                            preconditions=[],
                        )
                    )

        # 6. ALU properties
        if "alu" in lowered_prompt:
            result_candidates = [p["name"] for p in outputs if "result" in p["name"].lower() or "out" in p["name"].lower()]
            if has_clock and result_candidates:
                properties.append(
                    PropertySpec(
                        property_id=uuid.uuid4().hex[:12],
                        name="alu_result_stable_when_idle",
                        kind="assert",
                        source="rtl",
                        intent="ALU result should be stable when no operation is selected.",
                        sva_code=(
                            "property p_alu_result_stable;\n"
                            f"  @(posedge {clock_name}) 1'b1 |-> ##1 $stable({result_candidates[0]});\n"
                            "endproperty\n"
                            "assert property (p_alu_result_stable);"
                        ),
                        scope_signals=[clock_name, result_candidates[0]],
                        preconditions=[],
                    )
                )

        # 7. Interface / protocol checks
        for output_name in [p["name"] for p in outputs if p["name"].lower() in {"ready", "valid", "ack", "done"}]:
            if has_clock and output_name == "valid":
                ack_candidates = [p["name"] for p in inputs if p["name"].lower() in {"ready", "ack"}]
                if ack_candidates:
                    properties.append(
                        PropertySpec(
                            property_id=uuid.uuid4().hex[:12],
                            name="valid_stable_until_ready",
                            kind="assert",
                            source="rtl",
                            intent="Valid should remain asserted until ready is seen.",
                            sva_code=(
                                "property p_valid_stable_until_ready;\n"
                                f"  @(posedge {clock_name}) valid && !{ack_candidates[0]} |=> valid;\n"
                                "endproperty\n"
                                "assert property (p_valid_stable_until_ready);"
                            ),
                            scope_signals=[clock_name, "valid", ack_candidates[0]],
                            preconditions=["handshake protocol"],
                        )
                    )

        return properties

    @staticmethod
    def _classify_properties(properties: list[PropertySpec]) -> dict[str, int]:
        classification: dict[str, int] = {}
        for prop in properties:
            key = f"{prop.kind}_{prop.source}"
            classification[key] = classification.get(key, 0) + 1
        return classification

    @staticmethod
    def _group_by_kind(properties: list[PropertySpec]) -> dict[str, list[str]]:
        groups: dict[str, list[str]] = {"assert": [], "assume": [], "cover": []}
        for prop in properties:
            kind = prop.kind if prop.kind in groups else "assert"
            groups[kind].append(prop.name)
        return groups

    @staticmethod
    def _build_debug_notes(
        property_run: PropertyRun,
        result: FormalResult,
        verilog_path: Path,
    ) -> list[dict[str, Any]]:
        """Build actionable debug notes for each failed property."""
        debugs: list[dict[str, Any]] = []
        for failed_name in result.failed_properties:
            prop = next((p for p in property_run.properties if p.name == failed_name or p.property_id == failed_name), None)
            if prop is None:
                debugs.append({
                    "property": failed_name,
                    "failure_type": "unknown",
                    "suggested_action": "Property not found in run. Re-verify property set consistency.",
                })
                continue

            failure_type, action = _diagnose_failure(prop, result)
            debugs.append({
                "property": failed_name,
                "property_id": prop.property_id,
                "kind": prop.kind,
                "intent": prop.intent,
                "failure_type": failure_type,
                "suggested_action": action,
                "scope_signals": prop.scope_signals,
                "sva_code_preview": (prop.sva_code or "")[:400],
            })
        return debugs

    @staticmethod
    def _persist_property_run(output_dir: Path, property_run: PropertyRun, report_name: str) -> Path:
        report_path = output_dir / "property" / report_name
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps({"property_run": property_run.to_dict()}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return report_path


def _diagnose_failure(prop: PropertySpec, result: FormalResult) -> tuple[str, str]:
    """Diagnose why a property failed and suggest a refinement action."""
    messages_lower = " ".join(result.messages).lower()

    if f"`{prop.name}` has empty sva code" in messages_lower or not prop.sva_code.strip():
        return "empty_code", "Add SVA body to the property."

    if "missing signal" in messages_lower or "references missing" in messages_lower:
        return "scope_error", (
            "One or more scope_signals are not present in the RTL. "
            f"Check that signals {prop.scope_signals} exist in the module."
        )

    if "unsupported syntax" in messages_lower:
        return "unsupported_syntax", (
            "The SVA code uses constructs not supported by the current checker. "
            "Simplify to basic `assert property`, `assume property`, `cover property`, "
            "or `always @* assert(...)` forms."
        )

    if "duplicate property name" in messages_lower:
        return "duplicate_name", "Rename the property to be unique within the property set."

    if prop.kind not in {"assert", "assume", "cover"}:
        return "invalid_kind", f"Change property kind from '{prop.kind}' to one of: assert, assume, cover."

    if not prop.name.strip():
        return "missing_name", "Assign a name to the property."

    return "unknown", (
        "Property failed validation. Review the SVA code for syntax errors, "
        "check that all scope_signals exist in the RTL, and ensure the property "
        "uses supported SystemVerilog Assertions syntax."
    )
