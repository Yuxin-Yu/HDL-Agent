"""Prompt entry helpers, including MinerU-based document extraction."""

from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


DOCUMENT_SUFFIXES = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".webp",
    ".gif",
    ".tiff",
    ".jp2",
}


@dataclass(frozen=True)
class MinerUPromptOptions:
    backend: str = "pipeline"
    method: str = "auto"
    language: str = "ch"
    max_chars: int = 12000


class MinerUPromptExtractor:
    """Extract prompt text from PDF/image files via local MinerU code."""

    def __init__(self, output_root: Path, options: MinerUPromptOptions) -> None:
        self.output_root = output_root
        self.options = options

    @staticmethod
    def is_document(path: Path) -> bool:
        return path.suffix.lower() in DOCUMENT_SUFFIXES

    def extract_prompt(self, source_path: Path) -> str:
        source_path = source_path.expanduser().resolve()
        do_parse, read_fn = self._load_mineru_common()

        digest = hashlib.sha1(str(source_path).encode("utf-8")).hexdigest()[:12]
        job_dir = self.output_root / "mineru_prompt" / f"{source_path.stem}_{digest}"
        file_name = source_path.stem
        file_bytes = read_fn(source_path)

        do_parse(
            output_dir=str(job_dir),
            pdf_file_names=[file_name],
            pdf_bytes_list=[file_bytes],
            p_lang_list=[self.options.language],
            backend=self.options.backend,
            parse_method=self.options.method,
            formula_enable=False,
            table_enable=False,
            f_draw_layout_bbox=False,
            f_draw_span_bbox=False,
            f_dump_md=True,
            f_dump_middle_json=False,
            f_dump_model_output=False,
            f_dump_orig_pdf=False,
            f_dump_content_list=False,
        )

        markdown_path = self._find_markdown_path(job_dir=job_dir, file_name=file_name)
        markdown_text = markdown_path.read_text(encoding="utf-8").strip()
        if not markdown_text:
            raise RuntimeError(f"MinerU produced empty markdown for: {source_path}")

        cleaned_text = self._clean_markdown(markdown_text)
        trimmed = cleaned_text[: self.options.max_chars].strip()
        if len(cleaned_text) > self.options.max_chars:
            trimmed = f"{trimmed}\n\n[TRUNCATED: prompt entry capped at {self.options.max_chars} chars]"
        return trimmed

    def _find_markdown_path(self, job_dir: Path, file_name: str) -> Path:
        expected_suffixes = [
            f"{file_name}/vlm/{file_name}.md",
            f"{file_name}/{self.options.method}/{file_name}.md",
            f"{file_name}/hybrid_{self.options.method}/{file_name}.md",
        ]
        for rel_path in expected_suffixes:
            md_path = job_dir / rel_path
            if md_path.exists():
                return md_path

        candidates = sorted(job_dir.rglob(f"{file_name}.md"))
        if candidates:
            return candidates[0]
        raise FileNotFoundError(f"Cannot find MinerU markdown output under: {job_dir}")

    @staticmethod
    def _clean_markdown(content: str) -> str:
        # Remove image links so they do not pollute downstream prompt parsing.
        content = re.sub(r"!\[[^\]]*]\([^)]*\)", "", content)
        content = re.sub(r"<img\b[^>]*>", "", content, flags=re.I)
        content = re.sub(r"\n{3,}", "\n\n", content)
        return content.strip()

    def _load_mineru_common(self) -> tuple[Callable, Callable]:
        project_root = Path(__file__).resolve().parents[2]
        mineru_root = project_root / "MinerU"
        if not mineru_root.exists():
            raise RuntimeError(f"MinerU directory not found: {mineru_root}")

        mineru_path = str(mineru_root)
        if mineru_path not in sys.path:
            sys.path.insert(0, mineru_path)

        try:
            from mineru.cli.common import do_parse, read_fn  # type: ignore[import-not-found]
        except Exception as exc:
            raise RuntimeError(
                "Failed to import MinerU runtime. Install MinerU deps first, for example:\n"
                "  cd MinerU && uv pip install -e .[all]"
            ) from exc

        return do_parse, read_fn
