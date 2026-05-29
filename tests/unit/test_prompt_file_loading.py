from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.main import _extract_prompts_from_file


class PromptFileLoadingTest(unittest.TestCase):
    def test_markdown_file_is_not_split_on_horizontal_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_path = Path(tmpdir) / "spec.md"
            prompt_path.write_text("# Spec\n\n---\n\n## 1. Module\n", encoding="utf-8")

            prompts = _extract_prompts_from_file(prompt_path)

        self.assertEqual(len(prompts), 1)
        self.assertIn("---", prompts[0])
        self.assertIn("## 1. Module", prompts[0])


if __name__ == "__main__":
    unittest.main()
