"""The videos of one journey, made from its raw recordings once the run is judged."""

import shutil
from pathlib import Path

from mobile_screen_graph import SetupError

from thennow import media
from thennow.verdict import AFTER_ONLY, SAME, Journey, slug


def stitch(journey: Journey, folder: Path) -> list[str]:
    """Make the videos of one journey: each side at one size and speed, then side by side
    when there is something to compare. What could not be made is returned in words: a
    video that cannot be made costs that video and nothing else."""
    here = folder / slug(journey.name)
    lost = []
    for side in ("before", "after"):
        raw = journey.files.pop(f"{side}_raw", None)
        if raw is None:
            continue
        try:
            journey.files[side] = str(media.normalise(Path(raw), here / f"{side}.mp4"))
        except (SetupError, OSError) as err:
            lost.append(f"the {side} video of {journey.name} could not be made: {err}")
        Path(raw).unlink(missing_ok=True)
    before, after = journey.files.get("before"), journey.files.get("after")
    try:
        if after and (not before or journey.status in (SAME, AFTER_ONLY)):
            # nothing to compare, or nothing changed: the changed app alone tells it
            journey.files["after_gif"] = str(media.gif(Path(after), here / "after.gif"))
        elif after and before:
            media.side_by_side(Path(before), Path(after), here / "side-by-side.mp4",
                               here / "side-by-side.gif")
            journey.files["side"] = str(here / "side-by-side.mp4")
            journey.files["gif"] = str(here / "side-by-side.gif")
    except (SetupError, OSError) as err:
        lost.append(f"the video of {journey.name} could not be made: {err}")
    return lost


def remove(folder: Path) -> None:
    """After a confirmed upload: drop the videos and screenshots, keep report.json."""
    for child in folder.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        elif child.name != "report.json":
            child.unlink(missing_ok=True)
