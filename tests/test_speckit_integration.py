# SPDX-License-Identifier: Apache-2.0
"""End-to-end checks against a real Spec Kit CLI.

Skipped unless `specify` is on PATH or SPECIFY_BIN points at it. CI installs the
pinned Spec Kit release before running this module.
"""

import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from conftest import REPO_ROOT

SPECIFY = os.environ.get("SPECIFY_BIN") or shutil.which("specify")
pytestmark = pytest.mark.skipif(not SPECIFY, reason="Spec Kit CLI (specify) is not installed")


def run(args, cwd, check=True, **kwargs):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", **kwargs)
    if check and result.returncode != 0:
        raise AssertionError(f"{args} failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}")
    return result


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    root = tmp_path_factory.mktemp("speckit")
    run([SPECIFY, "init", "app", "--integration", "claude", "--script", "sh", "--ignore-agent-tools"], root)
    project = root / "app"
    env = {**os.environ, "PATH": f"{Path(SPECIFY).parent}{os.pathsep}{os.environ.get('PATH', '')}"}
    run(["bash", str(REPO_ROOT / "scripts" / "install.sh"), "--local", str(REPO_ROOT)], project, env=env)
    return project


def test_hooks_are_registered(installed):
    text = (installed / ".specify/extensions.yml").read_text(encoding="utf-8")
    for event, command in [
        ("before_specify", "speckit.evergreen.context"),
        ("after_specify", "speckit.evergreen.normalize"),
        ("after_clarify", "speckit.evergreen.normalize"),
        ("before_plan", "speckit.evergreen.context"),
        ("after_plan", "speckit.evergreen.decide"),
        ("after_tasks", "speckit.evergreen.normalize"),
        ("after_constitution", "speckit.evergreen.normalize"),
        ("after_implement", "speckit.evergreen.archive"),
    ]:
        block = text.split(f"  {event}:\n", 1)[1].split("\n  after_", 1)[0].split("\n  before_", 1)[0]
        assert f"command: {command}" in block, event
        assert "optional: false" in block, event


def test_skills_are_rendered(installed):
    skills = installed / ".claude/skills"
    for name in ("context", "normalize", "decide", "archive", "lint", "guard"):
        assert (skills / f"speckit-evergreen-{name}" / "SKILL.md").is_file()
    normalize = (skills / "speckit-evergreen-normalize/SKILL.md").read_text(encoding="utf-8")
    assert ".specify/extensions/evergreen/scripts/bash/evergreen.sh normalize" in normalize


def test_preset_rules_are_composed_into_core_commands(installed):
    skills = installed / ".claude/skills"
    for command in ("specify", "clarify", "plan", "tasks", "implement", "constitution", "converge"):
        text = (skills / f"speckit-{command}" / "SKILL.md").read_text(encoding="utf-8")
        assert "## Evergreen Documentation Rules (sdd-evergreen)" in text, command
    clarify = (skills / "speckit-clarify/SKILL.md").read_text(encoding="utf-8")
    assert "FEATURE_DIR/clarifications.md" in clarify


def test_constitution_template_includes_principle(installed):
    result = run([SPECIFY, "preset", "resolve", "constitution-template"], installed)
    assert "evergreen-writing" in result.stdout


def test_layout_is_scaffolded(installed):
    for path in ("docs/specs/README.md", "docs/decisions/README.md", "docs/history/README.md", "CHANGELOG.md"):
        assert (installed / path).is_file(), path
    assert "<!-- EVERGREEN START -->" in (installed / "CLAUDE.md").read_text(encoding="utf-8")


def test_post_tool_use_guard_through_spec_kit_dispatcher(installed):
    settings = json.loads((installed / ".claude/settings.json").read_text(encoding="utf-8"))
    groups = settings["hooks"]["PostToolUse"]
    group = next(g for g in groups if "speckit.evergreen.guard" in g["hooks"][0]["command"])
    assert group["matcher"] == "Edit|Write|MultiEdit"
    command = group["hooks"][0]["command"]

    target = installed / "docs/specs/payments.md"
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(installed)}

    def fire():
        payload = json.dumps(
            {"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_input": {"file_path": str(target)}}
        )
        return subprocess.run(
            ["sh", "-c", command],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=installed,
        )

    target.write_text("# Payments\n\nThe service now supports refunds.\n", encoding="utf-8")
    blocked = fire()
    assert blocked.returncode == 2, blocked.stderr
    assert "EG003" in blocked.stderr

    target.write_text("# Payments\n\nThe service supports refunds.\n", encoding="utf-8")
    allowed = fire()
    assert allowed.returncode == 0, allowed.stderr


def test_cli_runs_from_installed_location(installed):
    result = run(["bash", ".specify/extensions/evergreen/scripts/bash/evergreen.sh", "lint"], installed)
    assert "0 error(s)" in result.stderr
    result = run([sys.executable, ".specify/extensions/evergreen/scripts/python/evergreen.py", "context"], installed)
    assert "ADR-0000" in result.stdout


def test_release_archives_install(tmp_path):
    run([sys.executable, str(REPO_ROOT / "scripts" / "package.py"), "--out", str(tmp_path / "dist")], REPO_ROOT)
    archives = sorted((tmp_path / "dist").glob("*.zip"))
    assert [a.name.split("-0")[0] for a in archives] == ["sdd-evergreen-extension", "sdd-evergreen-preset"]
    import zipfile

    with zipfile.ZipFile(archives[0]) as archive:
        names = archive.namelist()
    assert "extension.yml" in names and "scripts/python/evergreen.py" in names
    assert not any(name.startswith("tests/") for name in names)


CORE = ("specify", "clarify", "plan", "tasks", "implement", "constitution", "converge")
INSTALLER = (REPO_ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")


def install_env(**extra):
    path = f"{Path(SPECIFY).parent}{os.pathsep}{os.environ.get('PATH', '')}"
    return {**os.environ, "PATH": path, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1", **extra}


def pipe_installer(project, *args, check=True, **env):
    """Run the installer like `curl | bash -s -- args`, without a controlling terminal."""
    command = ["bash", "-s", "--", *args]
    return run(command, project, check=check, input=INSTALLER, env=install_env(**env), start_new_session=True)


def init_project(root):
    options = "--integration-options=--no-model-invocation"
    run([SPECIFY, "init", "app", "--integration", "claude", "--script", "sh", "--ignore-agent-tools", options], root)
    return root / "app"


def skill(project, name):
    text = (project / ".claude/skills" / f"speckit-{name}" / "SKILL.md").read_text(encoding="utf-8")
    front, body = text[4:].split("\n---\n", 1)
    return front, body


@pytest.fixture(scope="module")
def release_url(tmp_path_factory):
    """Serve the packaged archives like a GitHub release."""
    dist = tmp_path_factory.mktemp("dist")
    run([sys.executable, str(REPO_ROOT / "scripts" / "package.py"), "--out", str(dist)], REPO_ROOT)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(dist))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_release_install_without_terminal_needs_yes(tmp_path, release_url):
    project = init_project(tmp_path)
    result = pipe_installer(project, check=False, EVERGREEN_RELEASE_BASE_URL=release_url)
    assert result.returncode == 1
    assert "Pass --yes" in result.stderr
    assert not (project / ".specify/extensions/evergreen").exists()


def test_declined_upgrade_fails(tmp_path, release_url):
    pty = pytest.importorskip("pty")
    project = init_project(tmp_path)
    pipe_installer(project, "--yes", EVERGREEN_RELEASE_BASE_URL=release_url)
    registry = project / ".specify/extensions/.registry"
    before = registry.read_text(encoding="utf-8")
    installer = ["bash", str(REPO_ROOT / "scripts/install.sh")]
    env = install_env(EVERGREEN_RELEASE_BASE_URL=release_url)
    for answer, returncode in (("n", 1), ("y", 0)):
        controller, terminal = pty.openpty()
        try:
            os.write(controller, f"{answer}\n".encode())
            result = run(installer, project, check=False, stdin=terminal, env=env)
        finally:
            os.close(controller)
            os.close(terminal)
        assert result.returncode == returncode, result.stdout + result.stderr
        assert ("declined" in result.stderr) == (answer == "n")
        assert ("sdd-evergreen is installed" in result.stdout) == (answer == "y")
        assert (registry.read_text(encoding="utf-8") == before) == (answer == "n")


def test_no_model_invocation_survives_install_upgrade_and_uninstall(tmp_path, release_url):
    project = init_project(tmp_path)
    original = {name: skill(project, name) for name in CORE}
    assert all("disable-model-invocation: true" in front for front, _ in original.values())
    template = project / ".specify/templates/plan-template.md"
    template.write_text("# Custom plan\n", encoding="utf-8")
    (project / ".gitignore").write_text("node_modules/", encoding="utf-8")

    pipe_installer(project, "--yes", EVERGREEN_RELEASE_BASE_URL=release_url)
    override = project / ".specify/evergreen/templates/agent-rules.md"
    override.parent.mkdir(parents=True)
    override.write_text("Reglas del proyecto.\n", encoding="utf-8")
    pipe_installer(project, "--yes", EVERGREEN_RELEASE_BASE_URL=release_url)

    for name in CORE:
        front, body = skill(project, name)
        assert "disable-model-invocation: true" in front, name
        assert "## Evergreen Documentation Rules (sdd-evergreen)" in body, name
    # Mandatory hooks need the agent to invoke the extension's skills.
    assert "disable-model-invocation: true" not in skill(project, "evergreen-normalize")[0]
    assert "Reglas del proyecto." in (project / "CLAUDE.md").read_text(encoding="utf-8")
    ignored = (project / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ignored[0] == "node_modules/"
    for entry in (".cache/", ".backup/", "evergreen/.specify-dev/", "evergreen/local-config.yml"):
        assert ignored.count(f".specify/extensions/{entry}") == 1

    pipe_installer(project, "--uninstall")
    for name in CORE:
        front, body = skill(project, name)
        assert "disable-model-invocation: true" in front, name
        assert f"source: templates/commands/{name}.md" in front, name
        # Spec Kit adds a title line when it restores a skill.
        assert body.split("Skill\n", 1)[1].split() == original[name][1].split(), name
    assert not (project / ".claude/skills/speckit-evergreen-lint").exists()
    assert template.read_text(encoding="utf-8") == "# Custom plan\n"
