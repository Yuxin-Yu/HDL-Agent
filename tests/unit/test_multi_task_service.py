from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


def _load_multi_task_module():
    if "litellm" not in sys.modules:
        litellm = types.ModuleType("litellm")
        litellm.completion = lambda **_: None
        sys.modules["litellm"] = litellm

    project_root = Path(__file__).resolve().parents[2]
    module_path = project_root / "src" / "spinalhdl_enhance" / "services" / "multi_task_service.py"
    spec = importlib.util.spec_from_file_location("multi_task_service_under_test", module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MultiTaskServiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_multi_task_module()
        project_root = Path(__file__).resolve().parents[2]
        cls.riscv_doc = (
            project_root
            / "riscv-v design-add-sim0509"
            / "riscv-v design"
            / "docs"
            / "RISC-V处理器设计指南.md"
        ).read_text(encoding="utf-8")

    def test_subtask_is_not_reenriched_with_parent_section(self) -> None:
        prompt = self.mod.build_subtask_prompt(
            self.riscv_doc,
            "Implement 第4.2.2节 流水线冒险处理详细设计",
        )

        self.assertIn("4.2.2 流水线冒险处理详细设计", prompt)
        self.assertNotIn("Reference: Document section '4.2 流水线数据通路'", prompt)
        self.assertNotIn("Document section '4.2 流水线数据通路'", prompt)

    def test_direct_lookup_uses_longest_dotted_section_number(self) -> None:
        prompt = self.mod.build_subtask_prompt(
            self.riscv_doc,
            "Implement 第4.2.2节 流水线冒险处理详细设计",
        )

        self.assertIn("Reference: Document section '4.2.2 流水线冒险处理详细设计'", prompt)
        self.assertNotIn("Reference: Document section '4.2 流水线数据通路'", prompt)

    def test_direct_lookup_uses_exact_module_section_number(self) -> None:
        prompt = self.mod.build_subtask_prompt(
            self.riscv_doc,
            "Design IMEM. Section: 6.2",
        )

        self.assertIn("Reference: Document section '6.2 指令存储器模块'", prompt)
        self.assertIn("Required top module name: instr_mem", prompt)
        self.assertNotIn("Reference: Document section 'RISC-V处理器从零设计完整指南", prompt)

    def test_structural_split_prefers_concrete_verilog_modules(self) -> None:
        tasks = self.mod._structural_task_split(self.riscv_doc)
        joined_heads = "\n".join(task.splitlines()[0] for task in tasks)

        self.assertIn("6.1 PC（程序计数器）模块", joined_heads)
        self.assertIn("6.2 指令存储器模块", joined_heads)
        self.assertNotIn("5.2 主译码器设计", joined_heads)

    def test_generatedtop_passthrough_is_detected_as_placeholder(self) -> None:
        code = """
module GeneratedTop (
  input  wire [7:0] din,
  output wire [7:0] dout
);
  assign dout = din;
endmodule
"""

        self.assertTrue(self.mod.is_trivial_generatedtop_passthrough(code))


if __name__ == "__main__":
    unittest.main()
