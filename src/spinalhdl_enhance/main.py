#!/usr/bin/env python
"""Entry points for the SpinalHDL enhancement framework."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.prompt_entry import DOCUMENT_SUFFIXES, MinerUPromptExtractor, MinerUPromptOptions
from spinalhdl_enhance.services.full_pipeline_service import FullPipelineRequest, FullPipelineService
from spinalhdl_enhance.status_view import RunStatusBoard


DEFAULT_PROMPT = "Implement an 8-bit counter with asynchronous reset in SpinalHDL"
SUPPORTED_PROMPT_TEXT_SUFFIXES = {".txt", ".md", ".prompt", ".json"}


def _slugify(text: str, fallback: str = "prompt") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip()).strip("_")
    return slug[:80] or fallback


def _resolve_iterations(cli_value: int | None = None) -> int:
    raw = str(cli_value) if cli_value is not None else os.getenv("MAX_ITERATIONS", "3").strip()
    try:
        value = int(raw)
    except ValueError:
        return 3
    return max(1, value)


def _int_from_env(key: str, default: int) -> int:
    raw = os.getenv(key, str(default)).strip()
    try:
        return int(raw)
    except ValueError:
        return default


def _bool_from_text(raw: str, default: bool = False) -> bool:
    lowered = (raw or "").strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    return default


def _write_report(prompt: str, result: dict[str, Any], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "generation_report.md"
    hdl_target = str(result.get("hdl_target", "spinalhdl"))
    source_code = result.get("source_code") or result.get("spinalhdl_code", "")
    source_label = {
        "spinalhdl": "SpinalHDL",
        "chisel": "Chisel",
        "verilog": "Verilog",
    }.get(hdl_target, hdl_target)
    source_lang = "verilog" if hdl_target == "verilog" else "scala"
    report = [
        "# HDLAgent Generation and Verification Report",
        "",
        f"- Time: {datetime.now().isoformat()}",
        f"- Agent: {result.get('agent_name', 'HDLAgent')}",
        f"- HDL Target: {hdl_target}",
        f"- Prompt: {prompt}",
        f"- Success: {result.get('success')}",
        f"- Iterations: {result.get('iterations')}",
        f"- Module: {result.get('module_name')}",
        "",
        "## Topics",
        "",
        json.dumps(result.get("topics", []), ensure_ascii=False, indent=2),
        "",
        "## Final Feedback",
        "",
        result.get("feedback", "") or "N/A",
        "",
        f"## Final Source ({source_label})",
        "",
        f"```{source_lang}",
        source_code,
        "```",
        "",
        "## Final Verilog",
        "",
        "```verilog",
        result.get("verilog_code", ""),
        "```",
        "",
        "## Final Testbench",
        "",
        "```verilog",
        result.get("testbench_code", ""),
        "```",
        "",
        "## Simulation Output",
        "",
        "```text",
        result.get("simulation_output", ""),
        "```",
    ]
    report_path.write_text("\n".join(report), encoding="utf-8")
    return report_path


def _parse_cli() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="SpinalHDL enhancement pipeline runner")
    parser.add_argument("--prompt", help="Direct prompt string")
    parser.add_argument("--prompt-path", help="Path to prompt file or directory")
    parser.add_argument("--max-iterations", type=int, help="Maximum generation iterations")
    parser.add_argument(
        "--hdl-target",
        default=os.getenv("HDL_TARGET", "spinalhdl"),
        choices=["spinalhdl", "verilog", "chisel"],
        help="Target HDL type (default from HDL_TARGET or spinalhdl)",
    )
    parser.add_argument(
        "--enable-verilator-syntax-check",
        default=os.getenv("ENABLE_VERILATOR_SYNTAX_CHECK", "1"),
        choices=["0", "1"],
        help="Enable syntax check stage (1/0)",
    )
    parser.add_argument(
        "--enable-verilator-simulation",
        default=os.getenv("ENABLE_VERILATOR_SIMULATION", "1"),
        choices=["0", "1"],
        help="Enable simulation stage (1/0)",
    )
    parser.add_argument(
        "--status-ui",
        default=os.getenv("HDL_AGENT_STATUS_UI", "1"),
        choices=["0", "1"],
        help="Enable split terminal status board (1/0)",
    )
    parser.add_argument(
        "--mineru-backend",
        default=os.getenv("SPINAL_PROMPT_MINERU_BACKEND", "pipeline"),
        help="MinerU backend for PDF/image prompt extraction (default: pipeline)",
    )
    parser.add_argument(
        "--mineru-method",
        default=os.getenv("SPINAL_PROMPT_MINERU_METHOD", "auto"),
        help="MinerU parse method for PDF/image prompt extraction (default: auto)",
    )
    parser.add_argument(
        "--mineru-lang",
        default=os.getenv("SPINAL_PROMPT_MINERU_LANG", "ch"),
        help="MinerU OCR language hint for PDF/image prompt extraction (default: ch)",
    )
    parser.add_argument(
        "--prompt-max-chars",
        type=int,
        default=_int_from_env("SPINAL_PROMPT_MAX_CHARS", 12000),
        help="Max extracted chars when PDF/image is converted to prompt text",
    )
    parser.add_argument("inline_prompt", nargs="*", help="Inline prompt text, or single path")
    return parser.parse_args()


def _extract_prompts_from_text(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"\n\s*---+\s*\n", text) if part.strip()]
    return parts if parts else [text.strip()]


def _extract_prompts_from_file(file_path: Path) -> list[str]:
    raw = file_path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if file_path.suffix.lower() == ".json":
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(item).strip() for item in data if str(item).strip()]
            if isinstance(data, dict) and isinstance(data.get("prompts"), list):
                return [str(item).strip() for item in data["prompts"] if str(item).strip()]
        except Exception:
            pass
    return _extract_prompts_from_text(raw)


def _build_mineru_options(cli_args: argparse.Namespace) -> MinerUPromptOptions:
    return MinerUPromptOptions(
        backend=str(cli_args.mineru_backend or "pipeline").strip() or "pipeline",
        method=str(cli_args.mineru_method or "auto").strip() or "auto",
        language=str(cli_args.mineru_lang or "ch").strip() or "ch",
        max_chars=max(1000, int(cli_args.prompt_max_chars or 12000)),
    )


def _load_prompts_from_path(
    path_text: str,
    prompt_extractor: MinerUPromptExtractor,
) -> list[tuple[str, str]]:
    path = Path(path_text).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Prompt path does not exist: {path}")

    prompts: list[tuple[str, str]] = []
    if path.is_file():
        if path.suffix.lower() in SUPPORTED_PROMPT_TEXT_SUFFIXES:
            for idx, prompt in enumerate(_extract_prompts_from_file(path), start=1):
                prompts.append((f"{path.stem}_{idx:02d}", prompt))
            return prompts

        if path.suffix.lower() in DOCUMENT_SUFFIXES:
            prompts.append((f"{path.stem}_01", prompt_extractor.extract_prompt(path)))
            return prompts

        raise ValueError(
            f"Unsupported prompt file suffix: {path.suffix}. "
            f"Text: {sorted(SUPPORTED_PROMPT_TEXT_SUFFIXES)}, "
            f"Docs: {sorted(DOCUMENT_SUFFIXES)}"
        )

    files = sorted(
        item for item in path.rglob("*")
        if item.is_file() and (
            item.suffix.lower() in SUPPORTED_PROMPT_TEXT_SUFFIXES
            or item.suffix.lower() in DOCUMENT_SUFFIXES
        )
    )
    for file_path in files:
        if file_path.suffix.lower() in SUPPORTED_PROMPT_TEXT_SUFFIXES:
            prompt_list = _extract_prompts_from_file(file_path)
            for idx, prompt in enumerate(prompt_list, start=1):
                label = f"{file_path.stem}_{idx:02d}"
                prompts.append((label, prompt))
        elif file_path.suffix.lower() in DOCUMENT_SUFFIXES:
            label = f"{file_path.stem}_01"
            prompts.append((label, prompt_extractor.extract_prompt(file_path)))
    return prompts


def _resolve_prompt_inputs(
    cli_args: argparse.Namespace,
    prompt_extractor: MinerUPromptExtractor,
) -> list[tuple[str, str]]:
    if cli_args.prompt_path:
        return _load_prompts_from_path(cli_args.prompt_path, prompt_extractor=prompt_extractor)

    if cli_args.prompt:
        return [("inline_01", cli_args.prompt.strip())]

    if cli_args.inline_prompt:
        joined = " ".join(cli_args.inline_prompt).strip()
        if len(cli_args.inline_prompt) == 1 and Path(cli_args.inline_prompt[0]).exists():
            return _load_prompts_from_path(cli_args.inline_prompt[0], prompt_extractor=prompt_extractor)
        return [("inline_01", joined)]

    env_prompt_path = os.getenv("SPINAL_PROMPT_PATH", "").strip()
    if env_prompt_path:
        return _load_prompts_from_path(env_prompt_path, prompt_extractor=prompt_extractor)

    env_prompt = os.getenv("SPINAL_PROMPT", DEFAULT_PROMPT).strip()
    return [("default_01", env_prompt)]


def _print_run_banner(execution_config: ExecutionConfig, prompts: Iterable[tuple[str, str]]) -> None:
    prompt_count = len(list(prompts))
    print("=" * 72)
    print("HDLAgent code generation + conversion + verification automation")
    print("=" * 72)
    print(f"Prompt count: {prompt_count}")
    print(f"Max iterations: {execution_config.max_iterations}")
    print(f"HDL target: {execution_config.hdl_target}")
    print(f"Verilator syntax check: {int(bool(execution_config.syntax_check))}")
    print(f"Verilator simulation: {int(bool(execution_config.simulation))}")
    print("=" * 72)


def _build_status_callback(
    status_board: RunStatusBoard,
    extra_callback: Callable[[str, dict[str, Any]], None] | None = None,
) -> Callable[[str, dict[str, Any]], None]:
    def _callback(event: str, payload: dict[str, Any]) -> None:
        status_board.on_orchestrator_event(event, payload)
        if extra_callback is not None:
            extra_callback(event, payload)

    return _callback


def execute_prompts(
    prompts: list[tuple[str, str]],
    *,
    max_iterations: int,
    base_output_dir: Path,
    hdl_target: str,
    verilator_syntax: bool,
    verilator_simulation: bool,
    enable_status_ui: bool,
    execution_config: ExecutionConfig | None = None,
    status_callback: Callable[[str, dict[str, Any]], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    run_config = (
        execution_config.normalized()
        if execution_config is not None
        else ExecutionConfig(
            hdl_target=hdl_target,
            max_iterations=max_iterations,
            syntax_check=verilator_syntax,
            simulation=verilator_simulation,
            workflow_file=(os.getenv("SPINALHDL_WORKFLOW_FILE", "").strip() or None),
            agent_name=os.getenv("HDL_AGENT_NAME", "HDLAgent"),
            enable_status_ui=enable_status_ui,
        ).normalized()
    )
    base_output_dir.mkdir(parents=True, exist_ok=True)
    summary: list[dict[str, Any]] = []
    batch_summary: list[dict[str, Any]] = []
    status_board = RunStatusBoard(
        enabled=enable_status_ui,
        prompt_count=len(prompts),
        max_iterations=run_config.max_iterations,
        hdl_target=run_config.hdl_target,
        verilator_syntax=run_config.syntax_check,
        verilator_simulation=run_config.simulation,
    )
    pipeline_service = FullPipelineService()

    with status_board:
        _print_run_banner(execution_config=run_config, prompts=prompts)
        for index, (label, prompt) in enumerate(prompts, start=1):
            if should_stop is not None and should_stop():
                break
            status_board.set_prompt_progress(index)
            status_board.set_step("Preparing prompt", agent="orchestrator")
            if status_callback is not None:
                status_callback("step", {"step": "Preparing prompt", "agent": "orchestrator"})
            run_dir = base_output_dir / f"run_{index:02d}_{_slugify(label, fallback=f'prompt_{index:02d}')}"
            print(f"[Run {index}/{len(prompts)}] {label}")
            print(f"Prompt: {prompt}")

            response = pipeline_service.run(
                FullPipelineRequest(
                    prompt=prompt,
                    output_dir=run_dir,
                    execution_config=run_config,
                ),
                status_callback=_build_status_callback(status_board, status_callback),
                should_stop=should_stop,
            )
            result = response.result
            report_path = _write_report(prompt, result, run_dir)

            status_board.mark_prompt_done(
                success=bool(result.get("success")),
                iterations=int(result.get("iterations", 0)),
            )
            print(f"Success: {result.get('success')} | Iterations: {result.get('iterations')}")
            print(f"Report saved to: {report_path}")
            summary.append(
                {
                    "label": label,
                    "prompt": prompt,
                    "success": result.get("success"),
                    "iterations": result.get("iterations"),
                    "run_dir": str(run_dir),
                    "report_path": str(report_path),
                    "result": result,
                }
            )
            batch_summary.append(
                {
                    "label": label,
                    "success": result.get("success"),
                    "iterations": result.get("iterations"),
                    "run_dir": str(run_dir),
                }
            )

    summary_path = base_output_dir / "batch_summary.json"
    summary_path.write_text(json.dumps(batch_summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Batch summary saved to: {summary_path}")
    return summary


def run() -> None:
    cli_args = _parse_cli()
    max_iterations = _resolve_iterations(cli_args.max_iterations)
    prompt_extractor = MinerUPromptExtractor(
        output_root=Path("output"),
        options=_build_mineru_options(cli_args),
    )
    prompts = _resolve_prompt_inputs(cli_args, prompt_extractor=prompt_extractor)
    enable_status_ui = _bool_from_text(str(cli_args.status_ui), default=True)
    execution_config = ExecutionConfig(
        hdl_target=str(cli_args.hdl_target).strip(),
        max_iterations=max_iterations,
        syntax_check=_bool_from_text(str(cli_args.enable_verilator_syntax_check), default=True),
        simulation=_bool_from_text(str(cli_args.enable_verilator_simulation), default=True),
        workflow_file=(os.getenv("SPINALHDL_WORKFLOW_FILE", "").strip() or None),
        agent_name=os.getenv("HDL_AGENT_NAME", "HDLAgent"),
        enable_status_ui=enable_status_ui,
    ).normalized()

    execute_prompts(
        prompts,
        max_iterations=max_iterations,
        base_output_dir=Path("output"),
        hdl_target=execution_config.hdl_target,
        verilator_syntax=execution_config.syntax_check,
        verilator_simulation=execution_config.simulation,
        enable_status_ui=enable_status_ui,
        execution_config=execution_config,
    )
    return None


def run_with_prompt(
    prompt: str,
    *,
    label: str = "manual_01",
    output_dir: Path | None = None,
    max_iterations: int | None = None,
    execution_config: ExecutionConfig | None = None,
    status_callback: Callable[[str, dict[str, Any]], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    enable_status_ui: bool = False,
) -> dict[str, Any]:
    run_config = (
        execution_config.normalized()
        if execution_config is not None
        else ExecutionConfig(
            hdl_target=os.getenv("HDL_TARGET", "spinalhdl"),
            max_iterations=_resolve_iterations(max_iterations),
            syntax_check=_bool_from_text(os.getenv("ENABLE_VERILATOR_SYNTAX_CHECK", "1"), default=True),
            simulation=_bool_from_text(os.getenv("ENABLE_VERILATOR_SIMULATION", "1"), default=True),
            workflow_file=(os.getenv("SPINALHDL_WORKFLOW_FILE", "").strip() or None),
            agent_name=os.getenv("HDL_AGENT_NAME", "HDLAgent"),
            enable_status_ui=enable_status_ui,
        ).normalized()
    )
    summary = execute_prompts(
        [(label, prompt)],
        max_iterations=run_config.max_iterations,
        base_output_dir=output_dir or (Path("output") / "run_manual"),
        hdl_target=run_config.hdl_target,
        verilator_syntax=run_config.syntax_check,
        verilator_simulation=run_config.simulation,
        enable_status_ui=enable_status_ui,
        execution_config=run_config,
        status_callback=status_callback,
        should_stop=should_stop,
    )
    if not summary:
        return {
            "success": False,
            "stopped": True,
            "iterations": 0,
            "run_id": "",
            "output_dir": str(output_dir or (Path("output") / "run_manual")),
            "agent_name": run_config.agent_name,
            "hdl_target": run_config.hdl_target,
            "prompt": prompt,
            "module_name": "GeneratedTop",
            "topics": [],
            "source_code": "",
            "spinalhdl_code": "",
            "verilog_code": "",
            "testbench_code": "",
            "feedback": "Run stopped before prompt execution began.",
            "simulation_output": "",
            "records": [],
        }
    return summary[0]["result"]


def train() -> None:
    """Compatibility entry point expected by CrewAI scaffold."""
    run()
    return None


def replay() -> None:
    """Compatibility entry point expected by CrewAI scaffold."""
    run()
    return None


def test() -> None:
    """Compatibility entry point expected by CrewAI scaffold."""
    run()
    return None


def run_with_trigger() -> None:
    """Compatibility entry point expected by CrewAI scaffold."""
    run()
    return None


if __name__ == "__main__":
    run()
