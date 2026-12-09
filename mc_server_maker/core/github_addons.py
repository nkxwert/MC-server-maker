"""Your own plugins from GitHub: their latest release's .jar, found by search and kept up to date.

A plugin that isn't on Modrinth can still be searched and installed when its GitHub repository
publishes releases with the .jar attached (e.g. nkxwert/fh-mc). The repositories are listed in the
app settings. Public repositories only: GitHub's API is used without signing in.
"""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from mc_server_maker.core import addons, net
from mc_server_maker.core.tasks import Task
from mc_server_maker.i18n import t

API = "https://api.github.com"
DEFAULT_REPOS = ["nkxwert/fh-mc"]
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class GitHubError(Exception):
    pass


@dataclass
class Plugin:
    repo: str  # owner/name
    name: str  # the plugin's name, from its jar file name (FHBattleRoyale-0.1.0.jar -> FHBattleRoyale)
    version: str  # of the latest release
    jar_name: str
    jar_url: str
    description: str = ""
    author: str = ""
    icon_url: str = ""
    page_url: str = ""


@dataclass
class Update:
    """Shaped like modrinth.Update, so the same updates dialog lists both."""
    path: Path
    title: str
    old_version: str
    new: dict = field(default_factory=dict)  # {"version_number": ...}
    plugin: Optional[Plugin] = None


def clean_repos(text_or_list) -> List[str]:
    """'owner/name' entries from settings or typed text (also accepts github.com/owner/name links)."""
    items = text_or_list if isinstance(text_or_list, list) else re.split(r"[\s,]+", text_or_list or "")
    out = []
    for item in items:
        item = item.strip().removesuffix(".git").rstrip("/")
        item = re.sub(r"^(https?://)?(www\.)?github\.com/", "", item)
        if _REPO_RE.match(item) and item.lower() not in (r.lower() for r in out):
            out.append(item)
    return out


def _get(path: str):
    try:
        return net.get_json(API + path)
    except net.NetError as e:
        raise GitHubError(t("Couldn't reach GitHub: {err}", err=e)) from e


def plugin_name(jar_name: str, version: str) -> str:
    """FHBattleRoyale-0.1.0.jar -> FHBattleRoyale."""
    stem = jar_name[:-4] if jar_name.lower().endswith(".jar") else jar_name
    for v in (version, version.lstrip("vV")):
        if v and stem.endswith("-" + v):
            return stem[: -len(v) - 1]
    return re.sub(r"[-_]v?\d[\w.+-]*$", "", stem) or stem


def fetch(repo: str) -> Optional[Plugin]:
    """The latest release of `repo` that has a .jar, or None."""
    rel = _get(f"/repos/{repo}/releases/latest")
    jars = [a for a in (rel or {}).get("assets", []) if str(a.get("name", "")).lower().endswith(".jar")]
    if not jars:
        return None
    jar = jars[0]
    version = str(rel.get("tag_name") or rel.get("name") or "").lstrip("vV")
    info = {}
    try:
        info = _get(f"/repos/{repo}") or {}
    except GitHubError:
        pass
    owner = info.get("owner") or {}
    return Plugin(
        repo=repo, name=plugin_name(jar["name"], version), version=version,
        jar_name=jar["name"], jar_url=jar.get("browser_download_url", ""),
        description=info.get("description") or f"github.com/{repo}",
        author=owner.get("login") or repo.split("/")[0], icon_url=owner.get("avatar_url") or "",
        page_url=rel.get("html_url") or f"https://github.com/{repo}")


def search(repos: List[str], query: str = "") -> List[Plugin]:
    """Your plugins matching the search words (all of them for an empty search)."""
    words = query.lower().split()
    found = []
    for repo in repos:
        try:
            p = fetch(repo)
        except GitHubError:
            continue
        if not p:
            continue
        hay = f"{p.name} {p.repo} {p.description}".lower()
        if all(w in hay for w in words):
            found.append(p)
    return found


def installed_jar(meta, plugin: Plugin) -> Optional[Path]:
    """The installed jar of this plugin (on or off), matched by the name inside it or the file name."""
    for a in addons.list_addons(meta):
        if a.name.lower() == plugin.name.lower() or a.file_name.lower().startswith(plugin.name.lower() + "-"):
            return a.path
    return None


def _version_key(v: str) -> Tuple:
    return tuple(int(n) for n in re.findall(r"\d+", v)) or (0,)


def newer(new: str, old: str) -> bool:
    return bool(new) and _version_key(new) > _version_key(old or "0")


def install(meta, plugin: Plugin, task: Optional[Task] = None, replace: Optional[Path] = None) -> Path:
    """Download the release's jar into the plugins folder; `replace` (an older jar) is removed after."""
    task = task or Task()
    folder = addons.addon_dir(meta)
    if not folder:
        raise GitHubError(t("{software} doesn't support plugins or mods.", software=meta.software_name))
    folder.mkdir(parents=True, exist_ok=True)
    name = Path(plugin.jar_name).name
    keep_off = bool(replace) and replace.name.endswith(addons.DISABLED_SUFFIX)
    dest = folder / (name + (addons.DISABLED_SUFFIX if keep_off else ""))
    part = dest.with_name(dest.name + ".part")
    task.log(t("Downloading {file}...", file=name))
    net.download(plugin.jar_url, part, task)
    try:
        os.replace(part, dest)
        if replace and replace.resolve() != dest.resolve() and replace.exists():
            replace.unlink()
    except OSError as e:
        part.unlink(missing_ok=True)
        raise GitHubError(t("{file} is in use by the running server. Stop the server, then try again.",
                            file=(replace or dest).name)) from e
    return dest


def check_updates(meta, repos: List[str]) -> List[Update]:
    """Newer releases of your plugins that are installed on this server."""
    updates = []
    for repo in repos:
        try:
            p = fetch(repo)
        except GitHubError:
            continue
        if not p:
            continue
        path = installed_jar(meta, p)
        if not path:
            continue
        old = addons.read_info(path).version
        if newer(p.version, old):
            updates.append(Update(path, p.name, old, {"version_number": p.version}, p))
    return updates
