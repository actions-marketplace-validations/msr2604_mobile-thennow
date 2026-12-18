"""Waits for a slower machine. The waits were tuned on one Mac; `THENNOW_SLOW=2` doubles
every one of them (device boot, a screen settling, a loading screen) for a machine or CI
runner that is slower. Below 1, or not a number, counts as 1."""

import os


def _factor() -> float:
    try:
        return max(1.0, float(os.environ.get("THENNOW_SLOW") or 1))
    except ValueError:
        return 1.0


FACTOR = _factor()


def wait(seconds: float) -> float:
    return seconds * FACTOR
