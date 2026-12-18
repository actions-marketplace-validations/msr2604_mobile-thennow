"""What a project's own build and setup commands run with."""

import os

# What a run needs for itself: the token that posts on GitHub, and the way to Claude. A
# build runs the code of the change, written by whoever wrote it, and needs neither.
_OURS = ("GH_TOKEN", "JOURNEY_CLAUDE")


def environment() -> dict[str, str]:
    """This process's environment without what is thennow's own."""
    return {k: v for k, v in os.environ.items() if k not in _OURS}
