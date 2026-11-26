"""Executes generated CAD code safely-ish: in a separate process with a timeout.

Note: a subprocess with a timeout protects the app from crashes and endless
loops, but it is not a security sandbox. For a hosted multi-user version,
run this step in a container with no network and a read-only filesystem.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

_EXEC_SCRIPT = Path(__file__).with_name("_exec_cad.py")
_FORBIDDEN = ("import os", "import subprocess", "import socket", "import shutil", "open(", "__import__", "eval(", "exec(")


@dataclass
class RunResult:
    ok: bool
    error: str = ""
    step_path: Path | None = None
    stl_path: Path | None = None
    bbox: dict | None = None
    volume: float = 0.0
    is_assembly: bool = False
    parts: list[dict] = field(default_factory=list)  # name, file, volume, bbox, color
    interferences: list[dict] = field(default_factory=list)

    @property
    def folder(self) -> Path | None:
        return self.step_path.parent if self.step_path else None

    def part_stl_paths(self) -> list[Path]:
        return [self.folder / p["file"] for p in self.parts]

    def summary(self) -> str:
        """Short text description of the parts, for the review prompt."""
        if len(self.parts) <= 1:
            return "1 part."
        lines = [f"{len(self.parts)} parts:"]
        lines += [f"- {p['name']}: {p['bbox']['x']} x {p['bbox']['y']} x {p['bbox']['z']} mm, "
                  f"{p['volume']:.0f} mm^3" for p in self.parts]
        if self.interferences:
            lines.append("Overlapping parts (interference):")
            lines += [f"- {i['a']} and {i['b']}: {i['volume']:.1f} mm^3" for i in self.interferences]
        else:
            lines.append("No parts overlap.")
        return "\n".join(lines)


def _clean_traceback(stderr: str) -> str:
    """Keep the useful tail of the traceback - the model doesn't need wrapper frames."""
    lines = stderr.strip().splitlines()
    return "\n".join(lines[-25:])


def run_cad_code(code: str, out_dir: Path, timeout_s: int = 180) -> RunResult:
    if out_dir.exists():
        shutil.rmtree(out_dir / "parts", ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    script = out_dir / "model.py"
    script.write_text(code, encoding="utf-8")

    for bad in _FORBIDDEN:
        if bad in code:
            return RunResult(ok=False, error=f"The script uses `{bad.strip('(')}`, which is not allowed. Only cadquery and math may be used.")

    try:
        proc = subprocess.run(
            [sys.executable, str(_EXEC_SCRIPT), str(script), str(out_dir)],
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return RunResult(ok=False, error=f"The script took longer than {timeout_s} s and was stopped.")

    if proc.returncode != 0:
        return RunResult(ok=False, error=_clean_traceback(proc.stderr) or "Unknown error")

    info = json.loads((out_dir / "info.json").read_text())
    return RunResult(
        ok=True,
        step_path=out_dir / "model.step",
        stl_path=out_dir / "model.stl",
        bbox=info["bbox"],
        volume=info["volume"],
        is_assembly=info["is_assembly"],
        parts=info["parts"],
        interferences=info["interferences"],
    )
