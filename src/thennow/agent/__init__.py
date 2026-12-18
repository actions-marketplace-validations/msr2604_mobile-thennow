"""thennow for coding agents and for a developer's own machine: runs in the background
(`start`, `status`), on every push (`hook`), and builds made ahead of time (`prepare`,
`watch`). The core (finding, recording, comparing, posting) knows nothing of this package.
"""

from thennow.agent.jobs import Jobs

__all__ = ["Jobs"]
