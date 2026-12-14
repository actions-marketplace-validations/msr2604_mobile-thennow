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
_MEDIA = ("gif", "side", "before", "after", "changes")
_ORDER = {"unexpected change": -1, "changed": 0, "new on head": 1, "not compared": 2,
          "could not reach": 3, "needs sign-in": 4, "no visible change": 5}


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
    found = gitio.run(gh(), "api", "--paginate", f"repos/{repo}/issues/{pr}/comments",
                      "--jq", f'.[] | select(.body | startswith("{MARKER}")) | .id',
                      cwd=Path.cwd()).split()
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
    link."""
    every = sorted(run["journeys"], key=lambda j: _ORDER.get(j["status"], 9))
    alarms = [j for j in every if j["status"] == "unexpected change"]
    checked = [j for j in every if j.get("kind") == "control" and j not in alarms]
    journeys = [j for j in every if j.get("kind") != "control"]
    shown = [j for j in journeys if j["status"] != "no visible change"]
    quiet = [j for j in journeys if j["status"] == "no visible change"]
    lines = [MARKER, "### thennow: before and after", "",
             f"`{run['base'][:7]}` → `{run['head'][:7]}` · {run['platform']}"
             + (f" · {run['variant']}" if run.get("variant") else "")
             + f" · {_class_words(run['pr_class'])}"
             + (" · recorded from a local checkout with uncommitted work"
                if run.get("local") else ""), ""]
    if alarms:
        lines += ["**Unexpected change:** these screens changed, but the finder says this PR "
                  "does not touch them.", "",
                  "| Screen | Why | Status | Before → after |", "|---|---|---|---|"]
        lines += [_row(j, url, places) for j in alarms]
        lines.append("")
    if not journeys:
        lines += ["No screen is expected to change, so nothing was recorded.", ""]
    if shown:
        lines += ["| Screen | Why | Status | Before → after |", "|---|---|---|---|"]
        lines += [_row(j, url, places) for j in shown]
        lines.append("")
    if quiet:
        lines += [f"<details><summary>No visible change ({len(quiet)})</summary>", "",
                  "| Screen | Why | Status | Before → after |", "|---|---|---|---|"]
        lines += [_row(j, url, places) for j in quiet]
        lines += ["", "</details>", ""]
    if checked:
        lines += ["Also replayed as a check, expected unchanged: "
                  + "; ".join(f"{title(j['name'])} ({j['status']})" for j in checked), ""]
    if run.get("skipped"):
        lines += ["Not recorded: " + "; ".join(run["skipped"]), ""]
    secs = run.get("seconds", {})
    built = secs.get("build_base", 0) + secs.get("build_head", 0)
    took = [f"{secs.get('total', 0):g} s"] + ([f"builds {built:g} s"] if built else [])
    if run.get("model_calls"):
        took.append(f"{run['model_calls']} model calls")
    lines.append(f"<sub>thennow {run['version']} · {' · '.join(took)} · run {run['id']}</sub>")
    return "\n".join(lines)


def _row(j: dict[str, Any], url: Any, places: dict[str, str]) -> str:
    status = j["status"]
    if status == "changed" and j.get("differ"):
        status += " (" + ", ".join("at launch" if n == 0 else f"after step {n}"
                                   for n in j["differ"]) + ")"
    if j.get("detail"):
        status += f": {_cell(j['detail'])}"
    gif = places.get(f"{j['name']}/gif")
    side = places.get(f"{j['name']}/side")
    after = places.get(f"{j['name']}/after")
    media = ""
    if gif:
        media = f'<img src="{url(gif, True)}" width="360">'
    if side:
        media += f" [video]({url(side, False)})"
    elif after:
        media += f" [after]({url(after, False)})"
    changes = places.get(f"{j['name']}/changes")
    if changes:
        media += f" [what changed]({url(changes, True)})"
    steps = " → ".join(_step_words(s) for s in j.get("steps", [])) or "app start"
    return (f"| **{_cell(title(j['name']))}**<br><sub>`{_cell(j['name'])}` · {_cell(steps)}"
            f"</sub> | {_cell(j['why'])} "
            f"| {status} | {media or '-'} |")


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


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name).strip("-").lower() or "journey"


# ---- local page ------------------------------------------------------------------------------
def page(run: dict[str, Any], folder: Path) -> Path:
    """`report.html` next to the media, with videos that play in a browser (R24)."""
    rows = []
    for j in sorted(run["journeys"], key=lambda j: _ORDER.get(j["status"], 9)):
        vids = "".join(
            f'<figure><video src="{html.escape(_rel(j["files"][k], folder))}"'
            f' controls muted loop width="300"></video><figcaption>{k}</figcaption></figure>'
            for k in ("before", "after") if j["files"].get(k))
        if j["files"].get("changes"):
            vids += (f'<figure><img src="{html.escape(_rel(j["files"]["changes"], folder))}"'
                     ' width="300"><figcaption>what changed</figcaption></figure>')
        steps = " → ".join(_step_words(s) for s in j.get("steps", [])) or "app start"
        tag = " (control)" if j.get("kind") == "control" else ""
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
· {html.escape(_class_words(run['pr_class']))}</p>{''.join(rows) or '<p>Nothing to record.</p>'}
</body></html>"""
    out = folder / "report.html"
    out.write_text(doc, encoding="utf-8")
    return out


def _rel(path: str, folder: Path) -> str:
    return Path(path).relative_to(folder).as_posix()


def open_page(path: Path) -> None:
    if shutil.which("open"):
        subprocess.run(["open", str(path)], check=False)
