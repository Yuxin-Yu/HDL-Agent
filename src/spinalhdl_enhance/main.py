#!/usr/bin/env python
"""Entry points for the SpinalHDL enhancement framework."""

from __future__ import annotations

import argparse
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Iterable

from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.prompt_entry import DOCUMENT_SUFFIXES, MinerUPromptExtractor, MinerUPromptOptions
from spinalhdl_enhance.services.full_pipeline_service import FullPipelineRequest, FullPipelineService
from spinalhdl_enhance.status_view import RunStatusBoard


DEFAULT_PROMPT = "Implement an 8-bit counter with asynchronous reset in SpinalHDL"
SUPPORTED_PROMPT_TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".mdx", ".prompt", ".json"}


def _slugify(text: str, fallback: str = "prompt") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip()).strip("_")
    return slug[:80] or fallback


def _strip_path_quotes(path_text: str) -> str:
    return (path_text or "").strip().strip('"').strip("'")


def _windows_path_to_wsl(path_text: str) -> Path | None:
    cleaned = _strip_path_quotes(path_text)
    if not re.match(r"^[a-zA-Z]:[\\/]", cleaned):
        return None
    win_path = PureWindowsPath(cleaned)
    drive = win_path.drive.rstrip(":").lower()
    if not drive:
        return None
    return Path("/mnt") / drive / Path(*win_path.parts[1:])


def _resolve_existing_prompt_path(path_text: str) -> Path | None:
    cleaned = _strip_path_quotes(path_text)
    # Paths longer than 4096 chars exceed typical filesystem limits (PATH_MAX).
    # Skip resolution to avoid unnecessary stat calls on prompt text that was
    # already materialized from a file.
    if not cleaned or len(cleaned) > 4096:
        return None
    candidates = [Path(cleaned).expanduser()]
    wsl_path = _windows_path_to_wsl(cleaned)
    if wsl_path is not None:
        candidates.append(wsl_path)

    for candidate in candidates:
        try:
            if candidate.exists():
                return candidate.resolve()
        except OSError:
            continue
    return None


@contextmanager
def _temporary_env(patch: dict[str, str]):
    previous = {key: os.environ.get(key) for key in patch}
    try:
        for key, value in patch.items():
            os.environ[key] = value
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _multi_task_env_patch() -> dict[str, str]:
    from spinalhdl_enhance.services.multi_task_service import multi_task_env_patch

    return multi_task_env_patch()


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


def _clip_report_text(text: str, max_chars: int = 2000) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}\n\n[... clipped, original length: {len(text)} chars ...]"


def _join_subtask_field(
    multi_task_results: list[dict[str, Any]],
    field_name: str,
    *,
    language: str = "",
) -> str:
    sections: list[str] = []
    for res in multi_task_results:
        result = res.get("result") or {}
        if not isinstance(result, dict):
            continue
        value = str(result.get(field_name, "") or "")
        if not value:
            continue
        index = int(res.get("subtask_index", 0) or 0)
        prompt = str(res.get("prompt", "") or "").splitlines()[0][:120]
        header = (
            f"// ===== Subtask {index}: {prompt} ====="
            if language in {"verilog", "scala"}
            else f"===== Subtask {index}: {prompt} ====="
        )
        sections.append(f"{header}\n{value}")
    return "\n\n".join(sections)


def _build_multi_task_result(
    *,
    prompt: str,
    run_dir: Path,
    report_path: Path,
    execution_config: ExecutionConfig,
    all_success: bool,
    total_iterations: int,
    multi_task_results: list[dict[str, Any]],
    overall_time: float,
) -> dict[str, Any]:
    task_count = len(multi_task_results)
    success_count = sum(1 for res in multi_task_results if bool(res.get("success")))
    failed = [res for res in multi_task_results if not bool(res.get("success"))]
    feedback_lines = [
        f"Multi-task run completed: {success_count}/{task_count} subtasks succeeded.",
        f"Overall execution time: {overall_time:.2f} seconds.",
        f"Summary report: {report_path}",
    ]
    for res in failed:
        reason = res.get("error")
        if not reason and isinstance(res.get("result"), dict):
            reason = (res["result"].get("feedback") or "Subtask failed")
        feedback_lines.append(f"Subtask {res.get('subtask_index')} failed: {reason}")

    source_code = _join_subtask_field(
        multi_task_results,
        "source_code",
        language="verilog" if execution_config.hdl_target == "verilog" else "scala",
    )
    return {
        "success": all_success,
        "stopped": False,
        "iterations": total_iterations,
        "run_id": "",
        "output_dir": str(run_dir),
        "agent_name": execution_config.agent_name,
        "hdl_target": execution_config.hdl_target,
        "prompt": prompt,
        "module_name": "multi_task",
        "topics": [],
        "source_code": source_code,
        "spinalhdl_code": source_code if execution_config.hdl_target in {"spinalhdl", "chisel"} else "",
        "verilog_code": _join_subtask_field(multi_task_results, "verilog_code", language="verilog"),
        "testbench_code": _join_subtask_field(multi_task_results, "testbench_code", language="verilog"),
        "feedback": "\n".join(feedback_lines),
        "simulation_output": _join_subtask_field(multi_task_results, "simulation_output"),
        "records": [],
        "is_multi_task": True,
        "task_count": task_count,
        "subtask_results": multi_task_results,
    }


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
    if file_path.suffix.lower() in {".md", ".markdown", ".mdx"}:
        return [raw]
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


def _build_mineru_options_from_env() -> MinerUPromptOptions:
    return MinerUPromptOptions(
        backend=os.getenv("SPINAL_PROMPT_MINERU_BACKEND", "pipeline").strip() or "pipeline",
        method=os.getenv("SPINAL_PROMPT_MINERU_METHOD", "auto").strip() or "auto",
        language=os.getenv("SPINAL_PROMPT_MINERU_LANG", "ch").strip() or "ch",
        max_chars=max(1000, _int_from_env("SPINAL_PROMPT_MAX_CHARS", 12000)),
    )


def _load_prompts_from_path(
    path_text: str,
    prompt_extractor: MinerUPromptExtractor,
) -> list[tuple[str, str]]:
    path = _resolve_existing_prompt_path(path_text)
    if path is None:
        raise FileNotFoundError(f"Prompt path does not exist: {_strip_path_quotes(path_text)}")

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


def _resolve_prompt_argument_for_run(
    prompt: str,
    *,
    label: str,
    output_root: Path,
) -> list[tuple[str, str]]:
    path = _resolve_existing_prompt_path(prompt)
    if path is None:
        return [(label, prompt)]

    prompt_extractor = MinerUPromptExtractor(
        output_root=output_root,
        options=_build_mineru_options_from_env(),
    )
    prompts = _load_prompts_from_path(str(path), prompt_extractor=prompt_extractor)
    if prompts:
        return prompts
    raise ValueError(f"Prompt path produced no prompt text: {path}")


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
        if len(cli_args.inline_prompt) == 1 and _resolve_existing_prompt_path(cli_args.inline_prompt[0]) is not None:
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

            from spinalhdl_enhance.services.multi_task_service import analyze_and_split_tasks, build_subtask_prompt
            import traceback
            import time
            import dataclasses

            try:
                subtasks = analyze_and_split_tasks(prompt)
            except Exception as e:
                print(f"Task division failed: {e}. Fallback to original prompt.")
                subtasks = [prompt]

            if len(subtasks) <= 1:
                # Single task, original flow
                response = pipeline_service.run(
                    FullPipelineRequest(
                        prompt=subtasks[0] if subtasks else prompt,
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
            else:
                # Multiple tasks
                print(f"Detected {len(subtasks)} tasks. Starting multi-task processing.")
                multi_task_results = []
                
                run_dir.mkdir(parents=True, exist_ok=True)
                if status_callback is not None:
                    status_callback(
                        "run_start",
                        {"run_id": f"multi_task_{index:02d}", "output_dir": str(run_dir)},
                    )
                    status_callback(
                        "step",
                        {
                            "step": f"Executing multi-task plan ({len(subtasks)} subtasks)",
                            "agent": "orchestrator",
                        },
                    )
                start_time = time.time()
                
                for i, subtask in enumerate(subtasks, start=1):
                    if should_stop is not None and should_stop():
                        break

                    subtask_dir = run_dir / f"subtask_{i}"
                    subtask_dir.mkdir(parents=True, exist_ok=True)

                    # Build enriched prompt with context from the original document
                    subtask_prompt = build_subtask_prompt(prompt, subtask)
                    print(f"  -> [Subtask {i}/{len(subtasks)}] {subtask}")
                    if status_callback is not None:
                        status_callback(
                            "step",
                            {
                                "step": f"Running subtask {i}/{len(subtasks)}",
                                "agent": "orchestrator",
                                "subtask_index": i,
                                "subtask_count": len(subtasks),
                            },
                        )

                    subtask_start = time.time()
                    try:
                        subtask_config = run_config
                        if subtask_config.max_iterations > 3:
                            subtask_config = dataclasses.replace(run_config, max_iterations=3)

                        with _temporary_env(_multi_task_env_patch()):
                            response = pipeline_service.run(
                                FullPipelineRequest(
                                    prompt=subtask_prompt,
                                    output_dir=subtask_dir,
                                    execution_config=subtask_config,
                                ),
                                status_callback=_build_status_callback(status_board, status_callback),
                                should_stop=should_stop,
                            )
                        result = response.result
                        _write_report(subtask, result, subtask_dir)
                        
                        subtask_time = time.time() - subtask_start
                        
                        multi_task_results.append({
                            "subtask_index": i,
                            "prompt": subtask,
                            "success": result.get("success"),
                            "iterations": result.get("iterations"),
                            "time_seconds": subtask_time,
                            "output_dir": str(subtask_dir),
                            "result": result,
                            "error": None
                        })
                    except Exception as e:
                        subtask_time = time.time() - subtask_start
                        print(f"Subtask {i} failed with exception: {e}")
                        traceback.print_exc()
                        multi_task_results.append({
                            "subtask_index": i,
                            "prompt": subtask,
                            "success": False,
                            "iterations": 0,
                            "time_seconds": subtask_time,
                            "output_dir": str(subtask_dir),
                            "result": None,
                            "error": str(e)
                        })
                
                overall_time = time.time() - start_time
                
                # Generate summary report
                report_path = run_dir / "multi_task_summary_report.md"
                report_lines = [
                    f"# Multi-Task Execution Summary Report",
                    f"- **Original Prompt Preview**: {_clip_report_text(prompt)}",
                    f"- **Original Prompt Length**: {len(prompt)} chars",
                    f"- **Total Tasks**: {len(subtasks)}",
                    f"- **Overall Execution Time**: {overall_time:.2f} seconds",
                    f"- **Output Directory**: {run_dir}",
                    ""
                ]
                
                all_success = True
                total_iterations = 0
                
                for res in multi_task_results:
                    i = res['subtask_index']
                    report_lines.append(f"## Subtask {i}")
                    report_lines.append(f"- **Goal**: {_clip_report_text(str(res['prompt']), 1200)}")
                    report_lines.append(f"- **Status**: {'Success' if res['success'] else 'Failed'}")
                    report_lines.append(f"- **Execution Time**: {res['time_seconds']:.2f} seconds")
                    
                    if res['error']:
                        report_lines.append(f"- **Error**: {res['error']}")
                        all_success = False
                    else:
                        r = res['result']
                        report_lines.append(f"- **Iterations**: {r.get('iterations')}")
                        total_iterations += int(r.get('iterations', 0))
                        if not res['success']:
                            all_success = False
                            if int(r.get('iterations', 0)) >= 3:
                                report_lines.append(f"- **Termination Reason**: Exceeded maximum iterations (3).")
                            else:
                                report_lines.append(f"- **Feedback**: {r.get('feedback', 'Unknown error')}")
                        
                        report_lines.append(f"- **Module Name**: {r.get('module_name')}")
                        report_lines.append(f"- **HDL Target**: {r.get('hdl_target')}")
                        report_lines.append(f"- **Source Code Length**: {len(r.get('source_code') or r.get('spinalhdl_code', ''))} chars")
                    report_lines.append("")
                
                report_path.write_text("\n".join(report_lines), encoding="utf-8")
                print(f"Multi-task summary report saved to: {report_path}")
                if status_callback is not None:
                    status_callback(
                        "run_start",
                        {"run_id": f"multi_task_{index:02d}", "output_dir": str(run_dir)},
                    )
                    status_callback(
                        "step",
                        {"step": "Multi-task summary ready", "agent": "orchestrator"},
                    )
                aggregate_result = _build_multi_task_result(
                    prompt=prompt,
                    run_dir=run_dir,
                    report_path=report_path,
                    execution_config=run_config,
                    all_success=all_success,
                    total_iterations=total_iterations,
                    multi_task_results=multi_task_results,
                    overall_time=overall_time,
                )
                (run_dir / "pipeline_result.json").write_text(
                    json.dumps(aggregate_result, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                
                status_board.mark_prompt_done(
                    success=all_success,
                    iterations=total_iterations,
                )
                
                summary.append(
                    {
                        "label": label,
                        "prompt": prompt,
                        "success": all_success,
                        "iterations": total_iterations,
                        "run_dir": str(run_dir),
                        "report_path": str(report_path),
                        "result": aggregate_result,
                        "multi_task_results": multi_task_results,
                    }
                )
                batch_summary.append(
                    {
                        "label": label,
                        "success": all_success,
                        "iterations": total_iterations,
                        "run_dir": str(run_dir),
                        "is_multi_task": True,
                        "task_count": len(subtasks)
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
    base_output_dir = output_dir or (Path("output") / "run_manual")
    prompts = _resolve_prompt_argument_for_run(
        prompt,
        label=label,
        output_root=base_output_dir,
    )
    summary = execute_prompts(
        prompts,
        max_iterations=run_config.max_iterations,
        base_output_dir=base_output_dir,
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
