"""Terminal status board for dual-pane run visibility."""

from __future__ import annotations

import io
import os
import re
import shutil
import select
import sys
import termios
import threading
import time
import tty
from collections import deque
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass
from typing import Any

from rich.align import Align
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text


ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


class _PanelStream(io.TextIOBase):
    def __init__(self, sink: "RunStatusBoard") -> None:
        self._sink = sink
        self._buffer = ""

    def write(self, data: str) -> int:
        if not data:
            return 0
        # Treat '\r' as line boundaries as well because many CLI tools update
        # progress with carriage-return based output.
        self._buffer += data.replace("\r", "\n")
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._sink.append_log(line)
        return len(data)

    def flush(self) -> None:
        if self._buffer:
            self._sink.append_log(self._buffer)
            self._buffer = ""


@dataclass
class _RunInfo:
    prompt_count: int
    run_id: str = "-"
    output_dir: str = "-"
    current_prompt: int = 0
    max_iterations: int = 3
    current_iteration: int = 0
    hdl_target: str = "spinalhdl"
    verilator_syntax: bool = True
    verilator_simulation: bool = True
    current_agent: str = "-"
    current_step: str = "Idle"
    run_status: str = "idle"
    mcp_ok: bool | None = None
    mcp_protocol: str = "local"
    mcp_message: str = "Not attempted"
    mcp_endpoint: str = "-"
    last_error: str = ""


class RunStatusBoard:
    """Render a split terminal view: logs(left) + status(right)."""

    def __init__(
        self,
        enabled: bool,
        prompt_count: int,
        max_iterations: int,
        hdl_target: str,
        verilator_syntax: bool,
        verilator_simulation: bool,
    ) -> None:
        self.enabled = bool(enabled)
        self.logs: deque[str] = deque(maxlen=300)
        self.info = _RunInfo(
            prompt_count=prompt_count,
            max_iterations=max_iterations,
            hdl_target=hdl_target,
            verilator_syntax=verilator_syntax,
            verilator_simulation=verilator_simulation,
        )
        self._console: Console | None = None
        self._live: Live | None = None
        self._stdout_cm = None
        self._stderr_cm = None
        self._stdout_stream = _PanelStream(self)
        self._stderr_stream = _PanelStream(self)
        self._last_refresh = 0.0
        self._follow_tail = True
        self._scroll_top = 0
        self._visible_lines = 18
        self._input_thread: threading.Thread | None = None
        self._stop_input = threading.Event()
        self._stdin_fd: int | None = None
        self._stdin_termios = None
        self._pulse_thread: threading.Thread | None = None
        self._stop_pulse = threading.Event()
        self._render_lock = threading.Lock()

    def __enter__(self) -> "RunStatusBoard":
        if not self.enabled or not getattr(sys.__stdout__, "isatty", lambda: False)():
            self.enabled = False
            return self

        self._console = Console(file=sys.__stdout__, force_terminal=True, soft_wrap=True)
        self._live = Live(
            self._render_layout(),
            console=self._console,
            refresh_per_second=8,
            screen=True,
            transient=False,
        )
        self._live.__enter__()
        self._stdout_cm = redirect_stdout(self._stdout_stream)
        self._stderr_cm = redirect_stderr(self._stderr_stream)
        self._stdout_cm.__enter__()
        self._stderr_cm.__enter__()
        self._start_input_listener()
        self._start_pulse_refresher()
        self._refresh(force=True)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if not self.enabled:
            return
        self._stop_pulse_refresher()
        self._stop_input_listener()
        self._stdout_stream.flush()
        self._stderr_stream.flush()
        if self._stderr_cm is not None:
            self._stderr_cm.__exit__(exc_type, exc, tb)
        if self._stdout_cm is not None:
            self._stdout_cm.__exit__(exc_type, exc, tb)
        if self._live is not None:
            self._refresh(force=True)
            self._live.__exit__(exc_type, exc, tb)

    def append_log(self, line: str) -> None:
        clean = ANSI_ESCAPE_RE.sub("", line).rstrip("\r")
        self.logs.append(clean)
        if self._follow_tail:
            self._scroll_to_end()
        self._refresh()

    def set_prompt_progress(self, current_prompt: int) -> None:
        self.info.current_prompt = current_prompt
        self._refresh(force=True)

    def set_step(self, step: str, agent: str = "-") -> None:
        self.info.current_step = step
        self.info.current_agent = agent or "-"
        self._refresh(force=True)

    def mark_prompt_done(self, success: bool, iterations: int) -> None:
        self.info.current_iteration = iterations
        self.info.run_status = "success" if success else "failed"
        self._refresh(force=True)

    def on_orchestrator_event(self, event: str, payload: dict[str, Any]) -> None:
        if event == "run_start":
            self.info.run_status = "running"
            self.info.run_id = str(payload.get("run_id", self.info.run_id))
            self.info.output_dir = str(payload.get("output_dir", self.info.output_dir))
        elif event == "step":
            self.info.current_step = str(payload.get("step", self.info.current_step))
            self.info.current_agent = str(payload.get("agent", self.info.current_agent))
            self.info.run_status = "running"
        elif event == "iteration_start":
            self.info.current_iteration = int(payload.get("iteration", self.info.current_iteration))
            self.info.run_status = "running"
        elif event == "mcp_status":
            raw_ok = payload.get("ok")
            self.info.mcp_ok = bool(raw_ok) if raw_ok is not None else None
            self.info.mcp_protocol = str(payload.get("protocol", self.info.mcp_protocol))
            self.info.mcp_message = str(payload.get("message", self.info.mcp_message))
            self.info.mcp_endpoint = str(payload.get("endpoint", self.info.mcp_endpoint))
        elif event == "iteration_failed":
            self.info.run_status = "running"
            self.info.last_error = str(payload.get("error", ""))[:160]
        elif event == "iteration_passed":
            self.info.run_status = "running"
        elif event == "run_success":
            self.info.run_status = "success"
        elif event == "run_failed":
            self.info.run_status = "failed"
            self.info.last_error = str(payload.get("feedback", ""))[:160]
        self._refresh(force=True)

    def _render_layout(self) -> Layout:
        layout = Layout()
        layout.split_row(
            Layout(name="logs", ratio=3),
            Layout(name="status", ratio=1),
        )
        log_text = Text(self._render_log_text(), no_wrap=False)
        log_view = Align.center(log_text, vertical="top")
        layout["logs"].update(Panel(log_view, title="Execution Log", border_style="cyan"))
        layout["status"].update(self._render_status_panel())
        return layout

    def _render_log_text(self) -> str:
        if not self.logs:
            return "Waiting for logs..."
        # Keep the left panel naturally scrolling by rendering only the tail.
        term_lines = 24
        if self._console is not None:
            term_lines = self._console.size.height
        else:
            term_lines = shutil.get_terminal_size((120, 24)).lines
        self._visible_lines = max(10, term_lines - 8)
        total = len(self.logs)
        max_top = max(0, total - self._visible_lines)
        if self._follow_tail:
            self._scroll_top = max_top
        else:
            self._scroll_top = max(0, min(self._scroll_top, max_top))
        view = list(self.logs)[self._scroll_top: self._scroll_top + self._visible_lines]
        hint = "Scroll: Up/Down PgUp/PgDn Home/End"
        if not self._follow_tail:
            hint += " | Fixed view"
        return "\n".join(view + ["", hint])

    def _render_status_panel(self) -> Panel:
        table = Table.grid(padding=(0, 1))
        table.add_column(style="bold cyan", no_wrap=True)
        table.add_column(style="white")

        run_icon = {"idle": "⏳", "running": "🔄", "success": "✅", "failed": "❌"}.get(self.info.run_status, "⏳")
        mcp_icon = "⏳" if self.info.mcp_ok is None else ("✅" if self.info.mcp_ok else "❌")
        pulse_on = int(time.monotonic() * 2.2) % 2 == 0
        step_icon = "●" if pulse_on else "○"
        if self.info.run_status == "running":
            step_value = f"[bold {'bright_yellow' if pulse_on else 'yellow'}]{step_icon} {self.info.current_step}[/]"
        else:
            step_value = self.info.current_step

        table.add_row("Run", f"{run_icon} {self.info.run_status}")
        table.add_row("Run ID", self.info.run_id)
        table.add_row("Prompt", f"{self.info.current_prompt}/{self.info.prompt_count}")
        table.add_row("Iteration", f"{self.info.current_iteration}/{self.info.max_iterations}")
        table.add_row("HDL", self.info.hdl_target)
        table.add_row("Syntax", "ON" if self.info.verilator_syntax else "OFF")
        table.add_row("Sim", "ON" if self.info.verilator_simulation else "OFF")
        table.add_row("MCP", f"{mcp_icon} {self.info.mcp_protocol}")
        table.add_row("Agent", self.info.current_agent)
        table.add_row("Step", step_value)
        table.add_row("Output", self.info.output_dir)
        table.add_row("MCP Msg", self.info.mcp_message)
        table.add_row("MCP URL", self.info.mcp_endpoint)
        if self.info.last_error:
            table.add_row("Error", self.info.last_error)
        return Panel(table, title="HDLAgent Status", border_style="green")

    def _refresh(self, force: bool = False) -> None:
        if not self.enabled or self._live is None:
            return
        now = time.monotonic()
        if not force and (now - self._last_refresh) < 0.08:
            return
        with self._render_lock:
            self._live.update(self._render_layout(), refresh=True)
            self._last_refresh = now

    def _scroll_to_end(self) -> None:
        self._follow_tail = True
        self._scroll_top = max(0, len(self.logs) - self._visible_lines)

    def _scroll_by(self, delta: int) -> None:
        total = len(self.logs)
        max_top = max(0, total - self._visible_lines)
        if delta < 0 and self._follow_tail:
            self._follow_tail = False
            self._scroll_top = max_top
        self._scroll_top = max(0, min(self._scroll_top + delta, max_top))
        if self._scroll_top >= max_top:
            self._follow_tail = True
        self._refresh(force=True)

    def _start_input_listener(self) -> None:
        if not getattr(sys.stdin, "isatty", lambda: False)():
            return
        try:
            fd = sys.stdin.fileno()
            self._stdin_termios = termios.tcgetattr(fd)
            tty.setcbreak(fd)
            self._stdin_fd = fd
        except Exception:
            self._stdin_fd = None
            self._stdin_termios = None
            return
        self._stop_input.clear()
        self._input_thread = threading.Thread(target=self._input_loop, daemon=True)
        self._input_thread.start()

    def _start_pulse_refresher(self) -> None:
        self._stop_pulse.clear()
        self._pulse_thread = threading.Thread(target=self._pulse_loop, daemon=True)
        self._pulse_thread.start()

    def _stop_input_listener(self) -> None:
        self._stop_input.set()
        if self._input_thread is not None:
            self._input_thread.join(timeout=0.3)
            self._input_thread = None
        if self._stdin_fd is not None and self._stdin_termios is not None:
            try:
                termios.tcsetattr(self._stdin_fd, termios.TCSADRAIN, self._stdin_termios)
            except Exception:
                pass
        self._stdin_fd = None
        self._stdin_termios = None

    def _stop_pulse_refresher(self) -> None:
        self._stop_pulse.set()
        if self._pulse_thread is not None:
            self._pulse_thread.join(timeout=0.3)
            self._pulse_thread = None

    def _input_loop(self) -> None:
        while not self._stop_input.is_set():
            if self._stdin_fd is None:
                return
            try:
                ready, _, _ = select.select([self._stdin_fd], [], [], 0.1)
            except Exception:
                return
            if not ready:
                continue
            key = self._read_key_sequence()
            if not key:
                continue
            self._handle_key(key)

    def _pulse_loop(self) -> None:
        while not self._stop_pulse.is_set():
            # Keep Step pulse alive even when no new logs/events are emitted.
            if self.info.run_status == "running":
                self._refresh(force=True)
                time.sleep(0.18)
            else:
                time.sleep(0.25)

    def _read_key_sequence(self) -> str:
        if self._stdin_fd is None:
            return ""
        try:
            ch = os.read(self._stdin_fd, 1).decode(errors="ignore")
        except Exception:
            return ""
        if ch != "\x1b":
            return ch
        seq = ch
        deadline = time.monotonic() + 0.02
        while time.monotonic() < deadline:
            try:
                ready, _, _ = select.select([self._stdin_fd], [], [], 0.005)
            except Exception:
                break
            if not ready:
                break
            try:
                nxt = os.read(self._stdin_fd, 1).decode(errors="ignore")
            except Exception:
                break
            if not nxt:
                break
            seq += nxt
        return seq

    def _handle_key(self, key: str) -> None:
        up = {"\x1b[A", "k"}
        down = {"\x1b[B", "j"}
        page_up = {"\x1b[5~", "u"}
        page_down = {"\x1b[6~", "d"}
        home = {"\x1b[H", "\x1b[1~", "g"}
        end = {"\x1b[F", "\x1b[4~", "G"}

        if key in up:
            self._scroll_by(-1)
            return
        if key in down:
            self._scroll_by(1)
            return
        if key in page_up:
            self._scroll_by(-(max(1, self._visible_lines - 2)))
            return
        if key in page_down:
            self._scroll_by(max(1, self._visible_lines - 2))
            return
        if key in home:
            self._follow_tail = False
            self._scroll_top = 0
            self._refresh(force=True)
            return
        if key in end:
            self._scroll_to_end()
            self._refresh(force=True)
