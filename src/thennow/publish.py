"""Putting a run where people see it: one PR comment, or a local HTML page.

Media goes to an orphan branch, `thennow-media`, in the PR's own repository (R23), so no
server or account is needed. The comment is found by a hidden marker and edited in place on
later runs (R22). An upload counts only once git and GitHub both show it (R27).
"""

import html
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from mobile_screen_graph import SetupError

from thennow import gitio

MARKER = "<!-- thennow -->"
BRANCH = "thennow-media"
_MEDIA = ("gif", "side", "before", "after", "after_gif", "shot_before", "shot_after")
_ORDER = {"unexpected change": -1, "changed": 0, "new on head": 1, "not compared": 2,
          "could not reach": 3, "needs sign-in": 4, "no visible change": 5, "after only": 6}


def gh() -> str:
    exe = shutil.which("gh") or str(Path.home() / ".local" / "bin" / "gh")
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
def upload(run: dict[str, Any], folder: Path, repo: str, work: Path) -> dict[str, str]:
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
    where = f"pr-{run['pr']}" if run.get("pr") else "diff"
    if run.get("pr"):
        # the one comment shows the last run only: earlier ones need not stay on the branch
        shutil.rmtree(work / where, ignore_errors=True)
    places: dict[str, str] = {}
    for journey in run["journeys"]:
        for key in _MEDIA:
            src = journey["files"].get(key)
            if not src or not Path(src).exists():
                continue
            rel = f"{where}/{run['id']}/{_slug(journey['name'])}/{Path(src).name}"
            dest = work / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            places[f"{journey['name']}/{key}"] = rel
    if not places:
        return places
    git("add", "-A")
    git("-c", "user.name=thennow", "-c", "user.email=thennow@users.noreply.github.com",
        "commit", "--quiet", "-m", f"thennow media for {where} ({run['id']})")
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
def comment(run: dict[str, Any], places: dict[str, str], repo: str, pr: int) -> str:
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


def render(run: dict[str, Any], url: Any, places: dict[str, str]) -> str:
    """The comment, as Markdown. `url(rel, raw)` turns a place on the media branch into a
    link.

    The first bold line is the claim, and it never says more than was checked:
    - an alarm, or "N screens changed", when something was seen;
    - "No visible change" only when every screen the change reaches was compared;
    - "No UI or experience change expected" only when the finder read everything and
      found no screen that uses the change (nothing is compared then, and it says so);
    - otherwise "not everything could be checked", with what and why.
    Every screen that was recorded is listed, whatever else happened."""
    alarms, checked, journeys, changed, same, only_after, unchecked = _sorted(run)
    skipped = list(run.get("skipped") or [])
    clean = not unchecked and not skipped
    lines = [MARKER, "### thennow: before and after", "",
             f"`{run['base'][:7]}` → `{run['head'][:7]}` · {run['platform']}"
             + (f" · {run['variant']}" if run.get("variant") else "")
             + f" · {_class_words(run['pr_class'])}"
             + (" · recorded from a local checkout with uncommitted work"
                if run.get("local") else ""), ""]
    if alarms:
        lines += ["🚨 **Unexpected change:** these screens changed, but the finder says this "
                  "PR does not touch them.", ""]
        for j in alarms:
            lines += _changed(j, url, places)
    if changed:
        lines += [f"**{len(changed)} screen{'s' if len(changed) > 1 else ''} changed**", ""]
        for j in changed:
            lines += _changed(j, url, places)
    said_same = not changed and not alarms and bool(same) and clean and not only_after
    if not changed and not alarms:
        lines += _claim(len(same), bool(only_after), clean, bool(journeys or skipped))
        if said_same:
            for j in same:
                lines += _after(j, url, places, open_=len(same) == 1)
    for j in only_after:
        lines += _after(j, url, places, open_=True)
    if unchecked or skipped:
        lines.append("Could not check:")
        lines += [f"- {_md(title(j['name']))}: {_md(j['status'])}"
                  + (f" ({_md(j['detail'])})" if j.get("detail") else "") for j in unchecked]
        lines += [f"- {_md(why)}" for why in skipped]
        lines.append("")
    if same and not said_same:
        lines += [f"<details><summary>Look the same ({len(same)})</summary>", ""]
        for j in same:
            lines += _after(j, url, places)
        lines += ["</details>", ""]
    if checked:
        lines += ["Also replayed as a check, expected unchanged: "
                  + "; ".join(f"{_md(title(j['name']))} ({j['status']})" for j in checked), ""]
    notes = list(run.get("notes") or [])
    if notes:
        lines += [f"<details><summary>Notes ({len(notes)})</summary>", ""]
        lines += [f"- {_md(note)}" for note in notes]
        lines += ["", "</details>", ""]
    lines.append(_footer(run))
    return "\n".join(lines)


Rows = list[dict[str, Any]]


def _sorted(run: dict[str, Any]) -> tuple[Rows, Rows, Rows, Rows, Rows, Rows, Rows]:
    """The run's journeys by what they showed: alarms, other controls, every screen the
    change reaches, and of those the changed, the same, the after-only and the unchecked."""
    every = sorted(run["journeys"], key=lambda j: _ORDER.get(j["status"], 9))
    alarms = [j for j in every if j["status"] == "unexpected change"]
    checked = [j for j in every if j.get("kind") == "control" and j not in alarms]
    journeys = [j for j in every if j.get("kind") != "control"]
    changed = [j for j in journeys if j["status"] in ("changed", "new on head")]
    same = [j for j in journeys if j["status"] == "no visible change"]
    only_after = [j for j in journeys if j["status"] == "after only"]
    unchecked = [j for j in journeys if j not in changed + same + only_after]
    return alarms, checked, journeys, changed, same, only_after, unchecked


def claim(run: dict[str, Any]) -> str:
    """What the run may claim, in one plain sentence (the page, the terminal)."""
    alarms, _, journeys, changed, same, only_after, unchecked = _sorted(run)
    skipped = run.get("skipped") or []
    if alarms:
        return (f"Unexpected change on {len(alarms)} screen{'s' if len(alarms) > 1 else ''} "
                "the finder says this change does not touch.")
    if changed:
        return f"{len(changed)} screen{'s' if len(changed) > 1 else ''} changed."
    words = _claim(len(same), bool(only_after), not unchecked and not skipped,
                   bool(journeys or skipped))[0]
    return re.sub(r"\*\*|^[^A-Za-z]+", "", words)


def _claim(same: int, only_after: bool, clean: bool, anything: bool) -> list[str]:
    """The first bold line when nothing was seen to change. `same`: screens compared and
    the same. `only_after`: no screen was named, the changed app alone was recorded.
    `clean`: nothing was left unchecked."""
    if only_after and clean:
        return ["✅ **No UI or experience change expected.** Nothing this PR changes is used "
                "by a screen (from reading the code; nothing was compared). This is the app "
                "after this PR.", ""]
    if only_after:
        return ["⚠️ **thennow could not tell whether this PR changes a screen.** This is the "
                "app after this PR; nothing was compared.", ""]
    if same and clean:
        return [f"✅ **No visible change** on the {same} screen{'s' if same > 1 else ''} "
                "this PR reaches.", ""]
    if anything:
        return ["⚠️ **Not everything could be checked**, so thennow cannot say that nothing "
                "changed.", ""]
    return ["No screen is expected to change, so nothing was recorded.", ""]


def _footer(run: dict[str, Any]) -> str:
    secs = run.get("seconds", {})
    built = secs.get("build_base", 0) + secs.get("build_head", 0)
    took = [f"{secs.get('total', 0):g} s"] + ([f"builds {built:g} s"] if built else [])
    if run.get("model_calls"):
        took.append(f"{run['model_calls']} model calls")
    return f"<sub>thennow {run['version']} · {' · '.join(took)} · run {run['id']}</sub>"


_MD = re.compile(r"([\\`*_\[\]|#~])")


def _md(text: str) -> str:
    """Text that did not come from thennow (a label on the app's screen, a file or class
    name from the change, a model's words), made safe to sit in the comment: it cannot
    open a tag or a comment, make a link, format, break a table, or mention anyone."""
    flat = " ".join(str(text).split())
    return _MD.sub(r"\\\1", html.escape(flat, quote=False)).replace("@", "@\u200b")


def _heading(j: dict[str, Any]) -> list[str]:
    steps = " → ".join(_step_words(s) for s in j.get("steps", [])) or "app start"
    return [f"#### {_md(title(j['name']))}",
            f"<sub>{_md(j['why'])} · <code>{_md(j['name'])}</code> · {_md(steps)}</sub>", ""]


def _changed(j: dict[str, Any], url: Any, places: dict[str, str]) -> list[str]:
    """A changed screen: before and after pictures of what changed, then the video. A
    screen that is new on head has no before: the changed app alone is shown."""
    lines = _heading(j)
    where = ""
    if j.get("differ"):
        n = j["differ"][-1]
        where = "at launch" if n == 0 else f"after step {n}"
    note = j["status"] + (f" {where}" if where else "")
    if j.get("detail"):
        note += f": {_md(j['detail'])}"
    lines += [note, ""]
    before, after = places.get(f"{j['name']}/shot_before"), places.get(f"{j['name']}/shot_after")
    if before and after:
        lines += ["| Before | After |", "|---|---|",
                  f"| {_shot(url(before, True))} | {_shot(url(after, True))} |", ""]
    gif, side = places.get(f"{j['name']}/gif"), places.get(f"{j['name']}/side")
    alone = places.get(f"{j['name']}/after_gif")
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


def _after(j: dict[str, Any], url: Any, places: dict[str, str],
           open_: bool = False) -> list[str]:
    """A screen that looks the same: only the changed app, as it is used."""
    lines = _heading(j)
    gif = places.get(f"{j['name']}/after_gif")
    video = places.get(f"{j['name']}/after")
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


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name).strip("-").lower() or "journey"


# ---- local page ------------------------------------------------------------------------------
def _list(heading: str, items: list[str] | None) -> str:
    if not items:
        return ""
    return (f"<p>{heading}:</p><ul>"
            + "".join(f"<li>{html.escape(i)}</li>" for i in items) + "</ul>")


def page(run: dict[str, Any], folder: Path) -> Path:
    """`report.html` next to the media, with videos that play in a browser (R24)."""
    rows = []
    for j in sorted(run["journeys"], key=lambda j: _ORDER.get(j["status"], 9)):
        vids = "".join(
            f'<figure><video src="{html.escape(_rel(j["files"][k], folder))}"'
            f' controls muted loop width="300"></video><figcaption>{k}</figcaption></figure>'
            for k in ("before", "after") if j["files"].get(k)
            and not (k == "before" and j["status"] in ("no visible change", "after only")))
        for k in ("before", "after"):
            shot = j["files"].get(f"shot_{k}")
            if shot:
                vids += (f'<figure><img src="{html.escape(_rel(shot, folder))}" width="300">'
                         f'<figcaption>{k}</figcaption></figure>')
        steps = " → ".join(_step_words(s) for s in j.get("steps", [])) or "app start"
        tag = " (control)" if j.get("kind") == "control" else ""
        if j["status"] == "new on head" and j["files"].get("after") and "after" not in vids:
            vids += (f'<figure><video src="{html.escape(_rel(j["files"]["after"], folder))}"'
                     ' controls muted loop width="300"></video><figcaption>after'
                     '</figcaption></figure>')
        rows.append(f"<section><h2>{html.escape(title(j['name']) + tag)}</h2>"
                    f"<p>{html.escape(j['why'])}"
                    f" · <b>{html.escape(j['status'])}</b> {html.escape(j.get('detail', ''))}"
                    f"</p><p><small>{html.escape(steps)}</small></p>"
                    f"<div class=pair>{vids or '<i>no video</i>'}</div></section>")
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>thennow {run['id']}</title>
<style>body{{font:15px system-ui;margin:2rem;max-width:1000px}}.pair{{display:flex;gap:1rem}}
figure{{margin:0}}figcaption{{text-align:center;color:#666}}section{{border-top:1px solid #ddd;
padding:1rem 0}}</style></head><body><h1>thennow: before and after</h1>
<p><code>{run['base'][:10]}</code> → <code>{run['head'][:10]}</code> · {run['platform']}
· {html.escape(_class_words(run['pr_class']))}</p><p><b>{html.escape(claim(run))}</b></p>
{_list("Could not check", run.get("skipped"))}{''.join(rows)}{_list("Notes", run.get("notes"))}
</body></html>"""
    out = folder / "report.html"
    out.write_text(doc, encoding="utf-8")
    return out


def _rel(path: str, folder: Path) -> str:
    return Path(path).relative_to(folder).as_posix()


def open_page(path: Path) -> None:
    if shutil.which("open"):
        subprocess.run(["open", str(path)], check=False)
