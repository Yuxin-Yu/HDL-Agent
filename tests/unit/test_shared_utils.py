from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.utils.shared import (
    clip_text,
    extract_marked_or_fenced_code,
    extract_module_name,
    extract_ports,
    extract_signal_names,
    resolve_verilog_path,
    sanitize_identifier,
)


class SharedUtilsTest(unittest.TestCase):
    def test_extract_module_name(self) -> None:
        self.assertEqual(extract_module_name("module Counter(); endmodule"), "Counter")
        self.assertEqual(extract_module_name("module top_wrapper(input clk); endmodule"), "top_wrapper")
        self.assertEqual(extract_module_name("just some random text"), "")

    def test_extract_ports(self) -> None:
        code = "module Demo(input wire clk, input wire reset, output reg [7:0] value); endmodule"
        ports = extract_ports(code)
        names = {p["name"] for p in ports}
        self.assertSetEqual(names, {"clk", "reset", "value"})

    def test_extract_ports_with_width(self) -> None:
        code = "module Demo(input wire [7:0] din, output wire [7:0] dout); endmodule"
        ports = extract_ports(code)
        self.assertEqual(len(ports), 2)
        self.assertEqual(ports[0]["width"], "[7:0]")

    def test_extract_ports_deduplicates(self) -> None:
        code = "module Demo(input wire a, output wire a); endmodule"
        ports = extract_ports(code)
        names = [p["name"] for p in ports]
        self.assertEqual(len(names), 1)

    def test_extract_signal_names(self) -> None:
        code = "module Demo(input clk, input rst, output reg [7:0] val); wire internal; endmodule"
        signals = extract_signal_names(code)
        self.assertIn("clk", signals)
        self.assertIn("rst", signals)
        self.assertIn("val", signals)
        self.assertIn("internal", signals)

    def test_sanitize_identifier(self) -> None:
        self.assertEqual(sanitize_identifier("counter_8bit"), "counter_8bit")
        self.assertEqual(sanitize_identifier("8bit_counter"), "_8bit_counter")
        self.assertEqual(sanitize_identifier("bad-name!"), "badname")
        self.assertEqual(sanitize_identifier(""), "GeneratedTop")

    def test_extract_marked_code(self) -> None:
        self.assertEqual(extract_marked_or_fenced_code("[BEGIN]\ncode\n[DONE]"), "code")
        self.assertEqual(extract_marked_or_fenced_code("```verilog\nmodule m();\n```"), "module m();")

    def test_extract_marked_code_last_match(self) -> None:
        text = "[BEGIN]first[DONE]\n[BEGIN]second[DONE]"
        self.assertEqual(extract_marked_or_fenced_code(text), "second")

    def test_extract_fallback_to_raw(self) -> None:
        self.assertEqual(extract_marked_or_fenced_code("plain code"), "plain code")

    def test_clip_text(self) -> None:
        self.assertEqual(clip_text("short", 100), "short")
        self.assertTrue(clip_text("a" * 100, 10).endswith("...[truncated]..."))

    def test_resolve_verilog_path_requested(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vp = Path(tmpdir) / "test.v"
            vp.write_text("", encoding="utf-8")
            result = resolve_verilog_path(Path(tmpdir), vp)
            self.assertEqual(result, vp.resolve())

    def test_resolve_verilog_path_not_found_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            vp = Path(tmpdir) / "does_not_exist.v"
            with self.assertRaises(FileNotFoundError):
                resolve_verilog_path(Path(tmpdir), vp)

    def test_resolve_verilog_path_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out = Path(tmpdir) / "output"
            final_v = out / "final.v"
            final_v.parent.mkdir(parents=True, exist_ok=True)
            final_v.write_text("module M(); endmodule", encoding="utf-8")
            result = resolve_verilog_path(out, None)
            self.assertEqual(result, final_v.resolve())


if __name__ == "__main__":
    unittest.main()
