"""Claude, through the Claude Code CLI and the signed-in Claude plan.

journey-core's `ClaudeCodeLLM` does the calling and refuses a sign-in that would be billed by
the call (an API key). It also refuses the token `claude setup-token` makes, which is how a
machine nobody sits at (CI) signs in to the same plan: that one is accepted here.
"""

import json
import subprocess

from journey_core.llm import ClaudeCodeLLM
from journey_core.llm.claude_code import clean_env


class Claude(ClaudeCodeLLM):
    def plan_status(self) -> tuple[bool, str]:
        ok, why = super().plan_status()
        if not ok and self._auth_method() == "oauth_token":
            return True, "Claude plan (a token from `claude setup-token`)"
        return ok, why

    def _auth_method(self) -> str:
        """How Claude Code is signed in. An API key never shows as `oauth_token`, and none
        reaches it: the environment of every call is cleared of them."""
        try:
            done = self._run([self._claude(), "auth", "status"], capture_output=True, text=True,
                             timeout=30, env=clean_env())
            status = json.loads(done.stdout or "{}")
        except (OSError, ValueError, subprocess.SubprocessError):
            return ""
        return str(status.get("authMethod") or "") if status.get("loggedIn") else ""
