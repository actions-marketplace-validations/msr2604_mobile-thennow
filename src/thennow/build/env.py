"""What a project's own build and setup commands run with."""

import os

# A build runs the code of the change, written by whoever wrote it. It gets this process's
# environment without the keys that are thennow's or the CI machine's own: the tokens that
# post on GitHub, the way to Claude, and what a cloud login leaves behind. A project whose
# build needs one of them (a private package registry read with GITHUB_TOKEN) names it in
# THENNOW_BUILD_ENV, separated by commas.
_OURS = frozenset({
    "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
    "JOURNEY_CLAUDE", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
    "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
    "GOOGLE_APPLICATION_CREDENTIALS", "AZURE_CLIENT_SECRET", "THENNOW_BUILD_ENV"})
ALLOW = "THENNOW_BUILD_ENV"


def environment() -> dict[str, str]:
    """This process's environment without what is thennow's or the machine's own."""
    wanted = {name.strip() for name in os.environ.get(ALLOW, "").split(",")} - {ALLOW}
    return {k: v for k, v in os.environ.items() if k not in _OURS or k in wanted}
