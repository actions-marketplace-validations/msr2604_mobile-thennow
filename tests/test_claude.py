"""Which sign-ins are Claude plans, and who gets to see the tokens."""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from mobile_screen_graph import SetupError

from thennow import apps
from thennow.build import env, gradle, rn
from thennow.claude import Claude
from thennow.options import Options
from thennow.run import Recorder

PLAN = {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"}


@pytest.mark.parametrize(("status", "ok"), [
    (PLAN, True),
    ({"loggedIn": True, "authMethod": "oauth_token"}, True),      # claude setup-token, on CI
    ({"loggedIn": True, "authMethod": "api_key"}, False),         # billed by the call
    ({"loggedIn": False, "authMethod": "oauth_token"}, False),
    ({"loggedIn": True, "authMethod": "claude.ai"}, False),
    ({}, False),
])
def test_only_a_plan_is_used(status: dict[str, Any], ok: bool) -> None:
    llm = Claude("m", "low", exe="claude", runner=lambda cmd, **_k: subprocess.CompletedProcess(
        cmd, 0, json.dumps(status), ""))
    assert llm.plan_status()[0] is ok


def test_a_build_gets_neither_the_github_token_nor_the_way_to_claude(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A build runs the change's code, written by whoever wrote it."""
    monkeypatch.setenv("GH_TOKEN", "github-secret")
    monkeypatch.setenv("JOURNEY_CLAUDE", "/way/to/claude")
    monkeypatch.setenv("MAPS_KEY_FILE", "the project's own")
    monkeypatch.setenv("JAVA_HOME", str(tmp_path))
    assert env.environment()["MAPS_KEY_FILE"] == "the project's own"
    for name in ("GITHUB_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY",
                 "ACTIONS_RUNTIME_TOKEN", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "secret")
        assert name not in env.environment()
    # a build that reads a private registry with one of them asks for it by name
    monkeypatch.setenv("THENNOW_BUILD_ENV", "GITHUB_TOKEN, NPM_TOKEN")
    assert env.environment().get("GITHUB_TOKEN") is not None
    assert "AWS_SECRET_ACCESS_KEY" not in env.environment()
    monkeypatch.delenv("THENNOW_BUILD_ENV")
    gradlew = tmp_path / "gradlew"
    gradlew.write_text(f"#!/bin/sh\nenv > {tmp_path}/gradle.env; exit 1\n")
    gradlew.chmod(0o755)
    with pytest.raises(SetupError):
        gradle.build(tmp_path, ":app", "debug", tmp_path, tmp_path / "log")
    with pytest.raises(SetupError):
        rn._run(["sh", "-c", f"env > {tmp_path}/rn.env; exit 1"], tmp_path, tmp_path / "l", 9, "x")
    rec = Recorder(tmp_path / "home", tmp_path, log=lambda _m: None,
                   options=Options(setup=f"env > {tmp_path}/setup.env"))
    rec.builds._setup(tmp_path, None)
    for name in ("gradle.env", "rn.env", "setup.env"):
        seen = (tmp_path / name).read_text()
        assert "github-secret" not in seen, name
        assert "/way/to/claude" not in seen, name
        assert "the project's own" in seen, name
    assert apps.Kind().env(tmp_path) is None
