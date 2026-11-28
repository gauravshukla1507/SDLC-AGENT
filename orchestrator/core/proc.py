"""Running external tools the same way on Windows, macOS and Linux.

Windows differences handled here:
- npm, pnpm, yarn, sf, claude (npm install) and PMD are `.cmd`/`.bat` shims. A bare "npm" is not found by
  CreateProcess, so commands are resolved with PATHEXT first (`shutil.which`).
- A `.cmd` shim runs through cmd.exe, which limits the command line to 8,191 characters and re-parses
  characters such as & | < > ^ %. Claude Code's npm shim is therefore bypassed: its `cli.js` is run with node.
- Console tools write in the ANSI code page unless told otherwise; output is decoded as UTF-8 with
  replacement, so a stray character never crashes a run.
- `python3` on Windows is often the Microsoft Store stub; Python checks use the running interpreter.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
# CreateProcess allows 32,767 characters; cmd.exe (for .cmd/.bat) 8,191. Keep a margin.
CMDLINE_LIMIT = 30000
SHIM_CMDLINE_LIMIT = 7500


def python_exe() -> str:
    return sys.executable or ("python" if WINDOWS else "python3")


def is_shim(path: str) -> bool:
    return WINDOWS and Path(path).suffix.lower() in (".cmd", ".bat")


def resolve(cmd: list[str], cwd: str | os.PathLike | None = None) -> list[str]:
    """Make cmd[0] runnable: PATHEXT lookup, workspace-relative wrappers (gradlew.bat), .py scripts."""
    if not cmd:
        return cmd
    exe, rest = str(cmd[0]), list(cmd[1:])
    if exe.endswith(".py"):
        return [python_exe(), exe, *rest]
    if WINDOWS:
        if exe.startswith((".", "/", "\\")):          # workspace wrapper such as ./gradlew -> gradlew.bat
            local = Path(cwd or ".") / exe
            for cand in (Path(str(local) + ".bat"), Path(str(local) + ".cmd"), Path(str(local) + ".exe")):
                if cand.exists():
                    return [str(cand), *rest]
        found = shutil.which(exe)
        if found:
            exe = found
    return [exe, *rest]


def which(tool: str, cwd: str | os.PathLike | None = None) -> str | None:
    if WINDOWS and tool.startswith((".", "/")) and cwd:
        local = Path(cwd) / tool
        for cand in (local.with_suffix(".bat"), local.with_suffix(".cmd"), local):
            if cand.exists():
                return str(cand)
    return shutil.which(tool)


def run(cmd: list[str], cwd=None, input: str | None = None, timeout: float | None = None,  # noqa: A002
        env: dict | None = None) -> subprocess.CompletedProcess:
    """subprocess.run with resolved command, UTF-8 text I/O and no console window on Windows."""
    kwargs = {}
    if WINDOWS:
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(resolve(cmd, cwd), cwd=cwd, input=input, timeout=timeout, env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", **kwargs)


def claude_command(bin_path: str) -> tuple[list[str], int]:
    """How to launch Claude Code, and the longest command line that launch can take.

    On Windows, `npm install -g @anthropic-ai/claude-code` creates claude.cmd; running it would pass the
    agent's system prompt through cmd.exe. The shim's cli.js is run with node instead when it can be found.
    The native installer's claude.exe needs nothing special."""
    if bin_path.endswith(".py"):
        return [python_exe(), bin_path], CMDLINE_LIMIT
    if not is_shim(bin_path):
        return [bin_path], CMDLINE_LIMIT
    base = Path(bin_path).parent
    for script in (base / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js",
                   base.parent / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"):
        if script.exists():
            node = shutil.which("node") or str(base / "node.exe")
            if Path(node).exists() or shutil.which(node):
                return [node, str(script)], CMDLINE_LIMIT
    return [bin_path], SHIM_CMDLINE_LIMIT


def cmdline_length(args: list[str]) -> int:
    return len(subprocess.list2cmdline(args))
