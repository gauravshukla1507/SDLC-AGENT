"""Windows behaviour of tool launching, checked on any OS by simulating Windows path lookup."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import stacks  # noqa: E402
from core import proc  # noqa: E402
from core.adapters import AdapterSpec, ClaudeCodeAdapter  # noqa: E402


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(proc, "WINDOWS", True)
    return monkeypatch


def test_npm_shims_and_workspace_wrappers_are_resolved(windows, tmp_path):
    windows.setattr(proc.shutil, "which", lambda name, **k: {"npm": r"C:\Program Files\nodejs\npm.CMD"}.get(name))
    assert proc.resolve(["npm", "test"]) == [r"C:\Program Files\nodejs\npm.CMD", "test"]
    (tmp_path / "gradlew.bat").write_text("@echo off")
    assert proc.resolve(["./gradlew", "check"], cwd=tmp_path)[0].endswith("gradlew.bat")
    assert proc.resolve(["tool.py", "x"])[:2] == [proc.python_exe(), "tool.py"]


def test_claude_npm_shim_runs_cli_js_with_node(windows, tmp_path):
    shim = tmp_path / "claude.cmd"
    shim.write_text("@echo off")
    cli = tmp_path / "node_modules" / "@anthropic-ai" / "claude-code" / "cli.js"
    cli.parent.mkdir(parents=True)
    cli.write_text("")
    (tmp_path / "node.exe").write_text("")
    windows.setattr(proc.shutil, "which", lambda name, **k: None)
    launch, limit = proc.claude_command(str(shim))
    assert launch == [str(tmp_path / "node.exe"), str(cli)] and limit == proc.CMDLINE_LIMIT
    cli.unlink()   # no cli.js next to the shim: run the shim, with cmd.exe's shorter limit
    assert proc.claude_command(str(shim)) == ([str(shim)], proc.SHIM_CMDLINE_LIMIT)


def test_long_system_prompt_moves_skills_into_the_prompt(windows, tmp_path, monkeypatch):
    shim = tmp_path / "claude.cmd"
    shim.write_text("@echo off")
    windows.setattr(proc.shutil, "which", lambda name, **k: None)
    monkeypatch.setenv("CLAUDE_CODE_BIN", str(shim))
    adapter = ClaudeCodeAdapter(AdapterSpec(type="claude_code"))
    system = "You are the Test Engineer on the team.\n" + "Duty.\n" * 200 + "\n\n# Company skills\n" + "x" * 20000
    cmd, stdin = adapter.command(system, "the task")
    assert proc.cmdline_length(cmd) <= proc.SHIM_CMDLINE_LIMIT
    assert "You are the Test Engineer " in cmd[cmd.index("--append-system-prompt") + 1]
    assert "# Company skills" in stdin and stdin.endswith("the task")
    short, same = adapter.command("You are the Test Engineer here.", "p")
    assert same == "p" and "You are the Test Engineer here." in short


def test_operator_commands_keep_windows_paths(windows):
    assert stacks.split_cmd(r'"C:\Tools\run tests.cmd" --ci') == [r"C:\Tools\run tests.cmd", "--ci"]
    assert stacks.split_cmd(["a", "b"]) == ["a", "b"]


def test_python_checks_use_the_running_interpreter(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_a():\n    assert True\n")
    _, checks = stacks.checks_for(tmp_path, "verify")
    pytest_check = next(c for c in checks if c.name == "pytest")
    assert pytest_check.cmd[0] == sys.executable


def test_tool_output_with_any_characters_is_decoded(tmp_path):
    res = proc.run([sys.executable, "-c", "import sys; sys.stdout.buffer.write('≥ 85% · ✓ é'.encode('utf-8'))"])
    assert res.stdout == "≥ 85% · ✓ é"
