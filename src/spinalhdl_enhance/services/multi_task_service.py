import json
import logging
import os
import re
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger("MultiTaskService")

# Prompts longer than this will use structural analysis instead of being sent
# directly to the LLM for task splitting (matches SPINAL_PROMPT_MAX_CHARS default).
LARGE_PROMPT_THRESHOLD = 12000
STRUCTURED_MARKDOWN_MIN_HEADINGS = 3
MAX_OUTLINE_HEADINGS = 240


@contextmanager
def temporary_multi_task_env():
    """Apply process-wide settings that keep subtasks isolated from each other."""
    patch = multi_task_env_patch()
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


def multi_task_env_patch() -> dict[str, str]:
    isolate_memory = _bool_from_env("SPINALHDL_MULTITASK_ISOLATE_MEMORY", default=True)
    if not isolate_memory:
        return {}
    return {"SPINALHDL_ENABLE_MEMORY": "0"}


def _bool_from_env(key: str, *, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    return default


def _get_llm_model() -> str:
    return os.getenv("MODEL") or os.getenv("OPENAI_MODEL_NAME") or "gpt-4o"


def _llm_timeout_seconds() -> int:
    raw = os.getenv("SPINALHDL_TASK_SPLIT_TIMEOUT", "45").strip()
    try:
        return max(5, int(raw))
    except ValueError:
        return 45


def _normalize_llm_task_item(item: Any) -> str:
    """Normalize string/object task payloads from the splitter LLM."""
    if isinstance(item, str):
        return item.strip()

    if not isinstance(item, dict):
        return ""

    task = (
        item.get("task")
        or item.get("description")
        or item.get("goal")
        or item.get("title")
        or "Implement the referenced HDL design task."
    )
    task_text = str(task).strip()

    raw_sections = (
        item.get("sections")
        or item.get("section_titles")
        or item.get("section_refs")
        or item.get("section")
        or item.get("title")
    )
    sections: list[str] = []
    if isinstance(raw_sections, str):
        sections = [part.strip() for part in re.split(r"[,;，；\n]+", raw_sections) if part.strip()]
    elif isinstance(raw_sections, list):
        sections = [str(part).strip() for part in raw_sections if str(part).strip()]

    if sections:
        section_lines = "\n".join(f"- {section}" for section in sections)
        return f"{task_text}\nReferenced document sections:\n{section_lines}"
    return task_text


def _call_llm_split(prompt: str, model: str) -> list[str]:
    """Send prompt to LLM and parse the task-split response."""
    from litellm import completion

    api_base = os.getenv("OPENAI_API_BASE") or os.getenv("OPENAI_BASE_URL")
    api_key = os.getenv("OPENAI_API_KEY")

    system_prompt = """You are an AI assistant specialized in analyzing and splitting HDL design tasks.
Given a user prompt, your goal is to determine if it contains multiple independent design tasks or just a single task.
If it is a single task, output a JSON array with exactly one element (the original task).
If it contains multiple independent tasks, split it into multiple clear, actionable subtasks. Each subtask must have a clear execution goal and boundary.
When the user input is a document outline, select only implementation/design sections that can be generated independently, and include the exact section number/title in each task so the caller can retrieve the matching section body.
Output ONLY a valid JSON array of strings, where each string is a task description. Do not output any markdown formatting, explanations, or other text.

Example 1:
User: "Design an 8-bit counter."
Output: ["Design an 8-bit counter."]

Example 2:
User: "Design an 8-bit counter. Also, create a UART transmitter."
Output: ["Design an 8-bit counter.", "Create a UART transmitter."]
"""

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt}
    ]

    if api_base and "/" not in model:
        model = f"openai/{model}"

    kwargs: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "timeout": _llm_timeout_seconds(),
    }
    if api_base:
        kwargs["api_base"] = api_base
    if api_key:
        kwargs["api_key"] = api_key

    response = completion(**kwargs)
    content = response.choices[0].message.content.strip()

    # Clean up potential markdown formatting
    if content.startswith("```json"):
        content = content[7:]
    if content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()

    raw_tasks = json.loads(content)
    if isinstance(raw_tasks, dict) and isinstance(raw_tasks.get("tasks"), list):
        raw_tasks = raw_tasks["tasks"]

    if isinstance(raw_tasks, list):
        tasks = [_normalize_llm_task_item(item) for item in raw_tasks]
        tasks = [task for task in tasks if task]
        if tasks:
            return tasks

    logger.warning("LLM returned JSON, but it does not contain task strings. Fallback to original prompt.")
    return [prompt]


def _extract_markdown_headings(text: str) -> list[dict[str, Any]]:
    """Extract headings from markdown text with their positions.

    Returns a list of dicts with keys: level, title, line, start, end.
    """
    headings: list[dict[str, Any]] = []
    in_fence = False
    offset = 0
    for line_no, line in enumerate(text.splitlines(keepends=True), start=1):
        stripped = line.lstrip()
        if re.match(r"^(```|~~~)", stripped):
            in_fence = not in_fence
            offset += len(line)
            continue
        if in_fence:
            offset += len(line)
            continue

        match = re.match(r'^(#{1,6})\s+(.+?)\s*#*\s*(?:\r?\n)?$', line)
        if not match:
            offset += len(line)
            continue
        level = len(match.group(1))
        title = match.group(2).strip()
        # Strip markdown links from title for cleaner display
        title = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', title)
        title = title.strip().strip("#").strip()
        if not title:
            offset += len(line)
            continue
        headings.append({
            "level": level,
            "title": title,
            "line": line_no,
            "start": offset + match.start(),
            "end": offset + match.end(),
        })
        offset += len(line)
    return headings


def _extract_verilog_module_names(text: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for pattern in [
        r"\bModule\s+Name\s*:\s*([A-Za-z_]\w*)\b",
        r"\bRequired\s+top\s+module\s+name\s*:\s*([A-Za-z_]\w*)\b",
        r"\bmodule\s+([A-Za-z_]\w*)\b",
    ]:
        for match in re.finditer(pattern, text or "", flags=re.I):
            name = match.group(1)
            if name not in seen:
                seen.add(name)
                names.append(name)
    return names


def extract_expected_module_name(task_text: str) -> str:
    """Infer the module name a subtask is expected to generate."""
    task_body = task_text or ""
    names = _extract_verilog_module_names(task_body)
    return names[0] if names else ""


def is_explicit_passthrough_task(task_text: str) -> bool:
    lowered = (task_text or "").lower()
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


def is_trivial_generatedtop_passthrough(verilog_code: str) -> bool:
    code = verilog_code or ""
    if not re.search(r"\bmodule\s+GeneratedTop\b", code):
        return False
    if not re.search(r"\binput\b[^;,\n]*\[[^\]]+\]\s*din\b|\binput\b[^;,\n]*\bdin\b", code, flags=re.I):
        return False
    if not re.search(r"\boutput\b[^;,\n]*\[[^\]]+\]\s*dout\b|\boutput\b[^;,\n]*\bdout\b", code, flags=re.I):
        return False
    return bool(re.search(r"\bassign\s+dout\s*=\s*din\s*;", code))


def _section_has_verilog_module(full_doc: str, heading: dict[str, Any]) -> bool:
    section = _extract_section_content(full_doc, heading["title"])
    return bool(_extract_verilog_module_names(section))


def _build_outline_summary(text: str) -> str:
    """Build a structural outline summary for LLM task analysis.

    For documents with markdown headings, extracts a table-of-contents style
    summary. For documents without headings, truncates to threshold.
    """
    headings = _extract_markdown_headings(text)
    if not headings:
        # No markdown headings found — truncate and add a marker
        truncated = text[:LARGE_PROMPT_THRESHOLD]
        if len(text) > LARGE_PROMPT_THRESHOLD:
            truncated += "\n\n[... document truncated, showing first 12000 chars ...]"
        return truncated

    lines = ["Document structure (outline; use exact section numbers/titles in the task list):"]
    for h in headings[:MAX_OUTLINE_HEADINGS]:
        indent = "  " * (h["level"] - 1)
        lines.append(f"{indent}- H{h['level']} L{h.get('line', '?')}: {h['title']}")
    if len(headings) > MAX_OUTLINE_HEADINGS:
        lines.append(f"- [... {len(headings) - MAX_OUTLINE_HEADINGS} additional headings omitted ...]")
    lines.append("")
    lines.append(
        "The document above is a structured design specification. "
        "Identify which sections represent independent HDL design/implementation tasks "
        "that can be executed separately. "
        "Each task should reference the specific section title(s) it maps to. "
        "Sections like 'overview', 'preparation', 'appendix', 'references' are NOT design tasks."
    )
    return "\n".join(lines)


def _extract_section_content(text: str, heading_title: str) -> str:
    """Extract the content of a specific section from the document by heading title."""
    headings = _extract_markdown_headings(text)
    target_idx = None
    for i, h in enumerate(headings):
        if h["title"] == heading_title:
            target_idx = i
            break

    if target_idx is None:
        # Try partial match
        for i, h in enumerate(headings):
            if heading_title.lower() in h["title"].lower():
                target_idx = i
                break

    if target_idx is None:
        return ""

    start = headings[target_idx]["start"]
    # Find the next heading of same or higher level
    target_level = headings[target_idx]["level"]
    end = len(text)
    for h in headings[target_idx + 1:]:
        if h["level"] <= target_level:
            end = h["start"]
            break

    return text[start:end].strip()


_EMBEDDED_CONTEXT_RE = re.compile(
    r'\n\s*---\s*(?:Reference:\s*Document section|Section Content)\b',
    re.IGNORECASE,
)


def _has_embedded_context(task_text: str) -> bool:
    """Return True when a subtask already carries section/reference content."""
    return bool(_EMBEDDED_CONTEXT_RE.search(task_text or ""))


def _strip_embedded_context(task_text: str) -> str:
    """Keep only the task direction, not the embedded reference body."""
    match = _EMBEDDED_CONTEXT_RE.search(task_text or "")
    if match:
        return task_text[: match.start()].strip()
    return (task_text or "").strip()


def _extract_declared_section_title(task_text: str) -> str:
    """Extract explicit section title markers generated by this splitter."""
    text = task_text or ""
    for pattern in [
        r"Design task from document section ['\"]([^'\"]+)['\"]",
        r"Reference:\s*Document section ['\"]([^'\"]+)['\"]",
    ]:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
    return ""


def _section_number_from_title(title: str) -> str:
    match = re.match(r"^\s*(\d+(?:\.\d+)+)(?=\s|$|[^\d.])", title or "")
    return match.group(1) if match else ""


def _strip_section_number(title: str) -> str:
    return re.sub(r"^\s*\d+(?:\.\d+)+\s*", "", title or "").strip()


def _find_heading_by_title(headings: list[dict[str, Any]], title: str) -> dict[str, Any] | None:
    title = (title or "").strip()
    if not title:
        return None

    normalized_title = _strip_section_number(title).lower()
    for h in headings:
        if h["title"] == title:
            return h

    for h in headings:
        heading_title = h["title"]
        if heading_title.lower() == title.lower():
            return h

    for h in headings:
        heading_without_number = _strip_section_number(h["title"]).lower()
        if normalized_title and heading_without_number == normalized_title:
            return h
    return None


def _extract_section_numbers(task_text: str) -> list[str]:
    """Extract dotted section numbers, preferring the most specific forms first."""
    seen: set[str] = set()
    matches: list[tuple[str, int]] = []
    for match in re.finditer(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)+)(?![A-Za-z0-9_.])", task_text or ""):
        number = match.group(1)
        if number in seen:
            continue
        seen.add(number)
        matches.append((number, match.start()))
    matches.sort(key=lambda item: (-item[0].count("."), item[1]))
    return [number for number, _ in matches]


def _find_heading_by_section_number(
    headings: list[dict[str, Any]],
    section_number: str,
) -> dict[str, Any] | None:
    if not section_number:
        return None

    for h in headings:
        if _section_number_from_title(h["title"]) == section_number:
            return h

    # Fallback for headings whose number is not at the beginning, while still
    # avoiding a broad "4.2" match against a more specific "4.2.2" heading.
    pattern = re.compile(
        rf"(?<![\d.]){re.escape(section_number)}(?![\d.])",
        re.IGNORECASE,
    )
    for h in headings:
        if pattern.search(h["title"]):
            return h
    return None


def _structural_task_split(prompt: str) -> list[str]:
    """Attempt heuristic-based structural splitting for well-structured documents.

    Design philosophy:
    - Prefer leaf-level module sections over broad architectural chapters.
    - When a parent section is a design task AND has sub-modules, prefer the sub-modules.
    - Skip purely descriptive/reference sections (overview, preparation, etc.).
    - Deduplicate: don't emit both a parent and its children.
    """
    headings = _extract_markdown_headings(prompt)
    if len(headings) < 3:
        return [prompt]

    # Strong indicators that a section describes an independent, implementable module
    module_keywords = [
        "模块", "module",
        "ALU", "PC", "寄存器堆", "register file",
        "译码器", "decoder", "编码器", "encoder",
        "多路选择器", "multiplexer", "mux",
        "加法器", "adder", "乘法器", "multiplier",
        "移位器", "shifter",
        "计数器", "counter",
        "前递", "forwarding",
        "冒险检测", "hazard detection",
        "流水线寄存器", "pipeline register",
        "UART", "SPI", "I2C", "GPIO", "FIFO",
        "仲裁器", "arbiter",
    ]
    # Sections that describe design work but may be too broad (parent-level)
    broad_design_keywords = [
        "设计", "实现", "design", "implement",
        "单元", "unit",
        "执行", "execute", "取指", "fetch", "写回", "writeback",
    ]
    # Sections that are NOT design tasks
    skip_keywords = [
        "概述", "概览", "overview", "准备工作", "preparation",
        "附录", "appendix", "参考", "reference", "目录",
        "总结", "summary", "环境", "environment", "工具",
        "tool", "前言", "introduction", "前置知识", "prerequisite",
        "目标", "objective", "架构详解", "architecture",
        "指令格式", "instruction format", "指令集", "instruction set",
        "数据通路图", "datapath diagram", "开发板", "board",
        "编译", "compile", "仿真", "simulation", "验证", "verification",
        "综合", "synthesis", "FPGA", "运行", "run",
    ]

    # Classify headings
    module_candidates: list[dict[str, Any]] = []  # strong: likely leaf modules
    broad_candidates: list[dict[str, Any]] = []   # weak: design sections but may be too broad

    for h in headings:
        title_lower = h["title"].lower()

        # Skip document title (first level-1 heading)
        if h["level"] == 1 and h is headings[0]:
            continue

        # Skip descriptive/reference sections
        if any(sk.lower() in title_lower for sk in skip_keywords):
            continue

        # Classify into strong module or broad design
        has_verilog_module = _section_has_verilog_module(prompt, h)
        if has_verilog_module or any(mk.lower() in title_lower for mk in module_keywords):
            module_candidates.append(h)
        elif any(dk.lower() in title_lower for dk in broad_design_keywords):
            broad_candidates.append(h)

    concrete_module_candidates = [
        h for h in module_candidates
        if h["level"] >= 3 and _section_has_verilog_module(prompt, h)
    ]
    if len(concrete_module_candidates) >= 2:
        task_headings = _leaf_headings(concrete_module_candidates)
        return _build_tasks_from_headings(prompt, task_headings, headings)

    # Deduplication: if a broad candidate has module_candidate children,
    # prefer the children (leaf modules over parent chapters).
    child_of_broad: set[int] = set()  # module indices that are children of a broad section

    for bi, broad in enumerate(broad_candidates):
        for mi, mod in enumerate(module_candidates):
            if mod["start"] > broad["start"] and (
                broad["level"] < mod["level"]
            ):
                # Check if broad is the immediate parent (no other broad in between)
                child_of_broad.add(mi)

    # Build final task list: prefer module candidates, add broad ones only if
    # they don't have children that are already included.
    task_headings: list[dict[str, Any]] = []

    # Add module candidates
    for i, h in enumerate(module_candidates):
        task_headings.append(h)

    # Add broad candidates only if they have NO child modules already included
    for h in broad_candidates:
        has_children = False
        for mi in child_of_broad:
            if module_candidates[mi]["start"] > h["start"] and module_candidates[mi]["level"] > h["level"]:
                has_children = True
                break
        if not has_children:
            task_headings.append(h)

    if len(task_headings) < 2:
        return [prompt]

    # Deduplicate overlapping sections: remove parent sections whose children
    # are already included as independent tasks.
    task_headings.sort(key=lambda h: h["start"])
    filtered: list[dict[str, Any]] = []
    for h in task_headings:
        # Check if this heading is an ancestor of any already-included heading
        is_ancestor = False
        for added in filtered:
            if (
                h["start"] < added["start"]
                and h["level"] < added["level"]
            ):
                is_ancestor = True
                break
        if not is_ancestor:
            filtered.append(h)

    # Second pass (reverse): remove parent headings whose children are all included.
    # This catches parents that were added before their children.
    final_headings: list[dict[str, Any]] = []
    child_starts: set[int] = set()
    for i, parent in enumerate(filtered):
        for j, child in enumerate(filtered):
            if i != j and parent["start"] < child["start"] and parent["level"] < child["level"]:
                child_starts.add(j)
    for i, h in enumerate(filtered):
        is_pure_parent = False
        for j, child in enumerate(filtered):
            if i != j and h["start"] < child["start"] and h["level"] < child["level"]:
                is_pure_parent = True
                break
        if not is_pure_parent or i in child_starts:
            final_headings.append(h)
        else:
            # Skip this heading because ALL its sub-sections are already included
            pass

    if len(final_headings) < 2:
        return [prompt]

    return _build_tasks_from_headings(prompt, final_headings, headings)


def _leaf_headings(headings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sorted_headings = sorted(headings, key=lambda h: h["start"])
    leaves: list[dict[str, Any]] = []
    for index, heading in enumerate(sorted_headings):
        has_child = False
        for other in sorted_headings[index + 1:]:
            if other["level"] <= heading["level"]:
                break
            has_child = True
            break
        if not has_child:
            leaves.append(heading)
    return leaves


def _build_tasks_from_headings(
    prompt: str,
    task_headings: list[dict[str, Any]],
    all_headings: list[dict[str, Any]],
) -> list[str]:
    if len(task_headings) < 2:
        return [prompt]

    tasks = []
    for h in task_headings:
        section_content = _extract_section_content(prompt, h["title"])
        if section_content:
            content_preview = section_content[:3000]
            if len(section_content) > 3000:
                content_preview += "\n\n[... section truncated ...]"
            task = (
                f"Design task from document section '{h['title']}':\n"
                f"Implement the HDL design described in this section of the reference document.\n\n"
                f"--- Section Content ---\n{content_preview}"
            )
        else:
            task = f"Implement the HDL design for: {h['title']}"
        tasks.append(task)

    logger.info(
        "Structural split: identified %d design-task sections out of %d headings.",
        len(tasks), len(all_headings),
    )
    return tasks


def analyze_and_split_tasks(prompt: str) -> list[str]:
    """Analyze prompt and split into independent subtasks if applicable.

    For structured Markdown documents: sends only the extracted heading outline
    to the LLM, then enriches each selected task with its matching section body.
    For unstructured small prompts (< 12000 chars): sends the full prompt to the
    LLM for analysis. For large unstructured prompts: falls back to structural or
    single-task handling instead of sending the full text.
    """
    headings = _extract_markdown_headings(prompt)
    is_structured_markdown = len(headings) >= STRUCTURED_MARKDOWN_MIN_HEADINGS

    if is_structured_markdown:
        logger.info(
            "Prompt contains %d markdown headings; using outline-based task splitting.",
            len(headings),
        )
        try:
            outline = _build_outline_summary(prompt)
            tasks = _call_llm_split(outline, _get_llm_model())
            if len(tasks) > 1:
                logger.info(
                    "LLM outline-based split produced %d tasks from structured document.",
                    len(tasks),
                )
                return [_enrich_task_with_context(prompt, task) for task in tasks]
        except Exception as e:
            logger.warning("LLM outline-based split failed: %s. Trying structural split.", e)

        try:
            structural_tasks = _structural_task_split(prompt)
            if len(structural_tasks) > 1:
                logger.info(
                    "Structurally split markdown document into %d independent design tasks.",
                    len(structural_tasks),
                )
                return structural_tasks
        except Exception as e:
            logger.warning("Structural split failed: %s.", e)

        if len(prompt) > LARGE_PROMPT_THRESHOLD:
            logger.warning(
                "Large structured document (%d chars) could not be split into subtasks. "
                "Treating as a single task.",
                len(prompt),
            )
            return [prompt]

    if len(prompt) <= LARGE_PROMPT_THRESHOLD:
        try:
            return _call_llm_split(prompt, _get_llm_model())
        except Exception as e:
            logger.error("Task division failed: %s. Fallback to original prompt.", e)
            return [prompt]

    # Large prompt path
    logger.info(
        "Prompt is %d chars (threshold: %d), using structural analysis for task splitting.",
        len(prompt), LARGE_PROMPT_THRESHOLD,
    )

    # Step 1: Try LLM on the document outline (more intelligent than heuristics)
    try:
        outline = _build_outline_summary(prompt)
        tasks = _call_llm_split(outline, _get_llm_model())
        if len(tasks) > 1:
            logger.info(
                "LLM outline-based split produced %d tasks from large document.",
                len(tasks),
            )
            # Enrich each task with relevant document section content
            enriched = [_enrich_task_with_context(prompt, t) for t in tasks]
            return enriched
    except Exception as e:
        logger.warning("LLM outline-based split failed: %s. Trying structural split.", e)

    # Step 2: Fall back to structural (heuristic) splitting
    try:
        structural_tasks = _structural_task_split(prompt)
        if len(structural_tasks) > 1:
            logger.info(
                "Structurally split large document into %d independent design tasks.",
                len(structural_tasks),
            )
            return structural_tasks
    except Exception as e:
        logger.warning("Structural split failed: %s. Trying single-task fallback.", e)

    # Step 3: Single task fallback
    logger.warning(
        "Large document (%d chars) could not be split into subtasks. "
        "Treating as a single task.",
        len(prompt),
    )
    return [prompt]


MAX_ENRICHED_PROMPT_BYTES = 9000  # Keep enriched prompts well under orchestrator's 12000 limit


def _enrich_task_with_context(full_doc: str, task_desc: str) -> str:
    """Attach relevant document sections to a task description.

    When the LLM produces a task like 'Design the ALU module',
    this function searches the document for the most relevant section
    and appends it as context.
    """
    headings = _extract_markdown_headings(full_doc)

    # Find the heading that best matches the task description.
    # Uses a mixed tokenizer that handles both Latin \w+ and CJK characters.
    def _tokenize(text: str) -> set[str]:
        tokens: set[str] = set()
        # Match Latin/English words
        for m in re.finditer(r'[a-zA-Z0-9]+', text.lower()):
            tokens.add(m.group())
        # Match CJK characters — only add whole blocks, NOT individual chars,
        # to avoid spurious single-character matches across unrelated headings.
        for m in re.finditer(
            r'[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff\u3040-\u309f\u30a0-\u30ff\uac00-\ud7af]+',
            text.lower(),
        ):
            block = m.group()
            tokens.add(block)
            # Only add individual chars for very short blocks (<=2 chars) to avoid
            # flooding the token set with common characters from slightly longer phrases
            # like "型指令" (3 chars) or "寄存器" (3 chars). These single-char matches
            # cause false positives against unrelated headings.
            if len(block) <= 2:
                for ch in block:
                    tokens.add(ch)
        return tokens

    # ---- Step 0: Direct section lookup ----
    # This handles exact titles generated by the structural splitter and section
    # numbers like 4.2.2 without accidentally falling back to the broader 4.2.
    direct_result = _direct_section_lookup(full_doc, task_desc)
    if direct_result is not None:
        return direct_result

    best_match = None
    best_score = 0
    task_tokens = _tokenize(task_desc)
    if not task_tokens:
        return task_desc

    # Bilingual HDL term mapping: when a task uses English terminology but the
    # document uses Chinese, this allows cross-language matching.
    # Maps English terms -> Chinese equivalents for common HDL concepts.
    HDL_BILINGUAL_MAP: dict[str, set[str]] = {
        "register": {"寄存器", "寄存器堆", "寄存器文件", "reg", "rf"},
        "alu": {"alu", "算术逻辑", "运算"},
        "decoder": {"译码", "译码器", "解码"},
        "encoder": {"编码", "编码器"},
        "hazard": {"冒险", "冲突", "竞争"},
        "forwarding": {"前递", "旁路", "转发", "bypass"},
        "pipeline": {"流水线", "流水"},
        "counter": {"计数器", "计数"},
        "adder": {"加法器", "加法"},
        "multiplier": {"乘法器", "乘法"},
        "shifter": {"移位", "移位器"},
        "multiplexer": {"多路选择器", "选择器", "多路复用", "mux"},
        "branch": {"分支", "跳转"},
        "cache": {"缓存", "高速缓存"},
        "bus": {"总线"},
        "controller": {"控制器", "控制单元"},
        "datapath": {"数据通路", "数据路径"},
        "memory": {"存储器", "存储", "ram", "rom"},
        "instruction": {"指令", "insn"},
        "immediate": {"立即数", "立即"},
        "writeback": {"写回", "回写"},
        "fetch": {"取指", "取值", "if"},
        "execute": {"执行", "ex"},
        "program counter": {"pc", "程序计数器"},
        "register file": {"寄存器堆", "寄存器文件", "regfile"},
        "hazard detection": {"冒险检测", "冲突检测"},
        "forwarding unit": {"前递单元", "旁路单元"},
        "control unit": {"控制单元", "控制器"},
        "data memory": {"数据存储器", "数据内存"},
        "instruction memory": {"指令存储器", "指令内存"},
        "alu control": {"alu控制", "alu控制单元"},
        "main decoder": {"主译码器", "主解码器"},
        "immediate generator": {"立即数生成", "立即数生成器"},
        "pipeline register": {"流水线寄存器", "流水线暂存"},
        "synthesis": {"综合"},
        "simulation": {"仿真", "模拟"},
    }

    # Short module-like tokens (ALU, PC, FIFO, etc.) get extra weight
    strong_tokens = {"alu", "pc", "fifo", "uart", "spi", "i2c", "gpio",
                     "mux", "dma", "pll", "dll", "vco", "adc", "dac",
                     "risc", "cisc", "fpu", "mmu", "tlb", "dsp"}

    # Expand task tokens with bilingual equivalents for cross-language matching.
    # Only add whole CJK phrases, NOT individual characters — single char match
    # on the document title is a common false-positive source.
    task_lower = task_desc.lower()
    for en_term, zh_equivalents in HDL_BILINGUAL_MAP.items():
        if en_term in task_lower:
            for zh in zh_equivalents:
                task_tokens.add(zh)
                # Only add individual chars from short terms (<=2 chars)
                # to avoid the "器"/"计" single-char matches on unrelated headings.
                if len(zh) <= 2:
                    for ch in zh:
                        if '\u4e00' <= ch <= '\u9fff':
                            task_tokens.add(ch)

    for h in headings:
        title_tokens = _tokenize(h["title"])
        if not title_tokens:
            continue
        overlap = len(title_tokens & task_tokens)

        # CJK substring matching: when a task's CJK token is a substring of a
        # heading's CJK block (or vice versa), count it as a match. This handles
        # cases like "控制单元" ⊆ "主控制单元模块".
        task_cjk = {t for t in task_tokens if any('\u4e00' <= c <= '\u9fff' for c in t)}
        title_cjk = {t for t in title_tokens if any('\u4e00' <= c <= '\u9fff' for c in t)}
        for tc in task_cjk:
            for hc in title_cjk:
                if tc != hc and (tc in hc or hc in tc):
                    overlap += 1  # count substring match the same as exact match

        # Skip headings with no actual content overlap — a positive score from
        # level_bonus alone is not a meaningful match.
        if overlap == 0 and not bool(title_tokens & task_tokens & strong_tokens):
            continue

        strong_match = bool(title_tokens & task_tokens & strong_tokens)

        # Scoring with heading-level preference:
        # - H1/H2 headings get a penalty (they are usually too broad)
        # - Lower-level headings get a bonus (they are more specific)
        if h["level"] <= 1:
            # Document title (H1) — heavy penalty, only match if very strong signal
            if overlap < 4 and not strong_match:
                continue
            level_bonus = -3
        elif h["level"] == 2:
            level_bonus = -1
        else:
            level_bonus = h["level"]  # H3 gets +3, H4 gets +4, etc.

        effective_score = overlap + (2 if strong_match else 0) + level_bonus
        if effective_score > best_score:
            best_score = effective_score
            best_match = h

    if best_match and best_score >= 2:
        section = _extract_section_content(full_doc, best_match["title"])
        if section:
            result = _build_enriched_prompt(task_desc, best_match["title"], section)
            if len(result.encode("utf-8")) > MAX_ENRICHED_PROMPT_BYTES:
                result = _trim_section_for_limit(
                    task_desc, best_match["title"], section, MAX_ENRICHED_PROMPT_BYTES
                )
                # _trim_section_for_limit may return task_desc verbatim when the
                # header alone exceeds the limit. Wrap it with a marker so callers
                # (build_subtask_prompt) can distinguish "matched but too large"
                # from "no match found".
                if result == task_desc:
                    result = (
                        f"{task_desc}\n\n"
                        f"--- Reference: Document section '{best_match['title']}' ---\n"
                        f"(Section content too large to include; "
                        f"use the document reading tools if more context is needed.)"
                    )
            return result
        # Heading matched but section extraction returned empty.
        # Return a marker so callers know a match was found.
        return (
            f"{task_desc}\n\n"
            f"--- Reference: Document section '{best_match['title']}' ---\n"
            f"(Section content could not be extracted.)"
        )

    return task_desc


def _build_enriched_prompt(task_desc: str, heading_title: str, section_content: str) -> str:
    """Build an enriched task prompt with section context."""
    content_preview = section_content[:4000]
    if len(section_content) > 4000:
        content_preview += "\n\n[... section truncated ...]"
    expected_module = extract_expected_module_name(section_content)
    module_line = f"\nRequired top module name: {expected_module}\n" if expected_module else "\n"
    return (
        f"{task_desc}\n\n"
        f"--- Reference: Document section '{heading_title}' ---\n"
        f"{module_line}"
        f"{content_preview}"
    )


def _trim_section_for_limit(
    task_desc: str, heading_title: str, section_content: str, max_bytes: int
) -> str:
    """Aggressively trim section content to fit within max_bytes."""
    header = (
        f"{task_desc}\n\n"
        f"--- Reference: Document section '{heading_title}' ---\n"
    )
    header_bytes = len(header.encode("utf-8"))
    remaining = max_bytes - header_bytes - 50  # safety margin
    if remaining <= 0:
        # Header alone is too large — return minimal enriched form so callers
        # can distinguish from "no match found".
        return (
            f"{task_desc[:500]}\n\n"
            f"--- Reference: Document section '{heading_title}' ---\n"
            f"(Prompt too large to embed section content; "
            f"use document reading tools if more details are needed.)"
        )

    # Extract code blocks first (they are most valuable for HDL generation)
    code_blocks = re.findall(r'```[\s\S]*?```', section_content)
    code_text = "\n\n".join(code_blocks)
    if code_text:
        code_bytes = len(("\n\nKey code from section:\n" + code_text).encode("utf-8"))
        if code_bytes <= remaining:
            return header + "\nKey code from section:\n" + code_text

    # Fall back to truncating first N chars
    truncated = section_content[:max(500, remaining)]
    # Try to break at a paragraph boundary
    last_para = truncated.rfind("\n\n")
    if last_para > 200:
        truncated = truncated[:last_para]
    return header + truncated + "\n\n[... section truncated to fit prompt limit ...]"


def _direct_section_lookup(full_doc: str, task_text: str) -> str | None:
    """Look up a document section by explicit title or dotted section number.

    Returns the enriched prompt string, or None if no section reference was found
    or the section could not be extracted.
    """
    task_body = _strip_embedded_context(task_text)
    headings = _extract_markdown_headings(full_doc)
    if not headings:
        return None

    target = _find_heading_by_title(headings, _extract_declared_section_title(task_body))
    if target is None:
        for section_number in _extract_section_numbers(task_body):
            target = _find_heading_by_section_number(headings, section_number)
            if target is not None:
                break

    if target is None:
        return None

    section = _extract_section_content(full_doc, target["title"])
    if not section:
        return None

    result = _build_enriched_prompt(task_text, target["title"], section)
    if len(result.encode("utf-8")) > MAX_ENRICHED_PROMPT_BYTES:
        result = _trim_section_for_limit(task_text, target["title"], section, MAX_ENRICHED_PROMPT_BYTES)
        # Ensure result differs from bare task_text so callers can detect success
        if result == task_text:
            result = (
                f"{task_text}\n\n"
                f"--- Reference: Document section '{target['title']}' ---\n"
                f"(Section content too large; use document reading tools if needed.)"
            )
    return result


def build_subtask_prompt(full_doc: str, task_desc: str) -> str:
    """Build a complete subtask prompt that includes both the task direction
    and the relevant context from the original reference document.

    This is the recommended way to construct subtask prompts so that each
    subtask pipeline has the context it needs without carrying the entire
    original document.
    """
    # If the task_desc already contains reference content (from a prior enrichment
    # in analyze_and_split_tasks or from _structural_task_split), don't re-enrich.
    if _has_embedded_context(task_desc):
        prompt_bytes = len(task_desc.encode("utf-8"))
        if prompt_bytes <= MAX_ENRICHED_PROMPT_BYTES:
            return task_desc
        # Too large — strip embedded content and re-enrich from scratch.
        task_only = _strip_embedded_context(task_desc)
        direct_result = _direct_section_lookup(full_doc, task_only)
        if direct_result is not None:
            return direct_result
        return _enrich_task_with_context(full_doc, task_only)

    # ---- Fail-safe: direct section lookup ----
    direct_result = _direct_section_lookup(full_doc, task_desc)
    if direct_result is not None:
        return direct_result

    enriched = _enrich_task_with_context(full_doc, task_desc)
    if enriched != task_desc:
        return enriched

    # No relevant section found — embed a summary instead
    headings = _extract_markdown_headings(full_doc)
    if headings:
        outline_lines = ["Document context (outline):"]
        for h in headings[:30]:
            indent = "  " * (h["level"] - 1)
            outline_lines.append(f"{indent}- {h['title']}")
        result = f"{task_desc}\n\n" + "\n".join(outline_lines)
        if len(result.encode("utf-8")) > LARGE_PROMPT_THRESHOLD:
            result = result[:LARGE_PROMPT_THRESHOLD] + "\n\n[... outline truncated ...]"
        return result

    # Last resort: truncate the document
    limit = LARGE_PROMPT_THRESHOLD - len(task_desc.encode("utf-8")) - 100
    if limit <= 0:
        limit = 2000
    doc_preview = full_doc[:limit]
    if len(full_doc) > limit:
        doc_preview += "\n\n[... full document available at original path ...]"
    return f"{task_desc}\n\nReference document (truncated):\n{doc_preview}"
