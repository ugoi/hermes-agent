"""Detached Compose commands are bounded; flags must belong to that invocation."""

import json
import shlex
import sys

import pytest

from tools.terminal_tool_guards import _foreground_background_guidance


@pytest.mark.parametrize(("command", "allowed"), [
    ("docker compose up -d --no-deps --force-recreate api", True),
    ("docker compose up --detach api", True),
    ("docker compose up --build --no-deps -d api", True),
    ("docker compose up --detach=true api", True),
    ("docker compose up -d=false --detach api", True),
    ("docker compose up --no-attach web -d api", True),
    ("docker compose up -d api && echo done", True),
    ("docker compose up -d api; docker compose up --detach worker", True),
    ("docker compose up api", False),
    ("docker compose up --detach=false api", False),
    ("docker compose up -d --detach=false api", False),
    ("docker compose up --no-attach -d api", False),
    ("docker compose up --env-file -d api", False),
    ("docker compose up -d --compatibility --detach=false api", False),
    ("docker compose up --no-attach=-d api", False),
    ("docker compose up -- api -d", False),
    ("docker compose up api > -d", False),
    ("docker compose up api 2> -d", False),
    ("docker compose up -d > /dev/null --detach=false api", False),
    ('docker compose up -d "--detach=false" api', False),
    ("docker compose up -d --no-attach svc#x --detach=false api", False),
    ("docker compose up -d $(printf -- --detach=false) api", False),
    ("docker compose up -d {--detach=false,--detach=false} api", False),
    ("docker compose up -d * api", False),
    ("docker compose up -d @(--detach=false) api", False),
    ("docker compose up api # -d", False),
    ("docker compose up api& echo -d", False),
    ("docker compose up api && echo -d", False),
    ("docker compose up api || echo --detach", False),
    ("docker compose up api; echo -d", False),
    ("docker compose up api | tee -d", False),
    ("docker compose up api\necho -d", False),
    ("(docker compose up api); echo -d", False),
    ("echo $(docker compose up api) -d", False),
    ("docker compose up -d api; docker compose up worker", False),
    ("docker compose up -d api && docker compose up worker", False),
    ("docker compose up -d api | docker compose up worker", False),
    ("docker compose up -d api\ndocker compose up worker", False),
    ("docker compose up -d api&docker compose up worker", False),
    ("docker compose up -d api && npm run dev", False),
    ("docker compose up -d api &", False),
    ("nohup docker compose up -d api", False),
])
def test_detach_flag_only_exempts_its_compose_invocation(command, allowed):
    assert (_foreground_background_guidance(command) is None) is allowed


@pytest.mark.linux_only
@pytest.mark.parametrize("detach_flag", ["-d", "--detach", ""])
def test_registered_terminal_runs_only_detached_compose(tmp_path, monkeypatch, detach_flag):
    import tools.terminal_tool  # registers the real terminal handler
    from tools.registry import registry

    home = tmp_path / "home"
    home.mkdir()
    (home / "config.yaml").write_text(
        "terminal:\n  env_type: local\n  persistent_shell: false\n"
        "security:\n  tirith_enabled: false\n", encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("TERMINAL_ENV", "local")
    monkeypatch.setenv("TERMINAL_CWD", str(tmp_path))
    marker = tmp_path / "ran"
    docker = tmp_path / "docker"
    docker.write_text(
        f"#!{sys.executable}\nfrom pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('ran once', encoding='utf-8')\n"
        "print('compose stub completed')\n", encoding="utf-8",
    )
    docker.chmod(0o755)
    result = json.loads(registry.dispatch("terminal", {
        "command": f"{shlex.quote(str(docker))} compose up {detach_flag} api",
        "background": False,
        "timeout": 10,
        "workdir": str(tmp_path),
    }, task_id=f"compose-guard-{detach_flag or 'attached'}"))
    if detach_flag:
        assert result.get("error") is None, result
        assert result["exit_code"] == 0
        assert marker.read_text(encoding="utf-8") == "ran once"
        assert "compose stub completed" in result["output"]
    else:
        assert "long-lived server/watch process" in result["error"]
        assert not marker.exists()
