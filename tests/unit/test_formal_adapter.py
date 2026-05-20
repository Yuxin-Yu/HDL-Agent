from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from spinalhdl_enhance.adapters.formal_adapter import MockFormalAdapter, PropertyCheckRequest
from spinalhdl_enhance.domain.models import PropertySpec


class FormalAdapterTest(unittest.TestCase):
    def test_mock_formal_passes_for_scoped_property(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            verilog_path = Path(tmpdir) / "counter.v"
            verilog_path.write_text(
                "module Counter(input wire clk, input wire reset, output reg [7:0] value); endmodule\n",
                encoding="utf-8",
            )
            result = MockFormalAdapter().run_property_check(
                PropertyCheckRequest(
                    verilog_path=verilog_path,
                    properties=[
                        PropertySpec(
                            property_id="p1",
                            name="reset_clears_outputs",
                            kind="assert",
                            source="rtl",
                            intent="reset clears output",
                            sva_code="always @* if (reset) assert (value == '0);",
                            scope_signals=["reset", "value"],
                            preconditions=[],
                        )
                    ],
                    top_module="Counter",
                )
            )

            self.assertTrue(result.passed)
            self.assertTrue(result.syntax_passed)
            self.assertEqual(result.formal_status, "passed")

    def test_mock_formal_fails_for_missing_signal(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            verilog_path = Path(tmpdir) / "counter.v"
            verilog_path.write_text(
                "module Counter(input wire clk, output reg [7:0] value); endmodule\n",
                encoding="utf-8",
            )
            result = MockFormalAdapter().run_property_check(
                PropertyCheckRequest(
                    verilog_path=verilog_path,
                    properties=[
                        PropertySpec(
                            property_id="p1",
                            name="bad_property",
                            kind="assert",
                            source="rtl",
                            intent="references missing signal",
                            sva_code="always @* assert (missing_sig == 1'b0);",
                            scope_signals=["missing_sig"],
                            preconditions=[],
                        )
                    ],
                    top_module="Counter",
                )
            )

            self.assertFalse(result.passed)
            self.assertIn("bad_property", result.failed_properties)


if __name__ == "__main__":
    unittest.main()
