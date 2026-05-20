from __future__ import annotations

from spinalhdl_enhance.api.request_builders import (
    build_code_request,
    build_lint_analyze_request,
    build_lint_fix_request,
    build_property_generate_request,
    build_property_validate_request,
)
from spinalhdl_enhance.services.code_assist_service import (
    CodeAssistResponse,
    CodeAssistService,
)
from spinalhdl_enhance.services.lint_assist_service import (
    LintAnalyzeResponse,
    LintAssistService,
    LintFixResponse,
)
from spinalhdl_enhance.services.property_assist_service import (
    PropertyAssistService,
    PropertyGenerateResponse,
    PropertyValidateResponse,
)


class CapabilityWorkflowCoordinator:
    def __init__(
        self,
        *,
        code_service: CodeAssistService | None = None,
        lint_service: LintAssistService | None = None,
        property_service: PropertyAssistService | None = None,
    ) -> None:
        self._code_service = code_service or CodeAssistService()
        self._lint_service = lint_service or LintAssistService()
        self._property_service = property_service or PropertyAssistService()

    def generate_code(self, data: dict[str, object]) -> CodeAssistResponse:
        return self._code_service.generate(build_code_request(data))

    def analyze_lint(self, data: dict[str, object]) -> LintAnalyzeResponse:
        return self._lint_service.analyze(build_lint_analyze_request(data))

    def fix_lint(self, data: dict[str, object]) -> LintFixResponse:
        return self._lint_service.fix(build_lint_fix_request(data))

    def generate_property(self, data: dict[str, object]) -> PropertyGenerateResponse:
        return self._property_service.generate(build_property_generate_request(data))

    def validate_property(self, data: dict[str, object]) -> PropertyValidateResponse:
        return self._property_service.validate(build_property_validate_request(data))


CAPABILITY_WORKFLOW_COORDINATOR = CapabilityWorkflowCoordinator()
