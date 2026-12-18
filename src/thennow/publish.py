"""Putting a run where people see it: one PR comment, or a local HTML page.

Media goes to an orphan branch, `thennow-media`, in the PR's own repository, so no server
or account is needed. The comment is found by a hidden marker and edited in place on later
runs. An upload counts only once git and GitHub both show it.
"""

import html
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mobile_screen_graph import SetupError

from thennow import gitio, verdict
from thennow.verdict import (
    AFTER_ONLY,
    CHANGED,
    CONTROL,
    NEW,
    NO_SCREEN,
    SAME,
    UNEXPECTED,
    Journey,
    Run,
    slug,
)

MARKER = "<!-- thennow -->"
BRANCH = "thennow-media"
_MEDIA = ("gif", "side", "before", "after", "after_gif", "shot_before", "shot_after")
Link = Callable[[str, bool], str]      # a place on the media branch, and whether raw: a URL


def gh() -> str:
    exe = gitio.gh()
    if not Path(exe).exists():
        raise SetupError("the GitHub CLI (gh) was not found")
    return exe


def repo_name(repo: Path) -> str:
    """`owner/name` of the repository at `repo`, as gh sees it."""
    out = gitio.run(gh(), "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner",
                    cwd=repo).strip()
    if "/" not in out:
        raise SetupError(f"gh could not tell which GitHub repository {repo} is")
    return out


# ---- media -------------------------------------------------------------------------------
def upload(run: Run, folder: Path, repo: str, work: Path) -> dict[str, str]:
    """Commit the run's media to `thennow-media` and push it. Returns each file's place on
    the branch, keyed like the journey's `files`, as `<journey>/<key>`."""
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    helper = ["-c", "credential.helper=", "-c", f"credential.helper=!{gh()} auth git-credential"]

    def git(*args: str) -> str:
        return gitio.run("git", *helper, *args, cwd=work)

    git("init", "--quiet")
    git("remote", "add", "origin", f"https://github.com/{repo}.git")
    try:
        git("fetch", "--quiet", "--depth=1", "origin", BRANCH)
        git("checkout", "--quiet", "-B", BRANCH, "FETCH_HEAD")
    except SetupError:
        git("checkout", "--quiet", "--orphan", BRANCH)
    where = f"pr-{run.pr}" if run.pr else "diff"
    if run.pr:
        # the one comment shows the last run only: earlier ones need not stay on the branch
        shutil.rmtree(work / where, ignore_errors=True)
    places: dict[str, str] = {}
    for journey in run.journeys:
        for key in _MEDIA:
            src = journey.files.get(key)
            if not src or not Path(src).exists():
                continue
            rel = f"{where}/{run.id}/{slug(journey.name)}/{Path(src).name}"
            dest = work / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            places[f"{journey.name}/{key}"] = rel
    if not places:
        return places
    git("add", "-A")
    git("-c", "user.name=thennow", "-c", "user.email=thennow@users.noreply.github.com",
        "commit", "--quiet", "-m", f"thennow media for {where} ({run.id})")
    for attempt in (1, 2):
        try:
            git("push", "--quiet", "origin", f"HEAD:refs/heads/{BRANCH}")
            break
        except SetupError:
            if attempt == 2:
                raise
            git("fetch", "--quiet", "--depth=1", "origin", BRANCH)   # someone pushed first
            git("rebase", "--quiet", "FETCH_HEAD")
    pushed = git("ls-remote", "origin", f"refs/heads/{BRANCH}").split()[:1]
    if pushed != [git("rev-parse", "HEAD").strip()]:
        raise SetupError("the media branch on GitHub does not show this upload")
    return places


# ---- the comment ---------------------------------------------------------------------------
def comment(run: Run, places: dict[str, str], repo: str, pr: int) -> str:
    """Create or update the one thennow comment on the PR. Returns its URL once GitHub
    shows the new text."""
    body = render(run, lambda rel, raw: _url(repo, rel, raw), places)
    # only a comment of one's own: anyone can write one that starts with the marker
    mine = (f'.comments[] | select(.viewerDidAuthor and (.body | startswith("{MARKER}")))'
            ' | .url | split("-") | last')
    found = gitio.run(gh(), "pr", "view", str(pr), "--repo", repo, "--json", "comments",
                      "--jq", mine, cwd=Path.cwd()).split()
    if found:
        out = gitio.run(gh(), "api", "-X", "PATCH", f"repos/{repo}/issues/comments/{found[0]}",
                        "-f", f"body={body}", "--jq", ".html_url", cwd=Path.cwd())
    else:
        out = gitio.run(gh(), "api", "-X", "POST", f"repos/{repo}/issues/{pr}/comments",
                        "-f", f"body={body}", "--jq", ".html_url", cwd=Path.cwd())
    url = out.strip()
    if not url.startswith("https://"):
        raise SetupError("GitHub did not confirm the comment")
    return url


def _url(repo: str, rel: str, raw: bool) -> str:
    return f"https://github.com/{repo}/blob/{BRANCH}/{rel}" + ("?raw=true" if raw else "")


def render(run: Run, url: Link, places: dict[str, str]) -> str:
    """The comment, as Markdown. `url(rel, raw)` turns a place on the media branch into a
    link.

    The first bold line is the claim. What a run may claim is decided in `verdict`, never
    here: this only puts it in words, and lists every screen that was recorded, whatever
    else happened."""
    told = verdict.shown(run)
    result = verdict.outcome(run)
    lines = [MARKER, "### thennow: before and after", "",
             f"`{_md(run.base[:7])}` → `{_md(run.head[:7])}` · {_md(run.platform)}"
             + (f" · {_md(run.variant)}" if run.variant else "")
             + f" · {_class_words(run.pr_class)}"
             + (" · recorded from a local checkout with uncommitted work"
                if run.local else ""), ""]
    if told.alarms:
        lines += ["🚨 **Unexpected change:** these screens changed, but the finder says this "
                  "PR does not touch them.", ""]
        for j in told.alarms:
            lines += _changed(j, url, places)
    if told.changed:
        lines += [f"**{len(told.changed)} screen{'s' if len(told.changed) > 1 else ''} "
                  "changed**", ""]
        for j in told.changed:
            lines += _changed(j, url, places)
    if result not in (UNEXPECTED, CHANGED):
        lines += [_claim(run, result), ""]
    if result == SAME:
        for j in told.same:
            lines += _after(j, url, places, open_=len(told.same) == 1)
    for j in told.after_only:
        lines += _after(j, url, places, open_=True)
    if told.unchecked or run.skipped:
        lines.append("Could not check:")
        lines += [f"- {_md(title(j.name))}: {_md(j.status)}"
                  + (f" ({_md(j.detail)})" if j.detail else "") for j in told.unchecked]
        lines += [f"- {_md(why)}" for why in run.skipped]
        lines.append("")
    if told.same and result != SAME:
        lines += [f"<details><summary>Look the same ({len(told.same)})</summary>", ""]
        for j in told.same:
            lines += _after(j, url, places)
        lines += ["</details>", ""]
    if told.controls:
        lines += ["Also replayed as a check, expected unchanged: "
                  + "; ".join(f"{_md(title(j.name))} ({j.status})" for j in told.controls), ""]
    if run.notes:
        lines += [f"<details><summary>Notes ({len(run.notes)})</summary>", ""]
        lines += [f"- {_md(note)}" for note in run.notes]
        lines += ["", "</details>", ""]
    lines.append(_footer(run))
    return "\n".join(lines)


def claim(run: Run) -> str:
    """What the run may claim, in one plain sentence (the page, the terminal)."""
    told = verdict.shown(run)
    result = verdict.outcome(run)
    if result == UNEXPECTED:
        n = len(told.alarms)
        return (f"Unexpected change on {n} screen{'s' if n > 1 else ''} "
                "the finder says this change does not touch.")
    if result == CHANGED:
        return f"{len(told.changed)} screen{'s' if len(told.changed) > 1 else ''} changed."
    return re.sub(r"\*\*|^[^A-Za-z]+", "", _claim(run, result))


def _claim(run: Run, result: str) -> str:
    """The first bold line when nothing was seen to change: `result` in words."""
    told = verdict.shown(run)
    if result == NO_SCREEN and told.after_only:
        return ("✅ **No UI or experience change expected.** Nothing this PR changes is used "
                "by a screen (from reading the code; nothing was compared). This is the app "
                "after this PR.")
    if result == NO_SCREEN:
        return "No screen is expected to change, so nothing was recorded."
    if result == SAME:
        n = len(told.same)
        return (f"✅ **No visible change** on the {n} screen{'s' if n > 1 else ''} this PR "
                "reaches.")
    if told.after_only:                    # what is left is "could not verify"
        return ("⚠️ **thennow could not tell whether this PR changes a screen.** This is the "
                "app after this PR; nothing was compared.")
    return ("⚠️ **Not everything could be checked**, so thennow cannot say that nothing "
            "changed.")


def _footer(run: Run) -> str:
    secs = run.seconds
    built = secs.get("build_base", 0) + secs.get("build_head", 0)
    took = [f"{secs.get('total', 0):g} s"] + ([f"builds {built:g} s"] if built else [])
    if run.model_calls:
        took.append(f"{run.model_calls} model calls")
    return f"<sub>thennow {run.version} · {' · '.join(took)} · run {run.id}</sub>"


_MD = re.compile(r"([\\`*_\[\]|#~])")


def _md(text: str) -> str:
    """Text that did not come from thennow (a label on the app's screen, a file or class
    name from the change, a model's words), made safe to sit in the comment: it cannot
    open a tag or a comment, make a link (not even a bare address, which GitHub would
    turn into one), format, break a table, or mention anyone."""
    flat = " ".join(str(text).split())
    safe = _MD.sub(r"\\\1", html.escape(flat, quote=False)).replace("@", "@\u200b")
    return re.sub(r"(?i)\b(https?|ftp|www)(://|\.)", "\\1\u200b\\2", safe)


def _heading(j: Journey) -> list[str]:
    steps = " → ".join(_step_words(s) for s in j.steps) or "app start"
    return [f"#### {_md(title(j.name))}",
            f"<sub>{_md(j.why)} · <code>{_md(j.name)}</code> · {_md(steps)}</sub>", ""]


def _changed(j: Journey, url: Link, places: dict[str, str]) -> list[str]:
    """A changed screen: before and after pictures of what changed, then the video. A
    screen that is new on head has no before: the changed app alone is shown."""
    lines = _heading(j)
    where = ""
    if j.differ:
        n = j.differ[-1]
        where = "at launch" if n == 0 else f"after step {n}"
    note = j.status + (f" {where}" if where else "")
    if j.detail:
        note += f": {_md(j.detail)}"
    lines += [note, ""]
    before, after = places.get(f"{j.name}/shot_before"), places.get(f"{j.name}/shot_after")
    if before and after:
        lines += ["| Before | After |", "|---|---|",
                  f"| {_shot(url(before, True))} | {_shot(url(after, True))} |", ""]
    gif, side = places.get(f"{j.name}/gif"), places.get(f"{j.name}/side")
    alone = places.get(f"{j.name}/after_gif")
    if gif or side:
        lines += ["<details><summary>▶ Watch before and after</summary>", ""]
        if gif:
            lines.append(f'<img src="{url(gif, True)}" width="480">')
        if side:
            lines.append(f"[video]({url(side, False)})")
        lines += ["", "</details>", ""]
    elif alone:
        lines += ["<details><summary>▶ Watch it after this PR</summary>", "",
                  f'<img src="{url(alone, True)}" width="270">', "", "</details>", ""]
    return lines


def _shot(src: str) -> str:
    """A screenshot in a comment, with room on both sides so pictures side by side stand
    apart (GitHub keeps `hspace`; it drops style)."""
    return f'<img src="{src}" width="240" hspace="12">'


def _after(j: Journey, url: Link, places: dict[str, str],
           open_: bool = False) -> list[str]:
    """A screen that looks the same: only the changed app, as it is used."""
    lines = _heading(j)
    if j.detail:
        lines += [f"<sub>{_md(j.detail)}</sub>", ""]
    gif = places.get(f"{j.name}/after_gif")
    video = places.get(f"{j.name}/after")
    if gif and open_:
        lines += [f'<img src="{url(gif, True)}" width="270">', ""]
    elif gif:
        lines += ["<details><summary>▶ Watch it after this PR</summary>", "",
                  f'<img src="{url(gif, True)}" width="270">', "", "</details>", ""]
    if video:
        lines += [f"[video]({url(video, False)})", ""]
    return lines


def title(name: str) -> str:
    """A screen's name for people: `BookmarksNavKey` -> "Bookmarks",
    `TopicDetailRoute` -> "Topic detail"."""
    stem = re.sub(r"(?:NavKey|Key|Route|Destination|Screen|ViewController|View|Page|Fragment|"
                  r"Activity)$", "", name) or name
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", stem).split()
    return " ".join([words[0]] + [w.lower() for w in words[1:]]) if words else name


def _step_words(step: dict[str, Any]) -> str:
    if step["action"] == "tap":
        return f"tap “{step.get('label') or step.get('rid') or 'a spot'}”"
    return str(step["action"])


def _class_words(value: str) -> str:
    return {"direct": "a screen's own code changed", "shared": "shared code changed",
            "shell": "the app shell changed", "no_source": "only dependencies or resources "
            "changed", "none": "no visual impact expected"}.get(value, value)




# ---- local page ------------------------------------------------------------------------------
def _list(heading: str, items: list[str] | None) -> str:
    if not items:
        return ""
    return (f"<p>{heading}:</p><ul>"
            + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ul>")


def page(run: Run, folder: Path) -> Path:
    """`report.html` next to the media, with videos that play in a browser."""
    rows = []
    for j in verdict.by_status(run.journeys):
        shown = [k for k in ("before", "after") if j.files.get(k)
                 and not (k == "before" and j.status in (SAME, AFTER_ONLY))]
        if j.status == NEW and j.files.get("after") and "after" not in shown:
            shown.append("after")
        vids = "".join(
            f'<figure><video src="{html.escape(_rel(j.files[k], folder))}"'
            f' controls muted loop width="300"></video><figcaption>{k}</figcaption></figure>'
            for k in shown)
        for k in ("before", "after"):
            shot = j.files.get(f"shot_{k}")
            if shot:
                vids += (f'<figure><img src="{html.escape(_rel(shot, folder))}" width="300">'
                         f'<figcaption>{k}</figcaption></figure>')
        steps = " → ".join(_step_words(s) for s in j.steps) or "app start"
        tag = " (control)" if j.kind == CONTROL else ""
        rows.append(f"<section><h2>{html.escape(title(j.name) + tag)}</h2>"
                    f"<p>{html.escape(j.why)}"
                    f" · <b>{html.escape(j.status)}</b> {html.escape(j.detail)}"
                    f"</p><p><small>{html.escape(steps)}</small></p>"
                    f"<div class=pair>{vids or '<i>no video</i>'}</div></section>")
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>thennow {run.id}</title>
<style>body{{font:15px system-ui;margin:2rem;max-width:1000px}}.pair{{display:flex;gap:1rem}}
figure{{margin:0}}figcaption{{text-align:center;color:#666}}section{{border-top:1px solid #ddd;
padding:1rem 0}}</style></head><body><h1>thennow: before and after</h1>
<p><code>{run.base[:10]}</code> → <code>{run.head[:10]}</code> · {html.escape(run.platform)}
· {html.escape(_class_words(run.pr_class))}</p><p><b>{html.escape(claim(run))}</b></p>
{_list("Could not check", run.skipped)}{''.join(rows)}{_list("Notes", run.notes)}
</body></html>"""
    out = folder / "report.html"
    out.write_text(doc, encoding="utf-8")
    return out


def _rel(path: str, folder: Path) -> str:
    return Path(path).relative_to(folder).as_posix()


