"""What the screen finder says about one diff, as data and as text."""

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

SCHEMA = 1


class PrClass(StrEnum):
    DIRECT = "direct"            # a screen's own file changed
    SHARED = "shared"            # changed code is used by one or more screens
    SHELL = "shell"              # the change is around the navigation: on every screen
    NO_SOURCE = "no_source"      # a dependency, strings or images changed; no code to walk
    NONE = "none"                # nothing that can change a screen


@dataclass(slots=True)
class Pick:
    name: str
    kind: str                    # screen or dialog
    relation: str                # direct, shared, or read (named by Claude only)
    hops: int                    # declarations between the change and the surface
    scope: str
    file: str
    line: int
    chain: list[str]             # from the changed declaration to the surface
    changed: list[str]           # the changed declarations that lead here
    shown_from: list[str] = field(default_factory=list)   # for a dialog: screens that show it
    openers: list[str] = field(default_factory=list)      # for a screen: screens that open it
    why: str = ""                # what a user sees change, when Claude read the change (plan.py)
    route: list[dict[str, Any]] = field(default_factory=list)   # taps to it: words, fixed


@dataclass(slots=True)
class Report:
    base: str
    head: str
    platform: str
    framework: str
    pr_class: PrClass = PrClass.NONE
    picks: list[Pick] = field(default_factory=list)
    others: list[Pick] = field(default_factory=list)       # candidates past the cap
    shell: list[list[str]] = field(default_factory=list)   # chains that end at the app's root
    unreached: list[str] = field(default_factory=list)     # changed code no screen runs
    possible: list[dict[str, str]] = field(default_factory=list)   # non-code files that count
    skipped: list[dict[str, str]] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)        # changed code the finder cannot read
    unjudged: list[str] = field(default_factory=list)      # why "no screen" is not known, in words
    hints: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    screens: list[str] = field(default_factory=list)       # every screen of the app, by name
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"schema": SCHEMA, **asdict(self), "pr_class": self.pr_class.value}


_SAYS = {
    PrClass.DIRECT: "a screen's own code changed",
    PrClass.SHARED: "changed code is shared by the screens below",
    PrClass.SHELL: "the change is in the app shell, which is on screen everywhere",
    PrClass.NO_SOURCE: "no app code changed, but a dependency or resource did: "
                       "a visible change is possible",
    PrClass.NONE: "no visual impact expected",
}


_OUT = {"sign_in": "needs sign-in", "internal": "developer screen",
        "safety": "behind a step a test never takes"}


def render(report: Report, everything: bool = False) -> str:
    """The report as text for a terminal."""
    out = [f"{report.framework} on {report.platform}, {report.base[:10]}..{report.head[:10]}",
           f"In short: {_SAYS[report.pr_class]}", ""]
    shown = report.picks + (report.others if everything else [])
    for n, pick in enumerate(shown, 1):
        hops = "its own code" if pick.hops == 0 else f"{pick.hops} step{'s'[:pick.hops != 1]} away"
        scope = f", {_OUT[pick.scope]}" if pick.scope in _OUT else ""
        out.append(f"{n:2}. {pick.name}  ({pick.kind}, {pick.relation}, {hops}{scope})")
        out.append(f"    {' -> '.join(pick.chain)}")
        out.append(f"    {pick.file}:{pick.line}")
        if pick.shown_from:
            out.append(f"    shown from: {', '.join(pick.shown_from)}")
        if pick.openers:
            out.append(f"    opened from: {', '.join(pick.openers)}")
    if report.others and not everything:
        out.append(f"    and {len(report.others)} more (--all lists them)")
    if shown:
        out.append("")
    for chain in report.shell:
        out.append(f"On every screen (the app's frame): {' -> '.join(chain)}")
    if report.unreached:
        out.append("Changed code that no screen uses: " + ", ".join(report.unreached))
    for item in report.possible:
        out.append(f"May change a screen: {item['file']} ({item['why']})")
    for why in report.unjudged:
        out.append(f"Could not judge: {why}")
    for hint in report.hints:
        out.append(f"Hint: {hint}")
    if report.skipped:
        out.append(f"Left out: {len(report.skipped)} file{'s'[:len(report.skipped) != 1]}")
        for item in report.skipped[:12 if not everything else None]:
            out.append(f"    {item['file']} ({item['why']})")
    for note in report.notes:
        out.append(f"Note: {note}")
    out.append(f"{report.seconds:.1f} s")
    return "\n".join(out)
