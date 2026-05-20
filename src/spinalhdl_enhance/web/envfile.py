from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class EnvLine:
    kind: str  # "blank" | "comment" | "kv" | "other"
    raw: str
    key: str | None = None
    value: str | None = None


def _split_kv(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped:
        return None
    if stripped.startswith("#"):
        return None
    if "=" not in stripped:
        return None

    # Support "export KEY=VAL" and "KEY=VAL"
    if stripped.startswith("export "):
        stripped = stripped[len("export ") :].lstrip()

    key, value = stripped.split("=", 1)
    key = key.strip()
    value = value.strip()
    if not key:
        return None
    return key, value


def read_env_file(path: Path) -> list[EnvLine]:
    if not path.exists():
        return []
    lines: list[EnvLine] = []
    raw_text = path.read_text(encoding="utf-8", errors="ignore")
    for raw_line in raw_text.splitlines(keepends=False):
        if not raw_line.strip():
            lines.append(EnvLine(kind="blank", raw=raw_line))
            continue
        if raw_line.lstrip().startswith("#"):
            lines.append(EnvLine(kind="comment", raw=raw_line))
            continue
        kv = _split_kv(raw_line)
        if kv is None:
            lines.append(EnvLine(kind="other", raw=raw_line))
            continue
        key, value = kv
        lines.append(EnvLine(kind="kv", raw=raw_line, key=key, value=value))
    return lines


def env_lines_to_dict(lines: list[EnvLine]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in lines:
        if item.kind == "kv" and item.key is not None and item.value is not None:
            out[item.key] = item.value
    return out


def write_env_file(path: Path, updates: dict[str, str]) -> None:
    existing = read_env_file(path)
    remaining = dict(updates)
    rendered: list[str] = []

    for item in existing:
        if item.kind == "kv" and item.key is not None:
            if item.key in remaining:
                rendered.append(f"{item.key}={remaining.pop(item.key)}")
            else:
                rendered.append(item.raw)
        else:
            rendered.append(item.raw)

    # Append new keys deterministically
    for key in sorted(remaining.keys()):
        rendered.append(f"{key}={remaining[key]}")

    path.write_text("\n".join(rendered).rstrip("\n") + "\n", encoding="utf-8")

