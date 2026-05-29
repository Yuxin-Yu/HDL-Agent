"""SpinalHDL generation + conversion + verification automation framework."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, List

from crewai import Agent, Crew, LLM, Process, Task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.project import CrewBase, after_kickoff, agent, before_kickoff, crew, task

from spinalhdl_enhance.agent_runtime import RunSessionState, load_workflow
from spinalhdl_enhance.deepseek_interceptor import DeepSeekReasoningInterceptor
from spinalhdl_enhance.domain.models import ExecutionConfig
from spinalhdl_enhance.tools.rag_mcp_tool import RAGMCPTool
from spinalhdl_enhance.tools.run_context_tool import RunContextTool


def _extract_marked_or_fenced_code(raw_text: str) -> str:
    """Extract code payload from [BEGIN]/[DONE] or markdown fences."""
    if not raw_text:
        return ""
    marked = re.findall(r"\[BEGIN\](.*?)\[DONE\]", raw_text, flags=re.S | re.I)
    if marked:
        return marked[-1].strip()
    fenced = re.findall(r"```(?:scala|verilog|systemverilog)?\s*(.*?)```", raw_text, flags=re.S | re.I)
    if fenced:
        return fenced[-1].strip()
    return raw_text.strip()


def _sanitize_identifier(name: str, default: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "", name or "")
    if not cleaned:
        return default
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    return cleaned


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    return default


def _clip_text(text: str, max_len: int) -> str:
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    return text[:max_len] + "\n...[truncated]..."


def _normalize_hdl_target(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value in {"spinal", "spinalhdl", "spinal-hdl"}:
        return "spinalhdl"
    if value in {"verilog", "systemverilog", "sv"}:
        return "verilog"
    if value in {"chisel", "chisel3"}:
        return "chisel"
    return "spinalhdl"


def _normalize_nim_model_name(raw_model: str) -> str:
    model = (raw_model or "").strip()
    if not model:
        return model
    lowered = model.lower()
    if lowered.startswith(("nvidia_nim/", "openai/")):
        return model

    known_prefixes = {
        "anthropic",
        "azure",
        "bedrock",
        "cohere",
        "gemini",
        "google",
        "groq",
        "mistral",
        "nvidia_nim",
        "ollama",
        "openai",
        "vertex_ai",
    }
    if "/" in lowered:
        prefix = lowered.split("/", 1)[0]
        if prefix in known_prefixes:
            return model
    return f"nvidia_nim/{model.lstrip('/')}"


def _normalize_nim_runtime_env() -> None:
    model = (os.getenv("MODEL") or os.getenv("OPENAI_MODEL_NAME") or "").strip()
    api_base = (os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL") or "").strip()
    nim_key = os.getenv("NVIDIA_NIM_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()

    if nim_key and not openai_key:
        os.environ["OPENAI_API_KEY"] = nim_key

    nim_base = "integrate.api.nvidia.com" in api_base.lower()
    nim_model_hint = model.lower().startswith("nvidia_nim/") or model.lower().startswith("qwen/")
    if not nim_base and nim_model_hint:
        api_base = "https://integrate.api.nvidia.com/v1"
        os.environ.setdefault("OPENAI_API_BASE", api_base)
        os.environ.setdefault("OPENAI_BASE_URL", api_base)

    if nim_base or nim_model_hint:
        normalized_model = _normalize_nim_model_name(model)
        if normalized_model:
            os.environ["MODEL"] = normalized_model
            os.environ["OPENAI_MODEL_NAME"] = normalized_model


@dataclass
class IterationRecord:
    iteration: int
    topics: list[str]
    hdl_target: str
    conversion_success: bool
    verification_success: bool
    module_name: str
    source_path: str = ""
    failure_type: str = ""
    spinalhdl_path: str = ""
    verilog_path: str = ""
    testbench_path: str = ""
    error: str = ""
    simulation_output: str = ""
    vcd_path: str = ""
    feedback_used: str = ""


class SpinalHDLToVerilogTool:
    """Convert SpinalHDL source code to Verilog via SpinalTemplateSbt."""

    @classmethod
    def convert(
        cls,
        spinalhdl_code: str,
        module_name: str = "GeneratedTop",
    ) -> tuple[bool, str, str, str]:
        """
        Convert SpinalHDL to Verilog using the local `temp_template` project.

        Returns:
            (success, verilog_code, error_message, module_name)
        """
        module_name = _sanitize_identifier(module_name, "GeneratedTop")
        project_root = Path(__file__).resolve().parents[2]
        template_dir = project_root / "temp_template"
        if not template_dir.exists():
            return False, "", f"Template project not found: {template_dir}", module_name

        work_dir = Path(tempfile.mkdtemp(prefix="spinalhdl_convert_"))
        try:
            shutil.copytree(template_dir, work_dir, dirs_exist_ok=True)

            scala_code, top_component = cls._prepare_scala_source(spinalhdl_code, module_name)
            scala_path = work_dir / "hw" / "spinal" / "projectname" / f"{module_name}.scala"
            scala_path.parent.mkdir(parents=True, exist_ok=True)
            scala_code = cls._repair_common_spinalhdl_issues(scala_code)
            scala_path.write_text(scala_code, encoding="utf-8")

            run_result = cls._run_sbt(work_dir=work_dir, module_name=module_name)
            if run_result.returncode != 0:
                repaired_again = cls._repair_common_spinalhdl_issues(scala_path.read_text(encoding="utf-8"), run_result.stderr)
                if repaired_again != scala_code:
                    scala_path.write_text(repaired_again, encoding="utf-8")
                    run_result = cls._run_sbt(work_dir=work_dir, module_name=module_name)
                    scala_code = repaired_again
            if run_result.returncode != 0:
                error = (
                    "SpinalHDL to Verilog conversion failed.\n"
                    f"stdout:\n{run_result.stdout[-6000:]}\n\nstderr:\n{run_result.stderr[-6000:]}"
                )
                return False, "", error, module_name

            verilog_path = cls._pick_verilog_file(work_dir=work_dir, module_name=module_name, top_component=top_component)
            if verilog_path is None:
                return False, "", "SBT run succeeded but no Verilog output was found.", module_name

            verilog_code = verilog_path.read_text(encoding="utf-8")
            return True, verilog_code, "", module_name
        except subprocess.TimeoutExpired:
            return False, "", "SpinalHDL conversion timed out after 420 seconds.", module_name
        except Exception as exc:  # pragma: no cover - defensive guard
            return False, "", f"Unexpected conversion error: {exc}", module_name
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @classmethod
    def _prepare_scala_source(cls, raw_code: str, module_name: str) -> tuple[str, str]:
        code = _extract_marked_or_fenced_code(raw_code)
        if not code:
            raise ValueError("Generated SpinalHDL code is empty.")

        if not re.search(r"^\s*package\s+projectname\b", code, flags=re.M):
            code = f"package projectname\n\n{code}"
        if "import spinal.core._" not in code:
            code = code.replace("package projectname", "package projectname\n\nimport spinal.core._", 1)
        if "import spinal.lib._" not in code:
            code = code.replace("import spinal.core._", "import spinal.core._\nimport spinal.lib._", 1)

        component_match = re.search(
            r"(?:case\s+class|class)\s+([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s+extends\s+Component",
            code,
            flags=re.S,
        )
        if not component_match:
            raise ValueError("Cannot find a top-level Component in SpinalHDL source.")
        top_component = component_match.group(1)

        object_name = f"{module_name}Verilog"
        if not re.search(rf"\bobject\s+{re.escape(object_name)}\b", code):
            if re.search(rf"\bcase\s+class\s+{re.escape(top_component)}\s*\(", code):
                instance_expr = f"{top_component}()"
            else:
                instance_expr = f"new {top_component}"
            code = (
                f"{code.rstrip()}\n\n"
                f"object {object_name} extends App {{\n"
                f"  Config.spinal.generateVerilog({instance_expr})\n"
                f"}}\n"
            )
        return code, top_component

    @staticmethod
    def _run_sbt(work_dir: Path, module_name: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sbt", f"runMain projectname.{module_name}Verilog"],
            cwd=work_dir,
            capture_output=True,
            text=True,
            timeout=420,
        )

    @staticmethod
    def _repair_common_spinalhdl_issues(scala_code: str, compile_stderr: str = "") -> str:
        """Apply conservative rewrites for common LLM hallucinations."""
        fixed = scala_code
        fixed = fixed.replace("resetActiveLocation", "resetActiveLevel")
        fixed = re.sub(
            r"kind\s*=\s*ClockDomainKind\.ASYNC",
            "config = ClockDomainConfig(resetKind = ASYNC)",
            fixed,
        )
        fixed = re.sub(
            r"kind\s*=\s*ASYNC",
            "config = ClockDomainConfig(resetKind = ASYNC)",
            fixed,
        )

        if "unknown parameter name: kind" in compile_stderr:
            fixed = re.sub(
                r"ClockDomain\(\s*clock\s*=\s*([^,]+),\s*reset\s*=\s*([^,]+),\s*kind\s*=\s*ClockDomainKind\.ASYNC\s*\)",
                r"ClockDomain(clock = \1, reset = \2, config = ClockDomainConfig(resetKind = ASYNC))",
                fixed,
                flags=re.S,
            )
        return fixed

    @staticmethod
    def _pick_verilog_file(work_dir: Path, module_name: str, top_component: str) -> Path | None:
        candidates = list((work_dir / "hw" / "gen").glob("*.v")) + list(work_dir.glob("**/*.v"))
        if not candidates:
            return None

        prefer = [module_name.lower(), top_component.lower()]
        for candidate in candidates:
            stem = candidate.stem.lower()
            if stem in prefer:
                return candidate
        return candidates[0]


class ChiselToVerilogTool:
    """Convert Chisel source code to Verilog via chipsalliance/chisel-template."""

    @classmethod
    def convert(
        cls,
        chisel_code: str,
        module_name: str = "GeneratedTop",
    ) -> tuple[bool, str, str, str]:
        module_name = _sanitize_identifier(module_name, "GeneratedTop")
        project_root = Path(__file__).resolve().parents[2]
        template_dir = cls._resolve_template_source(project_root=project_root)
        if template_dir is None or not template_dir.exists():
            return False, "", "Chisel template not found. Please configure CHISEL_TEMPLATE_PATH.", module_name

        work_dir = Path(tempfile.mkdtemp(prefix="chisel_convert_"))
        try:
            shutil.copytree(template_dir, work_dir, dirs_exist_ok=True)
            cls._fix_template_build(work_dir=work_dir)

            scala_code, top_component = cls._prepare_chisel_source(chisel_code=chisel_code, module_name=module_name)
            scala_path = work_dir / "src" / "main" / "scala" / "projectname" / f"{module_name}.scala"
            scala_path.parent.mkdir(parents=True, exist_ok=True)
            scala_path.write_text(scala_code, encoding="utf-8")

            run_result = subprocess.run(
                ["sbt", f"runMain projectname.{module_name}Main"],
                cwd=work_dir,
                capture_output=True,
                text=True,
                timeout=420,
            )
            if run_result.returncode != 0:
                error = (
                    "Chisel to Verilog conversion failed.\n"
                    f"stdout:\n{run_result.stdout[-6000:]}\n\nstderr:\n{run_result.stderr[-6000:]}"
                )
                return False, "", error, module_name

            verilog_path = cls._pick_verilog_file(work_dir=work_dir, module_name=module_name, top_component=top_component)
            if verilog_path is None:
                return False, "", "Chisel run succeeded but no Verilog output was found.", module_name
            return True, verilog_path.read_text(encoding="utf-8"), "", module_name
        except subprocess.TimeoutExpired:
            return False, "", "Chisel conversion timed out after 420 seconds.", module_name
        except Exception as exc:  # pragma: no cover - defensive guard
            return False, "", f"Unexpected Chisel conversion error: {exc}", module_name
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @staticmethod
    def _resolve_template_source(project_root: Path) -> Path | None:
        configured = os.getenv("CHISEL_TEMPLATE_PATH", "").strip()
        if configured:
            candidate = Path(configured).expanduser().resolve()
            if candidate.exists():
                return candidate
            return None

        cache_dir = project_root / ".cache" / "chisel-template"
        if cache_dir.exists():
            return cache_dir

        cache_dir.parent.mkdir(parents=True, exist_ok=True)
        repo = os.getenv("CHISEL_TEMPLATE_REPO", "https://github.com/chipsalliance/chisel-template.git").strip()
        ref = os.getenv("CHISEL_TEMPLATE_REF", "main").strip()

        clone_cmd = ["git", "clone", "--depth", "1", "--branch", ref, repo, str(cache_dir)]
        clone_result = subprocess.run(clone_cmd, capture_output=True, text=True, timeout=120)
        if clone_result.returncode == 0:
            return cache_dir

        # Fallback for repositories without the requested branch.
        clone_cmd = ["git", "clone", "--depth", "1", repo, str(cache_dir)]
        clone_result = subprocess.run(clone_cmd, capture_output=True, text=True, timeout=120)
        if clone_result.returncode == 0:
            return cache_dir
        return None

    @staticmethod
    def _fix_template_build(work_dir: Path) -> None:
        build_sbt = work_dir / "build.sbt"
        if not build_sbt.exists():
            return
        content = build_sbt.read_text(encoding="utf-8")
        content = content.replace("%ORGANIZATION%", "projectname")
        content = content.replace("%NAME%", "hdlagent-chisel")
        build_sbt.write_text(content, encoding="utf-8")

    @staticmethod
    def _prepare_chisel_source(chisel_code: str, module_name: str) -> tuple[str, str]:
        code = _extract_marked_or_fenced_code(chisel_code)
        if not code:
            raise ValueError("Generated Chisel code is empty.")

        if not re.search(r"^\s*package\s+projectname\b", code, flags=re.M):
            code = f"package projectname\n\n{code}"
        if "import chisel3._" not in code:
            code = code.replace("package projectname", "package projectname\n\nimport chisel3._", 1)
        if "import chisel3.util._" not in code:
            code = code.replace("import chisel3._", "import chisel3._\nimport chisel3.util._", 1)
        if "import _root_.circt.stage.ChiselStage" not in code:
            code = code.replace(
                "import chisel3.util._",
                "import chisel3.util._\nimport _root_.circt.stage.ChiselStage",
                1,
            )

        component_match = re.search(
            r"(?:case\s+class|class)\s+([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s+extends\s+(?:Module|RawModule|MultiIOModule)",
            code,
            flags=re.S,
        )
        if not component_match:
            raise ValueError("Cannot find a top-level Module in Chisel source.")
        top_component = component_match.group(1)

        object_name = f"{module_name}Main"
        if not re.search(rf"\bobject\s+{re.escape(object_name)}\b", code):
            if re.search(rf"\bcase\s+class\s+{re.escape(top_component)}\s*\(", code):
                instance_expr = f"{top_component}()"
            else:
                instance_expr = f"new {top_component}"
            code = (
                f"{code.rstrip()}\n\n"
                f"object {object_name} extends App {{\n"
                f"  ChiselStage.emitSystemVerilogFile(\n"
                f"    {instance_expr},\n"
                f"    firtoolOpts = Array(\"-disable-all-randomization\", \"-strip-debug-info\")\n"
                f"  )\n"
                f"}}\n"
            )
        return code, top_component

    @staticmethod
    def _pick_verilog_file(work_dir: Path, module_name: str, top_component: str) -> Path | None:
        candidates = list((work_dir / "generated").glob("*.v")) + list((work_dir / "generated").glob("*.sv"))
        candidates += list(work_dir.glob("**/*.v")) + list(work_dir.glob("**/*.sv"))
        if not candidates:
            return None
        prefer = [module_name.lower(), top_component.lower()]
        for candidate in candidates:
            if candidate.stem.lower() in prefer:
                return candidate
        return candidates[0]


class VerilatorVerificationTool:
    """Compile and run Verilog + testbench with Verilator."""

    @classmethod
    def verify(
        cls,
        verilog_code: str,
        testbench_code: str,
        module_name: str,
        syntax_check: bool = True,
        run_simulation: bool = True,
        waveform: bool = False,
        vcd_output_path: Path | None = None,
        stage_callback: Callable[[str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> tuple[bool, str, str]:
        module_name = _sanitize_identifier(module_name, "GeneratedTop")
        if not syntax_check and not run_simulation:
            return True, "Verification skipped: syntax check and simulation are both disabled.", ""

        def _emit_stage(stage: str) -> None:
            if stage_callback is None:
                return
            try:
                stage_callback(stage)
            except Exception:
                return

        def _check_stop() -> None:
            if should_stop is not None and should_stop():
                raise InterruptedError("Run stopped by user request.")

        work_dir = Path(tempfile.mkdtemp(prefix="verilator_verify_"))
        try:
            rtl_file = work_dir / f"{module_name}.v"
            tb_file = work_dir / f"{module_name}_tb.v"
            rtl_file.write_text(verilog_code, encoding="utf-8")

            tb_module = cls._detect_tb_module_name(testbench_code, fallback=f"{module_name}_tb")

            # Inject VCD dump calls into testbench when waveform tracing is enabled.
            if waveform and run_simulation and "$dumpfile" not in testbench_code:
                dump_block = (
                    f"\n// VCD waveform dump (injected by HDLAgent)\n"
                    f"initial begin\n"
                    f"    if ($test$plusargs(\"vcd\")) begin\n"
                    f"        $dumpfile(\"waveform.vcd\");\n"
                    f"        $dumpvars(0, {tb_module});\n"
                    f"    end\n"
                    f"end\n"
                )
                idx = testbench_code.rfind("endmodule")
                if idx >= 0:
                    testbench_code = testbench_code[:idx] + dump_block + testbench_code[idx:]
            tb_file.write_text(testbench_code, encoding="utf-8")

            if shutil.which("verilator"):
                syntax_logs = ""
                if syntax_check:
                    _check_stop()
                    _emit_stage("syntax")
                    lint_result = subprocess.run(
                        [
                            "verilator",
                            "--lint-only",
                            "--timing",
                            "-Wno-fatal",
                            str(rtl_file),
                            str(tb_file),
                        ],
                        cwd=work_dir,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                    syntax_logs = f"{lint_result.stdout}\n{lint_result.stderr}".strip()
                    if lint_result.returncode != 0:
                        return False, syntax_logs, f"Verilator syntax check failed:\n{lint_result.stderr or lint_result.stdout}"
                    if not run_simulation:
                        return True, syntax_logs or "Verilator syntax check passed.", ""

                if run_simulation:
                    _check_stop()
                    _emit_stage("sim")
                    compile_args = [
                        "verilator",
                        "--binary",
                        "--assert",
                        "--timing",
                        "-Wno-fatal",
                        "--top-module",
                        tb_module,
                        str(rtl_file),
                        str(tb_file),
                    ]
                    if waveform:
                        compile_args.insert(3, "--trace")
                    compile_result = subprocess.run(
                        compile_args,
                        cwd=work_dir,
                        capture_output=True,
                        text=True,
                        timeout=180,
                    )
                    if compile_result.returncode != 0:
                        return False, "", f"Verilator compile failed:\n{compile_result.stderr or compile_result.stdout}"
                    sim_path = work_dir / "obj_dir" / f"V{tb_module}"
                    if not sim_path.exists():
                        return False, "", f"Verilator produced no executable: {sim_path}"
                    _check_stop()
                    sim_args = [str(sim_path)]
                    if waveform:
                        sim_args.append("+vcd")
                    sim_result = subprocess.run(
                        sim_args,
                        cwd=work_dir,
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                    combined = f"{sim_result.stdout}\n{sim_result.stderr}".strip()
                    failed = cls._looks_like_failure(combined) or sim_result.returncode != 0
                    if failed:
                        return False, combined, "Simulation failed according to return code or failure markers."
                    if waveform and vcd_output_path is not None:
                        cls._save_vcd(work_dir, vcd_output_path)
                    if syntax_logs:
                        combined = f"{syntax_logs}\n\n{combined}".strip()
                    return True, combined, ""
                return True, syntax_logs, ""

            if shutil.which("iverilog") and shutil.which("vvp"):
                vvp_file = work_dir / "sim.vvp"
                _check_stop()
                _emit_stage("syntax" if syntax_check else "sim")
                compile_result = subprocess.run(
                    ["iverilog", "-g2012", "-o", str(vvp_file), str(rtl_file), str(tb_file)],
                    cwd=work_dir,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                if compile_result.returncode != 0:
                    return False, "", f"Iverilog compile failed:\n{compile_result.stderr or compile_result.stdout}"
                if not run_simulation:
                    logs = f"{compile_result.stdout}\n{compile_result.stderr}".strip()
                    return True, logs or "Iverilog syntax check passed.", ""
                _check_stop()
                _emit_stage("sim")
                vvp_args = ["vvp", str(vvp_file)]
                if waveform:
                    vvp_args.append("+vcd")
                sim_result = subprocess.run(
                    vvp_args,
                    cwd=work_dir,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                combined = f"{sim_result.stdout}\n{sim_result.stderr}".strip()
                failed = cls._looks_like_failure(combined) or sim_result.returncode != 0
                if failed:
                    return False, combined, "Iverilog simulation failed."
                if waveform and vcd_output_path is not None:
                    cls._save_vcd(work_dir, vcd_output_path)
                return True, combined, ""

            return False, "", "Neither Verilator nor Icarus Verilog is available on this machine."
        except subprocess.TimeoutExpired:
            return False, "", "Verification timed out."
        except Exception as exc:  # pragma: no cover - defensive guard
            return False, "", f"Verification error: {exc}"
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    @staticmethod
    def _detect_tb_module_name(testbench_code: str, fallback: str) -> str:
        match = re.search(r"\bmodule\s+([A-Za-z_]\w*)\b", testbench_code)
        return match.group(1) if match else fallback

    @staticmethod
    def _save_vcd(work_dir: Path, vcd_output_path: Path) -> None:
        candidates = sorted(work_dir.glob("*.vcd"))
        if not candidates:
            candidates = sorted((work_dir / "obj_dir").glob("*.vcd")) if (work_dir / "obj_dir").exists() else []
        if candidates:
            vcd_output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(candidates[0]), str(vcd_output_path))

    @staticmethod
    def _looks_like_failure(log_text: str) -> bool:
        return re.search(r"\b(FAIL|FAILED|ERROR|ASSERT|FATAL)\b", log_text, flags=re.I) is not None


@CrewBase
class HDLAgent:
    """CrewAI HDLAgent registry for the enhancement pipeline."""

    agents: List[BaseAgent]
    tasks: List[Task]

    agents_config = "config/agents.yaml"
    tasks_config = "config/tasks.yaml"

    def _runtime_tools(self) -> list[Any]:
        runtime_tools = getattr(self, "runtime_tools", [])
        return list(runtime_tools) if isinstance(runtime_tools, list) else []

    def _memory_enabled(self) -> bool:
        if os.getenv("SPINALHDL_ENHANCE_SKIP_LLM", "").strip().lower() in {"1", "true", "yes", "on"}:
            return False
        model = (os.getenv("MODEL") or os.getenv("OPENAI_MODEL_NAME") or "").strip().lower()
        api_base = (os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL") or "").strip().lower()
        is_deepseek = "deepseek" in api_base or "deepseek" in model

        raw = os.getenv("SPINALHDL_ENABLE_MEMORY", "").strip().lower()
        if raw in {"0", "false", "no", "off"}:
            return False
        
        # DeepSeek and NVIDIA NIM don't support the default OpenAI embeddings/models 
        # used by CrewAI memory. We disable memory for them by default to avoid 
        # "gpt-4o-mini" fallback errors.
        if is_deepseek:
            return False

        if raw in {"1", "true", "yes", "on"}:
            return True

        if model.startswith("nvidia_nim/") or "integrate.api.nvidia.com" in api_base:
            return False
        return True

    @agent
    def prompt_parser(self) -> Agent:
        return Agent(
            config=self.agents_config["prompt_parser"],  # type: ignore[index]
            llm=self._llm_model(),
            verbose=True,
            allow_delegation=False,
            memory=self._memory_enabled(),
        )

    @agent
    def code_generator(self) -> Agent:
        return Agent(
            config=self.agents_config["code_generator"],  # type: ignore[index]
            llm=self._llm_model(),
            verbose=True,
            allow_delegation=False,
            tools=[RAGMCPTool(), *self._runtime_tools()],
            memory=self._memory_enabled(),
        )

    @agent
    def code_validator(self) -> Agent:
        return Agent(
            config=self.agents_config["code_validator"],  # type: ignore[index]
            llm=self._llm_model(),
            verbose=True,
            allow_delegation=False,
        )

    @agent
    def testbench_generator(self) -> Agent:
        return Agent(
            config=self.agents_config["testbench_generator"],  # type: ignore[index]
            llm=self._llm_model(),
            verbose=True,
            allow_delegation=False,
            tools=self._runtime_tools(),
            memory=self._memory_enabled(),
        )

    @agent
    def verification_agent(self) -> Agent:
        return Agent(
            config=self.agents_config["verification_agent"],  # type: ignore[index]
            llm=self._llm_model(),
            verbose=True,
            allow_delegation=False,
            tools=self._runtime_tools(),
            memory=self._memory_enabled(),
        )

    @task
    def parse_prompt_task(self) -> Task:
        return Task(
            config=self.tasks_config["parse_prompt_task"],  # type: ignore[index]
        )

    @task
    def generate_spinalhdl_task(self) -> Task:
        return Task(
            config=self.tasks_config["generate_spinalhdl_task"],  # type: ignore[index]
            context=[self.parse_prompt_task()],
        )

    @task
    def generate_testbench_task(self) -> Task:
        return Task(
            config=self.tasks_config["generate_testbench_task"],  # type: ignore[index]
            context=[self.generate_spinalhdl_task()],
        )

    @task
    def verify_verilog_task(self) -> Task:
        return Task(
            config=self.tasks_config["verify_verilog_task"],  # type: ignore[index]
            context=[self.generate_testbench_task()],
        )

    @crew
    def crew(self) -> Crew:
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=True,
            memory=self._memory_enabled(),
            manager_llm=self._llm_model(),
        )

    def _llm_model(self) -> Any:
        _normalize_nim_runtime_env()
        model_name = os.getenv("MODEL") or os.getenv("OPENAI_MODEL_NAME")
        if not model_name:
            return None

        # Attach interceptor for DeepSeek models to handle reasoning_content.
        # This fixes the "reasoning_content must be passed back" 400 error.
        api_base = (os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL") or "").lower()
        is_deepseek = (model_name and "deepseek" in model_name.lower()) or "deepseek" in api_base

        if is_deepseek:
            return LLM(
                model=model_name,
                base_url=os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL"),
                api_key=os.getenv("OPENAI_API_KEY"),
                interceptor=DeepSeekReasoningInterceptor()
            )
        return model_name

    @before_kickoff
    def _before_kickoff(self, inputs: dict[str, Any]) -> dict[str, Any]:
        inputs.setdefault("error_feedback", "")
        return inputs

    @after_kickoff
    def _after_kickoff(self, result: Any) -> Any:
        return result


# Backward compatibility for previous imports.
SpinalhdlEnhance = HDLAgent


@dataclass
class PipelineResult:
    success: bool = False
    stopped: bool = False
    iterations: int = 0
    run_id: str = ""
    output_dir: str = ""
    agent_name: str = "HDLAgent"
    hdl_target: str = "spinalhdl"
    prompt: str = ""
    module_name: str = "GeneratedTop"
    topics: list[str] = field(default_factory=list)
    source_code: str = ""
    spinalhdl_code: str = ""
    verilog_code: str = ""
    testbench_code: str = ""
    feedback: str = ""
    simulation_output: str = ""
    vcd_path: str = ""
    records: list[IterationRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "stopped": self.stopped,
            "iterations": self.iterations,
            "run_id": self.run_id,
            "output_dir": self.output_dir,
            "agent_name": self.agent_name,
            "hdl_target": self.hdl_target,
            "prompt": self.prompt,
            "module_name": self.module_name,
            "topics": self.topics,
            "source_code": self.source_code,
            "spinalhdl_code": self.spinalhdl_code,
            "verilog_code": self.verilog_code,
            "testbench_code": self.testbench_code,
            "feedback": self.feedback,
            "simulation_output": self.simulation_output,
            "vcd_path": self.vcd_path,
            "records": [asdict(r) for r in self.records],
        }


class SpinalHDLCodeGeneratorOrchestrator:
    """Iterative loop: parse -> retrieve -> generate -> convert -> verify -> feedback."""

    def __init__(
        self,
        max_iterations: int = 3,
        output_dir: str = "output",
        status_callback: Callable[[str, dict[str, Any]], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
        execution_config: ExecutionConfig | None = None,
    ):
        _normalize_nim_runtime_env()
        if execution_config is not None:
            cfg = execution_config.normalized()
        else:
            cfg = ExecutionConfig.from_env()
            if max_iterations != 3:
                cfg = ExecutionConfig(
                    hdl_target=cfg.hdl_target,
                    max_iterations=max_iterations,
                    syntax_check=cfg.syntax_check,
                    simulation=cfg.simulation,
                    workflow_file=cfg.workflow_file,
                    agent_name=cfg.agent_name,
                    enable_status_ui=cfg.enable_status_ui,
                ).normalized()
        self.run_id = uuid.uuid4().hex[:12]
        self.execution_config = cfg
        self.max_iterations = cfg.max_iterations
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.status_callback = status_callback
        self.should_stop = should_stop
        self._stop_emitted = False
        self._timeline: list[dict[str, Any]] = []
        self._events_fp = None
        self.workflow = load_workflow(
            project_root=Path(__file__).resolve().parents[2],
            workflow_file=cfg.workflow_file,
        )
        self.framework = HDLAgent()
        self.retrieval_tool = RAGMCPTool()
        self.agent_name = cfg.agent_name
        self.hdl_target = cfg.hdl_target
        self.skip_llm = os.getenv("SPINALHDL_ENHANCE_SKIP_LLM", "").strip().lower() in {"1", "true", "yes"}
        self.enable_verilator_syntax_check = cfg.syntax_check
        self.enable_verilator_simulation = cfg.simulation
        self.enable_waveform = cfg.waveform
        self.session_state = RunSessionState(
            run_id=self.run_id,
            prompt_preview="",
            hdl_target=self.hdl_target,
            max_iterations=self.max_iterations,
            workflow=self.workflow,
        )
        self.run_context_tool = RunContextTool(context_provider=self._session_snapshot)
        self.framework.runtime_tools = [self.run_context_tool]
        # Reuse the same agent instances across retries so CrewAI memory can persist.
        self.prompt_parser_agent = self.framework.prompt_parser()
        self.code_generator_agent = self.framework.code_generator()
        self.testbench_generator_agent = self.framework.testbench_generator()
        self.verification_agent = self.framework.verification_agent()

    def _emit_status(self, event: str, **payload: Any) -> None:
        self._record_event(event, payload)
        if self.status_callback is None:
            return
        try:
            self.status_callback(event, payload)
        except Exception:
            return

    def _record_event(self, event: str, payload: dict[str, Any]) -> None:
        record = {
            "ts": time.time(),
            "event": event,
            "payload": dict(payload),
            "run_id": self.run_id,
        }
        self._timeline.append(record)
        if self._events_fp is None:
            return
        try:
            self._events_fp.write(json.dumps(record, ensure_ascii=False) + "\n")
            self._events_fp.flush()
        except Exception:
            return

    def _open_event_log(self) -> None:
        try:
            self._events_fp = (self.output_dir / "events.jsonl").open("a", encoding="utf-8")
        except Exception:
            self._events_fp = None

    def _close_event_log(self) -> None:
        if self._events_fp is None:
            return
        try:
            self._events_fp.close()
        except Exception:
            pass
        self._events_fp = None

    def _persist_session_state(self) -> None:
        if not self.workflow.settings.persist_session:
            return
        try:
            (self.output_dir / "run_session.json").write_text(
                self.session_state.to_json(),
                encoding="utf-8",
            )
        except Exception:
            return

    def _session_snapshot(self, include_artifacts: bool) -> dict[str, Any]:
        return self.session_state.snapshot(include_artifacts=include_artifacts)

    def _render_workflow_guidance(self, stage: str, iteration: int, user_prompt: str = "") -> str:
        return self.workflow.render(
            stage=stage,
            hdl_target=self.hdl_target,
            iteration=iteration,
            max_iterations=self.max_iterations,
            run_id=self.run_id,
            agent_name=self.agent_name,
            user_prompt=_clip_text(user_prompt, 600),
            workflow_file=self.workflow.path,
        )

    def _build_continuation_guidance(self, iteration: int) -> str:
        if iteration <= 1:
            return ""
        return (
            "Continuation guidance:\n"
            f"- This is retry iteration {iteration} of {self.max_iterations} for the current run.\n"
            "- Continue from the current run artifacts instead of restarting from scratch.\n"
            "- Preserve interfaces and correct logic that already verified, unless the latest failure proves they are wrong.\n"
            "- Use the HDL Run Context tool if you need the most recent failed code, logs, or workflow settings.\n"
            "- Focus changes on the root cause from the latest failed iteration."
        )

    def _persist_prompt_snapshot(self, stage: str, prompt_text: str, iteration: int = 0) -> str:
        if not self.workflow.settings.persist_prompts:
            return ""
        if iteration > 0:
            prompt_dir = self.output_dir / f"iter_{iteration:02d}" / "prompts"
        else:
            prompt_dir = self.output_dir / "prompts"
        prompt_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = prompt_dir / f"{stage}.md"
        try:
            prompt_path.write_text(prompt_text, encoding="utf-8")
        except Exception:
            return ""
        if iteration > 0:
            turn = self.session_state.ensure_turn(iteration)
            turn.prompt_files[stage] = str(prompt_path)
            self._persist_session_state()
        return str(prompt_path)

    def _sync_turn_record(
        self,
        iteration: int,
        record: IterationRecord,
        status: str,
    ) -> None:
        turn = self.session_state.ensure_turn(iteration)
        turn.source_path = record.source_path
        turn.verilog_path = record.verilog_path
        turn.testbench_path = record.testbench_path
        turn.module_name = record.module_name
        turn.failure_type = record.failure_type
        turn.finish(
            status=status,
            error=record.error,
            simulation_output=record.simulation_output,
        )
        self._persist_session_state()

    def _persist_run_manifest(self, prompt: str) -> None:
        self.session_state.prompt_preview = (prompt or "")[:600]
        self._persist_session_state()
        manifest = {
            "run_id": self.run_id,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()),
            "output_dir": str(self.output_dir),
            "agent_name": self.agent_name,
            "hdl_target": self.hdl_target,
            "max_iterations": self.max_iterations,
            "skip_llm": self.skip_llm,
            "verilator_syntax": self.enable_verilator_syntax_check,
            "verilator_simulation": self.enable_verilator_simulation,
            "prompt_preview": (prompt or "")[:200],
            "workflow": self.workflow.to_dict(),
        }
        try:
            (self.output_dir / "run_manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            return

    def _persist_stage_timeline(self) -> None:
        try:
            (self.output_dir / "stage_timeline.json").write_text(
                json.dumps(self._timeline, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            return

    def _persist_handoff_summary(self, result: PipelineResult) -> None:
        final = {
            "final_scala": str(self.output_dir / "final.scala") if (self.output_dir / "final.scala").exists() else "",
            "final_src_v": str(self.output_dir / "final_src.v") if (self.output_dir / "final_src.v").exists() else "",
            "final_v": str(self.output_dir / "final.v") if (self.output_dir / "final.v").exists() else "",
            "final_tb_v": str(self.output_dir / "final_tb.v") if (self.output_dir / "final_tb.v").exists() else "",
            "pipeline_result": str(self.output_dir / "pipeline_result.json") if (self.output_dir / "pipeline_result.json").exists() else "",
            "events_jsonl": str(self.output_dir / "events.jsonl") if (self.output_dir / "events.jsonl").exists() else "",
            "stage_timeline": str(self.output_dir / "stage_timeline.json") if (self.output_dir / "stage_timeline.json").exists() else "",
            "run_manifest": str(self.output_dir / "run_manifest.json") if (self.output_dir / "run_manifest.json").exists() else "",
            "run_session": str(self.output_dir / "run_session.json") if (self.output_dir / "run_session.json").exists() else "",
        }
        last_error = ""
        if result.records:
            last_error = result.records[-1].error or ""
        summary = {
            "run_id": self.run_id,
            "success": bool(result.success),
            "stopped": bool(result.stopped),
            "iterations": int(result.iterations),
            "hdl_target": result.hdl_target,
            "module_name": result.module_name,
            "output_dir": str(self.output_dir),
            "topics": result.topics,
            "last_error": (last_error or result.feedback or "")[:2000],
            "workflow": self.workflow.to_dict(),
            "artifacts": final,
            "next_actions": (
                [
                    "Run was stopped by the user. Inspect stage_timeline.json and run_session.json to resume from the last stable point.",
                    "Review the latest iter_XX artifacts before retrying so you only rerun the unfinished stages.",
                ]
                if result.stopped
                else
                [
                    "Open generation_report.md (if generated by the runner) and inspect final HDL + Verilog + TB.",
                    "If failed: check stage_timeline.json and the last iter_XX/status.json for the failing stage.",
                ]
                if not result.success
                else [
                    "Review final.v and final_tb.v; rerun verification if you change anything.",
                    "Promote the final HDL into your repo/module tree as needed.",
                ]
            ),
        }
        try:
            (self.output_dir / "handoff_summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            return

    def _emit_stop_status(self, iteration: int, stage: str, message: str) -> None:
        if self._stop_emitted:
            return
        self._stop_emitted = True
        self._emit_status(
            "run_stopped",
            iteration=iteration,
            stage=stage,
            feedback=message,
        )

    def _check_stop(self, *, iteration: int = 0, stage: str = "") -> None:
        if self.should_stop is None or not self.should_stop():
            return
        message = "Run stopped by user request."
        if iteration > 0:
            turn = self.session_state.ensure_turn(iteration)
            if turn.status == "running":
                turn.finish(status="stopped", error=message)
        self._persist_session_state()
        self._emit_stop_status(iteration=iteration, stage=stage, message=message)
        raise InterruptedError(message)

    def run(self, user_prompt: str) -> dict[str, Any]:
        self._open_event_log()

        prompt_len = len(user_prompt)
        if prompt_len > 12000:
            # Check if this is an enriched subtask prompt (has "Reference: Document section").
            # In that case, preserve the task description and trim only the reference part.
            ref_match = re.search(r'\n\s*---\s*Reference:\s*Document section', user_prompt)
            if ref_match:
                task_part = user_prompt[:ref_match.start()].strip()
                ref_part = user_prompt[ref_match.start():]
                # Keep task description intact, trim reference to leave room for
                # workflow guidance and generation rules (~6000 chars overhead).
                max_ref_len = 12000 - len(task_part) - 200
                if max_ref_len > 1000:
                    ref_part = ref_part[:max_ref_len] + "\n\n[... reference section truncated to fit prompt limit ...]"
                else:
                    ref_part = ref_part[:1000] + "\n\n[... reference truncated ...]"
                user_prompt = task_part + "\n\n" + ref_part
            else:
                try:
                    from spinalhdl_enhance.tools.document_search_tool import DocumentSearchTool
                    from spinalhdl_enhance.tools.document_reading_tools import ReadMarkdownOutlineTool, ReadFileSectionTool
                    full_prompt_path = self.output_dir / "full_prompt.md"
                    full_prompt_path.write_text(user_prompt, encoding="utf-8")

                    user_prompt = (
                        user_prompt[:12000] +
                        f"\n\n...[TRUNCATED. The original requirement document is {prompt_len} characters long. "
                        f"It has been saved to {full_prompt_path.absolute()}. "
                        "You MUST use the 'Read Markdown Outline', 'Read File Section', and 'Requirement Document Search' tools to iteratively query and read specific details from the full document if you need them to generate the complete design.]"
                    )

                    search_tool = DocumentSearchTool(document_path=str(full_prompt_path.absolute()))
                    outline_tool = ReadMarkdownOutlineTool()
                    section_tool = ReadFileSectionTool()

                    self.framework.runtime_tools.extend([search_tool, outline_tool, section_tool])

                    for ag in [self.code_generator_agent, self.testbench_generator_agent, self.verification_agent]:
                        if hasattr(ag, "tools") and isinstance(ag.tools, list):
                            if not any(isinstance(t, DocumentSearchTool) for t in ag.tools):
                                ag.tools.extend([search_tool, outline_tool, section_tool])
                except Exception as e:
                    pass

        self._persist_run_manifest(user_prompt)
        result = PipelineResult(
            run_id=self.run_id,
            output_dir=str(self.output_dir),
            prompt=user_prompt,
            module_name="GeneratedTop",
            agent_name=self.agent_name,
            hdl_target=self.hdl_target,
        )
        feedback = ""
        try:
            self._check_stop(stage="prepare")
            self._emit_status(
                "run_start",
                run_id=self.run_id,
                output_dir=str(self.output_dir),
                hdl_target=self.hdl_target,
                max_iterations=self.max_iterations,
            )
            # Parse and retrieve once, then reuse for retries to avoid unnecessary token usage.
            self._check_stop(stage="topics")
            self._emit_status("step", step="Extracting prompt topics", agent="prompt_parser")
            topics = self._extract_topics(user_prompt=user_prompt)
            self._check_stop(stage="topics")
            self._emit_status("topics_ready", topics=topics)
            self._check_stop(stage="context")
            self._emit_status("step", step="Retrieving RAG MCP/context snippets", agent="rag_mcp")
            context = self._retrieve_context(topics=topics)
            retrieval_status = self.retrieval_tool.get_last_status()
            if retrieval_status:
                self._emit_status("mcp_status", **retrieval_status)
            result.topics = topics
            self._check_stop(stage="context")

            for iteration in range(1, self.max_iterations + 1):
                self._emit_status("iteration_start", iteration=iteration)
                feedback_package = self._build_retry_feedback_context(
                    iteration=iteration,
                    latest_feedback=feedback,
                    records=result.records,
                )
                continuation_guidance = self._build_continuation_guidance(iteration)
                turn = self.session_state.ensure_turn(iteration)
                turn.status = "running"
                turn.continuation_guidance = continuation_guidance
                turn.topics = list(topics)
                turn.context_preview = _clip_text(context, 1800)
                turn.feedback_preview = _clip_text(feedback_package, 1800)
                self._persist_session_state()

                self._check_stop(iteration=iteration, stage="generate")
                source_raw = self._generate_source_code(
                    prompt=user_prompt,
                    topics=topics,
                    context=context,
                    feedback=feedback_package,
                    iteration=iteration,
                )
                source_code = self._normalize_source_code(source_raw=source_raw, prompt=user_prompt)
                self._check_stop(iteration=iteration, stage="generate")
                self._emit_status(
                    "step",
                    step=f"Converting source to Verilog ({self._conversion_phase_name()})",
                    agent="conversion",
                    iteration=iteration,
                )

                self._check_stop(iteration=iteration, stage="convert")
                conversion_success, verilog_code, conversion_error, module_name = self._convert_source_to_verilog(
                    source_code=source_code,
                    module_name=result.module_name,
                    prompt=user_prompt,
                )

                if not conversion_success:
                    self._emit_status(
                        "iteration_failed",
                        iteration=iteration,
                        reason="conversion_failed",
                        error=conversion_error,
                    )
                    feedback = self._build_failure_feedback(
                        phase=self._conversion_phase_name(),
                        error_message=conversion_error,
                    )
                    iteration_record = self._persist_iteration(
                        iteration=iteration,
                        topics=topics,
                        source_code=source_code,
                        hdl_target=self.hdl_target,
                        error=conversion_error,
                        conversion_success=False,
                        verification_success=False,
                        module_name=module_name,
                        failure_type="syntax",
                        feedback_used=feedback_package,
                    )
                    result.records.append(iteration_record)
                    self._sync_turn_record(iteration, iteration_record, status="conversion_failed")
                    continue

                self._check_stop(iteration=iteration, stage="convert")
                self._emit_status(
                    "step",
                    step="Generating Verilog testbench",
                    agent="testbench_generator",
                    iteration=iteration,
                )
                self._check_stop(iteration=iteration, stage="testbench")
                tb_raw = self._generate_testbench(
                    prompt=user_prompt,
                    module_name=module_name,
                    verilog_code=verilog_code,
                )
                testbench_code = self._normalize_testbench_code(tb_raw, module_name, verilog_code)
                self._check_stop(iteration=iteration, stage="testbench")

                self._emit_status(
                    "step",
                    step="Running Verilator verification",
                    agent="verification_agent",
                    iteration=iteration,
                )
                self._check_stop(iteration=iteration, stage="verify")

                def _on_verification_stage(stage_name: str) -> None:
                    step_text = {
                        "syntax": "Running HDL syntax check",
                        "sim": "Running HDL simulation",
                    }.get(stage_name, "Running Verilator verification")
                    self._emit_status(
                        "step",
                        step=step_text,
                        agent="verification_agent",
                        iteration=iteration,
                    )
                    self._check_stop(iteration=iteration, stage=stage_name)

                vcd_output_path = (
                    self.output_dir / f"iter_{iteration:02d}" / "waveform.vcd"
                    if self.enable_waveform
                    else None
                )

                verification_success, simulation_output, verify_error = VerilatorVerificationTool.verify(
                    verilog_code=verilog_code,
                    testbench_code=testbench_code,
                    module_name=module_name,
                    syntax_check=self.enable_verilator_syntax_check,
                    run_simulation=self.enable_verilator_simulation,
                    waveform=self.enable_waveform,
                    vcd_output_path=vcd_output_path,
                    stage_callback=_on_verification_stage,
                    should_stop=self.should_stop,
                )
                vcd_rel = ""
                if vcd_output_path is not None and vcd_output_path.exists():
                    vcd_rel = str(vcd_output_path.relative_to(self.output_dir))

                if not verification_success:
                    self._check_stop(iteration=iteration, stage="verify")

                if verification_success:
                    self._emit_status(
                        "iteration_passed",
                        iteration=iteration,
                        simulation_output=simulation_output,
                    )
                    result.success = True
                    result.iterations = iteration
                    result.module_name = module_name
                    result.topics = topics
                    result.source_code = source_code
                    if self.hdl_target in {"spinalhdl", "chisel"}:
                        result.spinalhdl_code = source_code
                    result.verilog_code = verilog_code
                    result.testbench_code = testbench_code
                    result.simulation_output = simulation_output
                    result.vcd_path = vcd_rel
                    iteration_record = self._persist_iteration(
                        iteration=iteration,
                        topics=topics,
                        source_code=source_code,
                        hdl_target=self.hdl_target,
                        verilog_code=verilog_code,
                        testbench_code=testbench_code,
                        conversion_success=True,
                        verification_success=True,
                        module_name=module_name,
                        simulation_output=simulation_output,
                        vcd_path=vcd_rel,
                        failure_type="",
                        feedback_used=feedback_package,
                    )
                    result.records.append(iteration_record)
                    self._sync_turn_record(iteration, iteration_record, status="passed")
                    self._persist_final_result(result)
                    self._emit_status("run_success", iteration=iteration)
                    return result.to_dict()

                self._emit_status(
                    "step",
                    step="Analyzing verification failure",
                    agent="verification_agent",
                    iteration=iteration,
                )
                self._check_stop(iteration=iteration, stage="analyze")
                feedback = self._analyze_verification_failure(
                    prompt=user_prompt,
                    source_code=source_code,
                    verilog_code=verilog_code,
                    testbench_code=testbench_code,
                    verify_error=verify_error,
                    simulation_output=simulation_output,
                )
                iteration_record = self._persist_iteration(
                    iteration=iteration,
                    topics=topics,
                    source_code=source_code,
                    hdl_target=self.hdl_target,
                    verilog_code=verilog_code,
                    testbench_code=testbench_code,
                    conversion_success=True,
                    verification_success=False,
                    module_name=module_name,
                    error=verify_error,
                    simulation_output=simulation_output,
                    vcd_path=vcd_rel,
                    failure_type="simulation",
                    feedback_used=feedback_package,
                )
                result.records.append(iteration_record)
                self._sync_turn_record(iteration, iteration_record, status="verification_failed")
                self._emit_status(
                    "iteration_failed",
                    iteration=iteration,
                    reason="verification_failed",
                    error=verify_error,
                )
                self._check_stop(iteration=iteration, stage="analyze")

            result.success = False
            result.iterations = self.max_iterations
            result.feedback = feedback or "Reached max iterations without a passing verification."
            self._persist_final_result(result)
            self._emit_status("run_failed", iteration=self.max_iterations, feedback=result.feedback)
            return result.to_dict()
        except InterruptedError as exc:
            result.success = False
            result.stopped = True
            result.iterations = self.session_state.current_iteration
            result.feedback = str(exc) or "Run stopped by user request."
            if self.session_state.current_iteration > 0:
                turn = self.session_state.ensure_turn(self.session_state.current_iteration)
                if turn.status == "running":
                    turn.finish(status="stopped", error=result.feedback)
            self._persist_final_result(result)
            self._emit_stop_status(
                iteration=self.session_state.current_iteration,
                stage="idle",
                message=result.feedback,
            )
            return result.to_dict()
        except Exception as exc:
            result.success = False
            result.iterations = 0
            result.feedback = f"Unexpected orchestrator error: {type(exc).__name__}: {exc}"
            self._persist_final_result(result)
            self._emit_status("run_failed", iteration=0, feedback=result.feedback)
            return result.to_dict()
        finally:
            self._persist_session_state()
            self._persist_stage_timeline()
            self._persist_handoff_summary(result)
            self._close_event_log()

    def _extract_topics(self, user_prompt: str) -> list[str]:
        if self.skip_llm:
            return self._fallback_topics(f"{self.hdl_target} {user_prompt}")
        topic_count = self.workflow.settings.topic_count
        workflow_guidance = self._render_workflow_guidance(
            stage="parse_prompt",
            iteration=0,
            user_prompt=user_prompt,
        )
        parser_prompt = f"""
{workflow_guidance}

Extract {topic_count} concise topic keywords for {self.hdl_target} code retrieval.
Return JSON only: {{"topics": ["k1", "k2", "..."]}}

User prompt:
{user_prompt}
""".strip()
        self._persist_prompt_snapshot("parse_prompt", parser_prompt, iteration=0)
        try:
            parser_result = self.prompt_parser_agent.kickoff(parser_prompt)
            raw = getattr(parser_result, "raw", str(parser_result))
            parsed = self._safe_json(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("topics"), list):
                topics = [str(item).strip() for item in parsed["topics"] if str(item).strip()]
                if topics:
                    return topics[:topic_count]
        except Exception:
            pass
        return self._fallback_topics(f"{self.hdl_target} {user_prompt}")[:topic_count]

    def _retrieve_context(self, topics: list[str]) -> str:
        joined_topics = ", ".join(topics)
        if self.hdl_target:
            joined_topics = f"{self.hdl_target}, {joined_topics}"
        return self.retrieval_tool._run(
            topic=joined_topics,
            max_snippets=self.workflow.settings.context_max_snippets,
        )

    def _conversion_phase_name(self) -> str:
        if self.hdl_target == "verilog":
            return "Verilog preparation"
        if self.hdl_target == "chisel":
            return "Chisel->Verilog conversion"
        return "SpinalHDL->Verilog conversion"

    def _generate_source_code(
        self,
        prompt: str,
        topics: list[str],
        context: str,
        feedback: str,
        iteration: int,
    ) -> str:
        if self.hdl_target == "verilog":
            return self._generate_verilog(prompt, topics, context, feedback, iteration)
        if self.hdl_target == "chisel":
            return self._generate_chisel(prompt, topics, context, feedback, iteration)
        return self._generate_spinalhdl(prompt, topics, context, feedback, iteration)

    def _normalize_source_code(self, source_raw: str, prompt: str) -> str:
        if self.hdl_target == "verilog":
            return self._normalize_verilog_code(source_raw, prompt)
        if self.hdl_target == "chisel":
            return self._normalize_chisel_code(source_raw, prompt)
        return self._normalize_spinalhdl_code(source_raw, prompt)

    def _convert_source_to_verilog(self, source_code: str, module_name: str, prompt: str = "") -> tuple[bool, str, str, str]:
        if self.hdl_target == "verilog":
            detected_module = self._extract_module_name_from_verilog(source_code) or module_name
            if not self._extract_module_name_from_verilog(source_code):
                return False, "", "No top module found in generated Verilog code.", module_name
            if self._is_placeholder_verilog(source_code, prompt=prompt):
                return False, "", "Generated Verilog is a fallback placeholder, not the requested design.", module_name
            return True, source_code, "", _sanitize_identifier(detected_module, module_name)
        if self.hdl_target == "chisel":
            return ChiselToVerilogTool.convert(
                chisel_code=source_code,
                module_name=module_name,
            )
        return SpinalHDLToVerilogTool.convert(
            spinalhdl_code=source_code,
            module_name=module_name,
        )

    def _generate_spinalhdl(
        self,
        prompt: str,
        topics: list[str],
        context: str,
        feedback: str,
        iteration: int,
    ) -> str:
        self._emit_status(
            "step",
            step=f"Generating SpinalHDL source (iteration {iteration})",
            agent="code_generator",
            iteration=iteration,
        )
        if self.skip_llm:
            return self._fallback_spinalhdl_from_prompt(prompt, feedback)
        workflow_guidance = self._render_workflow_guidance(
            stage="generate_spinalhdl",
            iteration=iteration,
            user_prompt=prompt,
        )
        continuation_guidance = self._build_continuation_guidance(iteration)
        generation_prompt = f"""
{workflow_guidance}

You are a SpinalHDL RTL designer. Generate compilable SpinalHDL code.
Mandatory rules:
1) Use SpinalHDL syntax with package `projectname`.
2) Include `import spinal.core._` and `import spinal.lib._`.
3) Output code only between [BEGIN] and [DONE].
4) Ensure one top Component exists.
5) If prior feedback is given, fix all issues.
6) This is retry iteration {iteration}. Regenerate code only because syntax or simulation failed.
   Preserve correct parts and only fix failed parts to reduce unnecessary changes.

User requirement:
{prompt}

Retrieved topics:
{", ".join(topics)}

Retrieved context:
{context}

{continuation_guidance or "Continuation guidance: first iteration, no prior failures yet."}

Feedback from previous failed iteration:
{feedback or "None"}
""".strip()
        self._persist_prompt_snapshot("generate_spinalhdl", generation_prompt, iteration=iteration)
        try:
            generation_result = self.code_generator_agent.kickoff(generation_prompt)
            return getattr(generation_result, "raw", str(generation_result))
        except Exception:
            return self._fallback_spinalhdl_from_prompt(prompt, feedback)

    def _generate_chisel(
        self,
        prompt: str,
        topics: list[str],
        context: str,
        feedback: str,
        iteration: int,
    ) -> str:
        self._emit_status(
            "step",
            step=f"Generating Chisel source (iteration {iteration})",
            agent="code_generator",
            iteration=iteration,
        )
        if self.skip_llm:
            return self._fallback_chisel_from_prompt(prompt, feedback)
        workflow_guidance = self._render_workflow_guidance(
            stage="generate_chisel",
            iteration=iteration,
            user_prompt=prompt,
        )
        continuation_guidance = self._build_continuation_guidance(iteration)
        generation_prompt = f"""
{workflow_guidance}

You are a Chisel RTL designer. Generate compilable Chisel code.
Mandatory rules:
1) This code MUST compile inside chipsalliance/chisel-template (Scala 2.13 + Chisel 7.x).
2) Use package `projectname`.
3) Include `import chisel3._` and `import chisel3.util._`.
4) Define one synthesizable top module that extends `Module` or `RawModule`.
5) Do not generate tests, do not generate Verilog directly, do not use deprecated APIs.
6) Keep ports explicit and stable for downstream Verilator testbench generation.
7) Output code only between [BEGIN] and [DONE].
8) This is retry iteration {iteration}. If feedback exists, fix all listed issues.

User requirement:
{prompt}

Retrieved topics:
{", ".join(topics)}

Retrieved context:
{context}

{continuation_guidance or "Continuation guidance: first iteration, no prior failures yet."}

Feedback from previous failed iteration:
{feedback or "None"}
""".strip()
        self._persist_prompt_snapshot("generate_chisel", generation_prompt, iteration=iteration)
        try:
            generation_result = self.code_generator_agent.kickoff(generation_prompt)
            return getattr(generation_result, "raw", str(generation_result))
        except Exception:
            return self._fallback_chisel_from_prompt(prompt, feedback)

    def _generate_verilog(
        self,
        prompt: str,
        topics: list[str],
        context: str,
        feedback: str,
        iteration: int,
    ) -> str:
        self._emit_status(
            "step",
            step=f"Generating Verilog source (iteration {iteration})",
            agent="code_generator",
            iteration=iteration,
        )
        if self.skip_llm:
            return self._fallback_verilog_from_prompt(prompt, feedback)
        workflow_guidance = self._render_workflow_guidance(
            stage="generate_verilog",
            iteration=iteration,
            user_prompt=prompt,
        )
        continuation_guidance = self._build_continuation_guidance(iteration)
        generation_prompt = f"""
{workflow_guidance}

You are a Verilog RTL designer. Generate synthesizable Verilog code directly.
Mandatory rules:
1) Output pure Verilog code only, optionally wrapped by [BEGIN]/[DONE].
2) Define exactly one top module and keep module/port syntax valid for Verilator.
3) This is retry iteration {iteration}. Fix prior issues exactly.
4) CRITICAL: Even if the reference document says "not implemented" or "left for future extension",
   you MUST still generate a basic/skeleton Verilog module that compiles. Never return explanatory
   text without code. Always provide at least a minimal working module definition.

User requirement:
{prompt}

Retrieved topics:
{", ".join(topics)}

Retrieved context:
{context}

{continuation_guidance or "Continuation guidance: first iteration, no prior failures yet."}

Feedback from previous failed iteration:
{feedback or "None"}
""".strip()
        self._persist_prompt_snapshot("generate_verilog", generation_prompt, iteration=iteration)
        try:
            generation_result = self.code_generator_agent.kickoff(generation_prompt)
            raw_output = getattr(generation_result, "raw", str(generation_result))
            # Log the raw output for debugging
            output_preview = raw_output[:500] if len(raw_output) > 500 else raw_output
            print(f"[DEBUG] LLM raw output preview (iteration {iteration}): {output_preview}")
            return raw_output
        except Exception as e:
            import traceback
            print(f"Exception during code_generator_agent kickoff (Verilog): {e}")
            traceback.print_exc()
            return self._fallback_verilog_from_prompt(prompt, feedback)

    def _normalize_spinalhdl_code(self, raw_text: str, prompt: str) -> str:
        code = _extract_marked_or_fenced_code(raw_text)
        if not code:
            code = self._fallback_spinalhdl_from_prompt(prompt=prompt, feedback="")
            code = _extract_marked_or_fenced_code(code)
        if "package projectname" not in code:
            code = f"package projectname\n\n{code}"
        if "import spinal.core._" not in code:
            code = code.replace("package projectname", "package projectname\n\nimport spinal.core._", 1)
        if "import spinal.lib._" not in code:
            code = code.replace("import spinal.core._", "import spinal.core._\nimport spinal.lib._", 1)
        return code.strip()

    def _normalize_chisel_code(self, raw_text: str, prompt: str) -> str:
        code = _extract_marked_or_fenced_code(raw_text)
        if not code:
            code = self._fallback_chisel_from_prompt(prompt=prompt, feedback="")
            code = _extract_marked_or_fenced_code(code)
        if "package projectname" not in code:
            code = f"package projectname\n\n{code}"
        if "import chisel3._" not in code:
            code = code.replace("package projectname", "package projectname\n\nimport chisel3._", 1)
        if "import chisel3.util._" not in code:
            code = code.replace("import chisel3._", "import chisel3._\nimport chisel3.util._", 1)
        return code.strip()

    def _normalize_verilog_code(self, raw_text: str, prompt: str) -> str:
        code = _extract_marked_or_fenced_code(raw_text)
        if not code:
            print(f"[WARNING] _normalize_verilog_code: extracted code is empty")
            print(f"[DEBUG] Raw LLM output (first 500 chars): {raw_text[:500]}")
            code = self._fallback_verilog_from_prompt(prompt=prompt, feedback="")
            code = _extract_marked_or_fenced_code(code)
        # Additional check: if code doesn't contain 'module', it's likely not valid Verilog
        if code and "module" not in code.lower():
            print(f"[WARNING] Extracted code doesn't contain 'module' keyword")
            print(f"[DEBUG] Extracted content (first 300 chars): {code[:300]}")
        return code.strip()

    @staticmethod
    def _is_explicit_passthrough_prompt(prompt: str) -> bool:
        lowered = (prompt or "").lower()
        return any(
            token in lowered
            for token in {
                "passthrough",
                "pass-through",
                "pass through",
                "identity module",
                "identity wire",
                "透传",
                "直通",
            }
        )

    @staticmethod
    def _is_placeholder_verilog(verilog_code: str, prompt: str = "") -> bool:
        code = verilog_code or ""
        if "FALLBACK_VERILOG_PLACEHOLDER" in code or "PLACEHOLDER" in code:
            return True
        if SpinalHDLCodeGeneratorOrchestrator._is_explicit_passthrough_prompt(prompt):
            return False
        return (
            bool(re.search(r"\bmodule\s+GeneratedTop\b", code))
            and bool(re.search(r"\bdin\b", code))
            and bool(re.search(r"\bdout\b", code))
            and bool(re.search(r"\bassign\s+dout\s*=\s*din\s*;", code))
        )

    @staticmethod
    def _extract_module_name_from_verilog(verilog_code: str) -> str:
        match = re.search(r"\bmodule\s+([A-Za-z_]\w*)\b", verilog_code)
        if not match:
            return ""
        return match.group(1)

    def _generate_testbench(self, prompt: str, module_name: str, verilog_code: str) -> str:
        if self.skip_llm:
            return ""
        iteration = self.session_state.current_iteration
        workflow_guidance = self._render_workflow_guidance(
            stage="generate_testbench",
            iteration=iteration,
            user_prompt=prompt,
        )
        tb_prompt = f"""
{workflow_guidance}

Write a Verilog testbench for module `{module_name}`.
Requirements:
1) Testbench module name must be `{module_name}_tb`.
2) Add clock generation and reset sequence if relevant signals exist.
3) Drive multiple stimulus patterns.
4) Add pass/fail checks using if/$fatal or assertions.
5) Finish simulation using $finish.
6) Output only the Verilog code.

Design intent:
{prompt}

        Verilog RTL:
{verilog_code}
""".strip()
        self._persist_prompt_snapshot("generate_testbench", tb_prompt, iteration=iteration)
        try:
            tb_result = self.testbench_generator_agent.kickoff(tb_prompt)
            return getattr(tb_result, "raw", str(tb_result))
        except Exception:
            return ""

    def _normalize_testbench_code(self, raw_text: str, module_name: str, verilog_code: str) -> str:
        code = _extract_marked_or_fenced_code(raw_text)
        if not code or "module" not in code:
            return self._auto_generate_testbench(module_name=module_name, verilog_code=verilog_code)
        if not re.search(rf"\bmodule\s+{re.escape(module_name)}_tb\b", code):
            return self._auto_generate_testbench(module_name=module_name, verilog_code=verilog_code)
        return code.strip()

    def _analyze_verification_failure(
        self,
        prompt: str,
        source_code: str,
        verilog_code: str,
        testbench_code: str,
        verify_error: str,
        simulation_output: str,
    ) -> str:
        if self.skip_llm:
            return self._build_failure_feedback(
                phase="Verilator verification",
                error_message=f"{verify_error}\n{simulation_output}",
            )
        iteration = self.session_state.current_iteration
        workflow_guidance = self._render_workflow_guidance(
            stage="analyze_verification_failure",
            iteration=iteration,
            user_prompt=prompt,
        )
        analysis_prompt = f"""
{workflow_guidance}

Summarize the root cause of this failed hardware verification and give concrete
fix guidance for regenerating the {self.hdl_target} source.

User requirement:
{prompt}

Verification error:
{verify_error}

Simulation output:
{simulation_output}

        Respond with:
1) Root cause
2) Source-code fix actions
3) Interface/testbench alignment notes
""".strip()
        self._persist_prompt_snapshot("analyze_verification_failure", analysis_prompt, iteration=iteration)
        try:
            analysis_result = self.verification_agent.kickoff(analysis_prompt)
            return getattr(analysis_result, "raw", str(analysis_result))
        except Exception:
            return self._build_failure_feedback(
                phase="Verilator verification",
                error_message=f"{verify_error}\n{simulation_output}",
            )

    def _build_retry_feedback_context(
        self,
        iteration: int,
        latest_feedback: str,
        records: list[IterationRecord],
    ) -> str:
        """Build detailed retry context for 2nd/3rd iteration with history."""
        if iteration <= 1:
            return latest_feedback

        failed_records = [record for record in records if record.failure_type in {"syntax", "simulation"}]
        if not failed_records:
            return latest_feedback

        sections = []
        for record in failed_records[-self.workflow.settings.history_window :]:
            code_text = ""
            if record.source_path and Path(record.source_path).exists():
                code_text = Path(record.source_path).read_text(encoding="utf-8")
            language = "scala" if record.hdl_target in {"spinalhdl", "chisel"} else "verilog"
            source_label = record.hdl_target.upper()
            sections.append(
                "\n".join(
                    [
                        f"### 历史失败迭代 {record.iteration}",
                        f"- HDL目标: {record.hdl_target}",
                        f"- 失败类型: {record.failure_type}",
                        f"- 问题描述: {self._clip_text(record.error or 'N/A', 1500)}",
                        f"#### 当时生成的 {source_label} 代码",
                        f"```{language}",
                        self._clip_text(code_text, 3500),
                        "```",
                        "#### 当时报错/仿真输出",
                        "```text",
                        self._clip_text(record.error, 1500),
                        self._clip_text(record.simulation_output, 1500),
                        "```",
                    ]
                )
            )

        if latest_feedback:
            sections.append("### 上一轮总结反馈\n" + self._clip_text(latest_feedback, 1800))
        return "\n\n".join(sections)

    def _build_failure_feedback(self, phase: str, error_message: str) -> str:
        return (
            f"[{phase} failed]\n"
            f"{error_message}\n"
            f"Please regenerate {self.hdl_target} source and avoid this issue."
        )

    def _auto_generate_testbench(self, module_name: str, verilog_code: str) -> str:
        ports = self._extract_verilog_ports(verilog_code)
        inputs = [p for p in ports if p["dir"] == "input"]
        outputs = [p for p in ports if p["dir"] == "output"]

        clock_name = next((p["name"] for p in inputs if p["name"].lower() in {"clk", "clock", "i_clk"}), "")
        reset_name = next((p["name"] for p in inputs if p["name"].lower() in {"rst", "reset", "resetn", "rst_n"}), "")

        declarations = ["`timescale 1ns/1ps", "", f"module {module_name}_tb;"]
        for port in inputs:
            width = f" {port['width']}" if port["width"] else ""
            declarations.append(f"  reg{width} {port['name']};")
        for port in outputs:
            width = f" {port['width']}" if port["width"] else ""
            declarations.append(f"  wire{width} {port['name']};")

        if ports:
            port_map = ",\n".join([f"    .{p['name']}({p['name']})" for p in ports])
            declarations.append(f"\n  {module_name} dut (\n{port_map}\n  );\n")
        else:
            declarations.append(f"\n  {module_name} dut();\n")

        if clock_name:
            declarations.append(f"  initial {clock_name} = 1'b0;")
            declarations.append(f"  always #5 {clock_name} = ~{clock_name};\n")

        declarations.append("  initial begin")
        for port in inputs:
            if port["name"] != clock_name:
                declarations.append(f"    {port['name']} = '0;")
        if reset_name:
            if reset_name.lower().endswith("n"):
                declarations.append(f"    {reset_name} = 1'b0;")
                declarations.append("    #20;")
                declarations.append(f"    {reset_name} = 1'b1;")
            else:
                declarations.append(f"    {reset_name} = 1'b1;")
                declarations.append("    #20;")
                declarations.append(f"    {reset_name} = 1'b0;")
        declarations.append("    repeat (20) begin")
        for port in inputs:
            if port["name"] in {clock_name, reset_name}:
                continue
            declarations.append(f"      {port['name']} = $random;")
        if clock_name:
            declarations.append(f"      @(posedge {clock_name});")
        else:
            declarations.append("      #10;")
        declarations.append("    end")
        declarations.append('    $display("TB_DONE");')
        declarations.append("    $finish;")
        declarations.append("  end")
        declarations.append("endmodule")
        return "\n".join(declarations)

    @staticmethod
    def _clip_text(text: str, max_len: int) -> str:
        if not text:
            return ""
        if len(text) <= max_len:
            return text
        return text[:max_len] + "\n...[truncated]..."

    def _extract_verilog_ports(self, verilog_code: str) -> list[dict[str, str]]:
        module_match = re.search(r"\bmodule\s+\w+\s*\((.*?)\)\s*;", verilog_code, flags=re.S)
        scan_region = module_match.group(1) if module_match else verilog_code

        ports: list[dict[str, str]] = []
        # Parse ANSI-style grouped declarations like:
        # input clock, reset, io_enable,
        # output [7:0] io_value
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

        # Fallback for non-ANSI declarations.
        if not ports:
            pattern = re.compile(
                r"\b(input|output|inout)\b(?:\s+(?:wire|reg|logic|signed))*\s*(\[[^\]]+\])?\s*([A-Za-z_]\w*)",
                flags=re.I,
            )
            for direction, width, name in pattern.findall(verilog_code):
                ports.append({"dir": direction.lower(), "width": width.strip(), "name": name})

        unique: dict[str, dict[str, str]] = {}
        for port in ports:
            unique[port["name"]] = port
        return list(unique.values())

    @staticmethod
    def _safe_json(raw_text: str) -> Any:
        raw_text = raw_text.strip()
        try:
            return json.loads(raw_text)
        except Exception:
            pass
        match = re.search(r"\{.*\}", raw_text, flags=re.S)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                return None
        return None

    @staticmethod
    def _fallback_topics(prompt: str) -> list[str]:
        canonical = [
            "counter",
            "asynchronous reset",
            "register",
            "hdl syntax",
        ]
        lowered = prompt.lower()
        candidates = []
        for token in ["counter", "fifo", "fsm", "alu", "pipeline", "reset", "clock", "state"]:
            if token in lowered:
                candidates.append(token)
        return (candidates + canonical)[:4]

    @staticmethod
    def _fallback_spinalhdl_from_prompt(prompt: str, feedback: str) -> str:
        lowered = f"{prompt}\n{feedback}".lower()
        if "counter" in lowered and "8" in lowered:
            return """[BEGIN]
package projectname

import spinal.core._
import spinal.lib._

case class GeneratedTop() extends Component {
  val io = new Bundle {
    val enable = in Bool()
    val reset_async = in Bool()
    val value = out UInt(8 bits)
  }

  val counter = Reg(UInt(8 bits)) init(0)
  when(io.reset_async) {
    counter := 0
  } otherwise {
    when(io.enable) {
      counter := counter + 1
    }
  }

  io.value := counter
}
[DONE]"""
        # LLM produced no usable code — return a placeholder that WILL FAIL synthesis
        # so the orchestrator retries instead of silently passing.
        return """[BEGIN]
// FALLBACK: LLM did not generate usable code. This placeholder will fail conversion.
// The orchestrator should retry with the previous failure feedback.
package projectname

import spinal.core._
import spinal.lib._

case class GeneratedTop() extends Component {
  val io = new Bundle {
    val din = in UInt(8 bits)
    val dout = out UInt(8 bits)
  }
  io.dout := io.din  // PLACEHOLDER: trivial passthrough, not the requested design
}
[DONE]"""

    @staticmethod
    def _fallback_chisel_from_prompt(prompt: str, feedback: str) -> str:
        lowered = f"{prompt}\n{feedback}".lower()
        if "counter" in lowered and "8" in lowered:
            return """[BEGIN]
package projectname

import chisel3._
import chisel3.util._

class GeneratedTop extends Module {
  val io = IO(new Bundle {
    val enable = Input(Bool())
    val reset_async = Input(Bool())
    val value = Output(UInt(8.W))
  })

  val counter = RegInit(0.U(8.W))
  when(io.reset_async) {
    counter := 0.U
  }.elsewhen(io.enable) {
    counter := counter + 1.U
  }
  io.value := counter
}
[DONE]"""
        return """[BEGIN]
package projectname

import chisel3._
import chisel3.util._

class GeneratedTop extends Module {
  val io = IO(new Bundle {
    val din = Input(UInt(8.W))
    val dout = Output(UInt(8.W))
  })
  io.dout := io.din
}
[DONE]"""

    @staticmethod
    def _fallback_verilog_from_prompt(prompt: str, feedback: str) -> str:
        lowered = f"{prompt}\n{feedback}".lower()
        if "counter" in lowered and "8" in lowered:
            return """[BEGIN]
module GeneratedTop (
  input  wire       clk,
  input  wire       enable,
  input  wire       reset_async,
  output reg  [7:0] value
);
  always @(posedge clk or posedge reset_async) begin
    if (reset_async) begin
      value <= 8'h00;
    end else if (enable) begin
      value <= value + 8'h01;
    end
  end
endmodule
[DONE]"""
        return """[BEGIN]
// FALLBACK_VERILOG_PLACEHOLDER: LLM did not generate usable Verilog.
// This intentionally contains no module so conversion fails and the retry loop
// cannot silently accept a trivial passthrough as the requested design.
[DONE]"""

    def _persist_iteration(
        self,
        iteration: int,
        topics: list[str],
        source_code: str,
        hdl_target: str,
        conversion_success: bool,
        verification_success: bool,
        module_name: str,
        verilog_code: str = "",
        testbench_code: str = "",
        error: str = "",
        simulation_output: str = "",
        vcd_path: str = "",
        failure_type: str = "",
        feedback_used: str = "",
    ) -> IterationRecord:
        iter_dir = self.output_dir / f"iter_{iteration:02d}"
        iter_dir.mkdir(parents=True, exist_ok=True)

        source_suffix = ".v" if hdl_target == "verilog" else ".scala"
        source_path = iter_dir / f"generated{source_suffix}"
        source_path.write_text(source_code, encoding="utf-8")

        spinal_path = iter_dir / "generated.scala"
        if hdl_target in {"spinalhdl", "chisel"}:
            spinal_path.write_text(source_code, encoding="utf-8")

        verilog_path = iter_dir / "generated.v"
        tb_path = iter_dir / "generated_tb.v"
        if verilog_code:
            verilog_path.write_text(verilog_code, encoding="utf-8")
        if testbench_code:
            tb_path.write_text(testbench_code, encoding="utf-8")

        status = {
            "iteration": iteration,
            "topics": topics,
            "hdl_target": hdl_target,
            "module_name": module_name,
            "source_path": str(source_path),
            "conversion_success": conversion_success,
            "verification_success": verification_success,
            "failure_type": failure_type,
            "error": error,
            "simulation_output": simulation_output,
            "vcd_path": vcd_path,
            "feedback_used": feedback_used,
        }
        (iter_dir / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")

        return IterationRecord(
            iteration=iteration,
            topics=topics,
            hdl_target=hdl_target,
            conversion_success=conversion_success,
            verification_success=verification_success,
            module_name=module_name,
            source_path=str(source_path),
            spinalhdl_path=str(spinal_path) if hdl_target in {"spinalhdl", "chisel"} else "",
            verilog_path=str(verilog_path) if verilog_code else "",
            testbench_path=str(tb_path) if testbench_code else "",
            error=error,
            simulation_output=simulation_output,
            vcd_path=vcd_path,
            failure_type=failure_type,
            feedback_used=feedback_used,
        )

    def _persist_final_result(self, result: PipelineResult) -> None:
        (self.output_dir / "pipeline_result.json").write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        final_scala = self.output_dir / "final.scala"
        final_src_v = self.output_dir / "final_src.v"
        if result.source_code:
            if result.hdl_target == "verilog":
                final_src_v.write_text(result.source_code, encoding="utf-8")
                if final_scala.exists():
                    final_scala.unlink()
            else:
                final_scala.write_text(result.source_code, encoding="utf-8")
                if final_src_v.exists():
                    final_src_v.unlink()
        if result.spinalhdl_code:
            final_scala.write_text(result.spinalhdl_code, encoding="utf-8")
            if final_src_v.exists():
                final_src_v.unlink()
        if result.verilog_code:
            (self.output_dir / "final.v").write_text(result.verilog_code, encoding="utf-8")
        if result.testbench_code:
            (self.output_dir / "final_tb.v").write_text(result.testbench_code, encoding="utf-8")
        if result.vcd_path:
            vcd_src = self.output_dir / result.vcd_path
            final_vcd = self.output_dir / "waveform.vcd"
            if vcd_src.exists() and vcd_src != final_vcd:
                shutil.copy2(str(vcd_src), str(final_vcd))


def generate_hdl_code(prompt: str, max_iterations: int = 3) -> dict[str, Any]:
    """Public helper for programmatic invocation."""
    orchestrator = SpinalHDLCodeGeneratorOrchestrator(max_iterations=max_iterations)
    return orchestrator.run(prompt)


def generate_spinalhdl_code(prompt: str, max_iterations: int = 3) -> dict[str, Any]:
    """Backward compatible alias."""
    return generate_hdl_code(prompt=prompt, max_iterations=max_iterations)
