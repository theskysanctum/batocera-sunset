"""Core logic for Sunset, the add-ons app for Batocera.

This module does not import pygame. Tests can call it without a screen.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

SITE_URL = "https://theskysanctum.com"
DEFAULT_USERDATA = "/userdata"
APP_NAME = "Sunset"
APP_VERSION = "1.1"
THEME_FOLDER = "Night Sky"
USER_AGENT = "SunsetAddons/1.1"
CHUNK_SIZE = 64 * 1024
GITHUB_API = "https://api.github.com"
GITHUB_CODELOAD = "https://codeload.github.com"
DEFAULT_CATEGORY = "Other"
BUILTIN_CATEGORY_ORDER = ("Discs & Drives", "Themes", "Game Downloads")

# SkyDisc is installed straight from its GitHub archive. Its own install.sh is
# not used.
SKYDISC_REPO = "theskysanctum/batocera-skydisc"
SKYDISC_BRANCH = "main"
SKYDISC_SERVICE = "skydisc_loader"
XISO_URL = (
    "https://github.com/XboxDev/extract-xiso/releases/download/"
    "build-202609111233/extract-xiso_Linux.zip"
)
XISO_SHA256 = "c4b9fbf86b57c74d07fb643522740ae82034d8280ccde24528752cd1cb0b798d"
# RGSX is installed from its official release ZIP. Sunset unpacks only the
# ports/ folder and merges it into the user's ports folder.
RGSX_URL = (
    "https://github.com/RetroGameSets/RGSX/releases/latest/download/"
    "RGSX_full_latest.zip"
)
RGSX_GAMELIST_PATHS = ("./RGSX/RGSX.sh", "./RGSX.sh")
RGSX_GAMELIST_FIELDS = {
    "path": "./RGSX/RGSX.sh",
    "name": "RGSX",
    "desc": "Retro Games Sets X - Games Downloader",
    "image": "./images/RGSX.png",
    "video": "./videos/RGSX.mp4",
    "marquee": "./images/RGSX.png",
    "thumbnail": "./images/RGSX.png",
    "fanart": "./images/RGSX.png",
    "rating": "1",
    "releasedate": "20250620T165718",
    "developer": "RetroGameSets.fr",
    "genre": "Various / Utilities",
}
BATOCERA_SERVICES = "/usr/bin/batocera-services"
BATOCERA_SAVE_OVERLAY = "/usr/bin/batocera-save-overlay"
SKYDISC_MEDIA_DIR = "/media"
THEMES_DIR = "/usr/share/emulationstation/themes"
BUILTIN_THEME = "es-theme-carbon"
THEME_LOGO_FILES = ("skydisc.svg", "skydisc-w.svg", "skydisc.png", "skydisc-w.png")
THEME_LOGO_PROBES = (
    "ports", "snes", "nes", "megadrive", "psx", "gba", "n64", "c64",
    "atari2600", "dreamcast", "amiga500", "gb", "gbc", "mame", "pcengine",
    "saturn", "segacd", "tic80", "wii", "3do", "gamegear", "mastersystem",
)
THEME_LOGO_EXTS = (".svg", ".png")
SKYDISC_THEME_COPIES = "system/skydisc-theme-copies.json"

Progress = Callable[[str, int, "int | None"], None]


class InstallError(Exception):
    """An install problem with a message that can be shown to the user."""


@dataclass(frozen=True)
class Addon:
    key: str
    name: str
    tag: str
    description: str
    category: str
    kind: str
    target: str
    installed_paths: tuple[str, ...] = ()
    branch: str = ""
    done_title: str = ""
    done_message: str = ""


BUILTIN_ADDONS: tuple[Addon, ...] = (
    Addon(
        key="skydisc",
        name="SkyDisc",
        tag="Disc loader and builder",
        description=(
            "Play burned discs and disc folders from a drive or USB stick. "
            "Adds the SkyDisc system, a drive scanner and a disc builder."
        ),
        category="Discs & Drives",
        kind="skydisc",
        target=SKYDISC_REPO,
        installed_paths=(
            "system/skydisc/bin/skydisc-scan",
            "system/configs/emulationstation/es_systems_skydisc.cfg",
        ),
        done_title="SkyDisc installed",
        done_message=(
            "Restart EmulationStation or reboot if the SkyDisc system does not show."
        ),
    ),
    Addon(
        key="nightsky",
        name="Night Sky",
        tag="EmulationStation theme",
        description=(
            "A dark theme for Batocera 44: a flat Carbon-style system row on a "
            "pixel gradient, a clean game list, themed menus, 261 platform logos "
            "and 13 automatic collection logos."
        ),
        category="Themes",
        kind="nightsky",
        target="/batocera/night-sky/night-sky.zip",
        installed_paths=(f"themes/{THEME_FOLDER}/theme.xml",),
        done_title="Night Sky installed",
        done_message=(
            "Restart EmulationStation, or pick Night Sky in "
            "User Interface Settings > Theme Set."
        ),
    ),
    Addon(
        key="rgsx",
        name="RGSX",
        tag="Game and BIOS downloader",
        description=(
            "Download games and BIOS files for Batocera from the Ports menu. "
            "Adds the RGSX port."
        ),
        category="Game Downloads",
        kind="rgsx",
        target=RGSX_URL,
        installed_paths=("roms/ports/RGSX/RGSX.sh",),
        done_title="RGSX installed",
        done_message=(
            "Restart EmulationStation, or update the Ports game list if "
            "RGSX does not show."
        ),
    ),
)

BUILTIN_BY_KEY = {addon.key: addon for addon in BUILTIN_ADDONS}


def log_path(userdata: str | Path) -> Path:
    return Path(userdata) / "system" / "logs" / "sunset.log"


def log_message(userdata: str | Path, message: str) -> None:
    """Append a line to the add-on log. Never raise."""
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        path = log_path(userdata)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for line in str(message).splitlines() or [""]:
                handle.write(f"{stamp} {line}\n")
    except OSError:
        pass


def repos_path(userdata: str | Path) -> Path:
    return Path(userdata) / "system" / "sunset" / "repos.json"


def repo_marker_path(userdata: str | Path, repo: str) -> Path:
    name = repo.casefold().replace("/", "__") + ".installed"
    return Path(userdata) / "system" / "sunset" / "installed" / name


OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")


def parse_repo_spec(text: str) -> str:
    """Turn 'owner/repo' (or a github.com URL) into 'owner/repo'."""
    value = str(text or "").strip()
    lower = value.lower()
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if lower.startswith(prefix):
            value = value[len(prefix):]
            break
    value = value.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if value.lower().endswith(".git"):
        value = value[:-4]
    parts = value.split("/")
    if len(parts) != 2:
        raise InstallError("Use owner/repo, for example theskysanctum/batocera-skydisc.")
    owner, repo = parts
    if (
        not OWNER_RE.fullmatch(owner)
        or not REPO_RE.fullmatch(repo)
        or repo in (".", "..")
    ):
        raise InstallError(f"Not a GitHub owner/repo name: {value}")
    return f"{owner}/{repo}"


def normalize_category(text: str | None) -> str:
    name = " ".join(str(text or "").split())[:32].strip()
    if not name:
        return DEFAULT_CATEGORY
    for known in BUILTIN_CATEGORY_ORDER:
        if name.casefold() == known.casefold():
            return known
    return name


def load_repo_records(userdata: str | Path) -> list[dict]:
    """Read the user repo catalog. Bad files or entries are skipped."""
    path = repos_path(userdata)
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log_message(userdata, f"Cannot read {path}: {exc}")
        return []
    items = data.get("repos") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    records = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            repo = parse_repo_spec(item.get("repo", ""))
        except InstallError:
            continue
        key = repo.casefold()
        if key in seen:
            continue
        seen.add(key)
        record = {"repo": repo, "category": normalize_category(item.get("category"))}
        for field in ("name", "description", "branch"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                continue
            value = value.strip()
            if field == "branch" and (
                not BRANCH_RE.fullmatch(value) or ".." in value
            ):
                continue
            record[field] = value
        records.append(record)
    return records


def save_repo_records(userdata: str | Path, records: list[dict]) -> None:
    path = repos_path(userdata)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        text = json.dumps({"repos": records}, indent=2, ensure_ascii=False) + "\n"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        raise InstallError(f"Cannot write {path}: {exc}") from exc


def _github_api_base() -> str:
    return os.environ.get("SUNSET_GITHUB_API", GITHUB_API).rstrip("/")


def _codeload_base() -> str:
    return os.environ.get("SUNSET_GITHUB_CODELOAD", GITHUB_CODELOAD).rstrip("/")


def github_repo_info(repo: str) -> dict | None:
    """Get the name, description and default branch from the GitHub API."""
    url = f"{_github_api_base()}/repos/{repo}"
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            data = json.loads(response.read(256 * 1024).decode("utf-8", "replace"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    info: dict[str, str] = {}
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        info["name"] = name.strip()
    description = data.get("description")
    if isinstance(description, str) and description.strip():
        info["description"] = " ".join(description.split())
    branch = data.get("default_branch")
    if isinstance(branch, str) and branch.strip():
        branch = branch.strip()
        if BRANCH_RE.fullmatch(branch) and ".." not in branch:
            info["branch"] = branch
    return info or None


def make_repo_addon(record: dict) -> Addon:
    repo = record["repo"]
    name = record.get("name") or repo.split("/")[1]
    return Addon(
        key=f"github:{repo.casefold()}",
        name=name,
        tag=f"GitHub · {repo}",
        description=record.get("description") or f"GitHub add-on repository {repo}.",
        category=normalize_category(record.get("category")),
        kind="github",
        target=repo,
        branch=record.get("branch", ""),
        done_title=f"{name} installed",
        done_message=(
            "The install script finished. Restart EmulationStation if the add-on does not show."
        ),
    )


def add_repo(userdata: str | Path, spec: str, category: str | None = None) -> Addon:
    """Add or move a GitHub repo in the user catalog."""
    repo = parse_repo_spec(spec)
    records = load_repo_records(userdata)
    existing = next(
        (r for r in records if r["repo"].casefold() == repo.casefold()), None
    )
    record = {"repo": repo, "category": normalize_category(category)}
    info = github_repo_info(repo)
    if info:
        record.update(info)
    elif existing:
        for field in ("name", "description", "branch"):
            if existing.get(field):
                record[field] = existing[field]
    if existing is None:
        records.append(record)
    else:
        records[records.index(existing)] = record
    save_repo_records(userdata, records)
    addon = make_repo_addon(record)
    log_message(userdata, f"Catalog: added {repo} to {addon.category}")
    return addon


def remove_repo(userdata: str | Path, spec: str) -> bool:
    """Remove a GitHub repo from the user catalog. Return True if it was there."""
    repo = parse_repo_spec(spec)
    records = load_repo_records(userdata)
    kept = [r for r in records if r["repo"].casefold() != repo.casefold()]
    if len(kept) == len(records):
        return False
    save_repo_records(userdata, kept)
    log_message(userdata, f"Catalog: removed {repo}")
    return True


def load_catalog(userdata: str | Path) -> tuple[Addon, ...]:
    """Our built-in add-ons plus the user's GitHub repos."""
    addons = list(BUILTIN_ADDONS)
    seen = {addon.key for addon in addons}
    for record in load_repo_records(userdata):
        addon = make_repo_addon(record)
        if addon.key not in seen:
            addons.append(addon)
            seen.add(addon.key)
    return tuple(addons)


def group_addons(addons) -> list[tuple[str, list[Addon]]]:
    """Group add-ons by category. Built-in categories come first."""
    groups: dict[str, list[Addon]] = {}
    for addon in addons:
        groups.setdefault(addon.category, []).append(addon)
    known = [name for name in BUILTIN_CATEGORY_ORDER if name in groups]
    rest = sorted((name for name in groups if name not in known), key=str.casefold)
    return [(name, groups[name]) for name in known + rest]


def find_addon(key: str, userdata: str | Path) -> Addon | None:
    for addon in load_catalog(userdata):
        if addon.key == key:
            return addon
    return None


def is_installed(addon: Addon | str, userdata: str | Path) -> bool:
    """Return True when the add-on is installed for this userdata."""
    if isinstance(addon, str):
        addon = find_addon(addon, userdata)
    if addon is None:
        return False
    if addon.kind == "github":
        return repo_marker_path(userdata, addon.target).is_file()
    root = Path(userdata)
    return all((root / rel).is_file() for rel in addon.installed_paths)


def addon_url(base_url: str, addon: Addon) -> str:
    return base_url.rstrip("/") + addon.target


def download_file(
    url: str,
    dest: Path,
    progress: Progress | None = None,
    stage: str = "Downloading...",
    timeout: float = 30.0,
) -> None:
    """Download url to dest and report bytes done."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    done = 0
    total: int | None = None
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            length = response.headers.get("Content-Length")
            if length and length.isdigit():
                total = int(length) or None
            if progress:
                progress(stage, done, total)
            with dest.open("wb") as handle:
                while True:
                    chunk = response.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    handle.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(stage, done, total)
    except urllib.error.HTTPError as exc:
        raise InstallError(f"The server answered HTTP {exc.code} for {url}.") from exc
    except urllib.error.URLError as exc:
        raise InstallError(
            f"Cannot reach {url}. Check the internet connection. ({exc.reason})"
        ) from exc
    except TimeoutError as exc:
        raise InstallError(f"The download timed out: {url}") from exc
    except OSError as exc:
        raise InstallError(f"Cannot download {url}: {exc}") from exc
    if total is not None and done < total:
        raise InstallError("The download stopped before the file was complete.")


def _run_command(args: list[str], cwd: Path, timeout: float = 900.0):
    try:
        return subprocess.run(
            args,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise InstallError(f"Needed program was not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise InstallError("The installer took too long and was stopped.") from exc
    except OSError as exc:
        raise InstallError(f"Cannot run the installer: {exc}") from exc


def _last_error_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.upper().startswith("ERROR"):
            return line
    return lines[-1] if lines else "No output."


def _skydisc_archive_url() -> str:
    override = os.environ.get("SUNSET_SKYDISC_ARCHIVE_URL", "").strip()
    if override:
        return override
    return f"{_codeload_base()}/{SKYDISC_REPO}/tar.gz/refs/heads/{SKYDISC_BRANCH}"


def _services_cmd(userdata: Path) -> str | None:
    """Return batocera-services on a real Batocera /userdata target."""
    if os.path.abspath(str(userdata)) != os.path.abspath(DEFAULT_USERDATA):
        return None
    path = os.environ.get("SUNSET_BATOCERA_SERVICES") or BATOCERA_SERVICES
    if os.path.isfile(path) and os.access(path, os.X_OK):
        return path
    return None


def _call_services(
    services: str, verb: str, required: bool, userdata: Path
) -> bool:
    try:
        result = subprocess.run(
            [services, verb, SKYDISC_SERVICE],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            errors="replace", timeout=120.0,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        message = f"Cannot {verb} the SkyDisc service: {exc}"
        if required:
            raise InstallError(message) from exc
        log_message(userdata, "SkyDisc: warning: " + message)
        return False
    output = (result.stdout or "").strip()
    if output:
        log_message(userdata, f"SkyDisc services {verb} {SKYDISC_SERVICE}: {output}")
    if result.returncode != 0:
        message = (
            f"Cannot {verb} the SkyDisc service (exit code {result.returncode}): "
            f"{_last_error_line(result.stdout or '')}"
        )
        if required:
            raise InstallError(message)
        log_message(userdata, "SkyDisc: warning: " + message)
        return False
    return True


def _cleanup_bios_leftovers(userdata: Path) -> None:
    """Run the old SkyDisc BIOS cleanup helper before replacing its files."""
    helper = userdata / "system/skydisc/lib/skydisc_bios.py"
    if not helper.is_file():
        return
    env = dict(os.environ)
    env["SKYDISC_BIOS_DIR"] = str(userdata / "bios")
    env["SKYDISC_BIOS_STATE"] = str(userdata / "system/skydisc/bios-state.json")
    try:
        subprocess.run(
            [sys.executable or "python3", str(helper), "--cleanup"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60.0,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def _theme_logo_sources(src_dir: Path) -> dict[str, bytes]:
    """SkyDisc logo files from the installed overlay, keyed by file name."""
    sources = {}
    for name in THEME_LOGO_FILES:
        path = src_dir / name
        if not path.is_file() or path.is_symlink():
            continue
        try:
            sources[name] = path.read_bytes()
        except OSError:
            continue
    return sources


def _load_theme_copies(userdata: Path) -> dict[str, dict[str, object]]:
    """Logo files written by SkyDisc, keyed by path with their SHA-256."""
    path = userdata / SKYDISC_THEME_COPIES
    copies: dict[str, dict[str, object]] = {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copies
    entries = data.get("copies") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return copies
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        target = entry.get("path")
        digest = entry.get("sha256")
        is_system = entry.get("system")
        if (
            isinstance(target, str)
            and isinstance(digest, str)
            and len(digest) == 64
            and isinstance(is_system, bool)
        ):
            copies[target] = {"sha256": digest, "system": is_system}
    return copies


def _prune_theme_copies(copies: dict[str, dict[str, object]]) -> None:
    """Forget recorded logo files that are gone or changed by the user."""
    for target in list(copies):
        path = Path(target)
        try:
            if (
                path.is_symlink()
                or not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest()
                != copies[target]["sha256"]
            ):
                del copies[target]
        except OSError:
            del copies[target]


def _write_theme_copies(
    userdata: Path, copies: dict[str, dict[str, object]]
) -> None:
    path = userdata / SKYDISC_THEME_COPIES
    if not copies:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError as exc:
            log_message(userdata, f"SkyDisc: warning: cannot remove {path}: {exc}")
        return
    temp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "copies": [
                {"path": target, **copies[target]} for target in sorted(copies)
            ]
        }
        temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.chmod(temp, 0o644)
        os.replace(temp, path)
    except OSError as exc:
        try:
            temp.unlink()
        except OSError:
            pass
        log_message(userdata, f"SkyDisc: warning: cannot write {path}: {exc}")


def _iter_themes(userdata: Path) -> list[tuple[Path, bool]]:
    """Theme folders userdata and EmulationStation use: (folder, is_system)."""
    system_root = Path(os.environ.get("SUNSET_THEMES_DIR") or THEMES_DIR)
    roots = (
        (userdata / "themes", False),
        (system_root, True),
        (userdata / "system/configs/emulationstation/themes", False),
    )
    found = []
    seen = set()
    for root, is_system in roots:
        if root.is_symlink() or not root.is_dir():
            continue
        try:
            children = sorted(root.iterdir())
        except OSError:
            continue
        for theme_dir in children:
            if (
                theme_dir.name.startswith(".")
                or theme_dir.is_symlink()
                or not theme_dir.is_dir()
            ):
                continue
            key = os.path.normcase(os.path.abspath(str(theme_dir)))
            if key in seen:
                continue
            seen.add(key)
            found.append((theme_dir, is_system))
    return found


def _theme_logo_dirs(theme_dir: Path) -> list[tuple[Path, set[str]]]:
    """Find the folders in a theme that hold its per-system logos."""
    candidates = []
    for base, dirs, files in os.walk(theme_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        base_path = Path(base)
        if base_path.is_symlink():
            dirs[:] = []
            continue
        hits = set()
        exts = set()
        for name in files:
            path = Path(name)
            ext = path.suffix.lower()
            if ext in THEME_LOGO_EXTS and path.stem.casefold() in THEME_LOGO_PROBES:
                hits.add(path.stem.casefold())
                exts.add(ext)
        if len(hits) < 4:
            continue
        rel = base_path.relative_to(theme_dir)
        named_logo = any(
            "logo" in part.casefold() or "loghi" in part.casefold()
            for part in rel.parts
        )
        candidates.append(
            (named_logo, len(hits), len(rel.parts), base_path, exts)
        )
    if not candidates:
        return []
    named = [item for item in candidates if item[0]]
    if not named:
        best = max(candidates, key=lambda item: (item[1], -item[2]))
        return [(best[3], best[4])]
    named.sort(key=lambda item: (item[2], str(item[3])))
    kept = []
    for item in named:
        if any(parent in item[3].parents for _, _, _, parent, _ in kept):
            continue
        kept.append(item)
    return [(item[3], item[4]) for item in kept]


def _remove_theme_override(userdata: Path) -> bool:
    """Remove a <userdata>/roms/skydisc/theme.xml made by an old SkyDisc."""
    target = userdata / "roms/skydisc/theme.xml"
    if not target.is_file() or target.is_symlink():
        return False
    try:
        made_by_skydisc = "skydisc-system-theme" in target.read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        made_by_skydisc = False
    if not made_by_skydisc:
        return False
    _remove_file(target)
    return True


def _remove_old_theme_wrapper(userdata: Path) -> bool:
    """Remove the old Carbon wrapper theme made by an old SkyDisc."""
    wrapper = userdata / "system/configs/emulationstation/themes" / BUILTIN_THEME
    if not (wrapper / ".skydisc-theme").is_file():
        return False
    _remove_tree(wrapper)
    return True


def _save_overlay_cmd(userdata: Path) -> str | None:
    override = os.environ.get("SUNSET_SAVE_OVERLAY", "").strip()
    if override:
        if os.path.isfile(override) and os.access(override, os.X_OK):
            return override
        return None
    if os.path.abspath(str(userdata)) != os.path.abspath(DEFAULT_USERDATA):
        return None
    found = shutil.which("batocera-save-overlay")
    if found:
        return found
    if os.path.isfile(BATOCERA_SAVE_OVERLAY) and os.access(BATOCERA_SAVE_OVERLAY, os.X_OK):
        return BATOCERA_SAVE_OVERLAY
    return None


def _save_overlay(userdata: Path) -> None:
    """Persist logo copies made in built-in themes under /usr/share."""
    cmd = _save_overlay_cmd(userdata)
    if not cmd:
        return
    try:
        result = subprocess.run(
            [cmd],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            errors="replace", timeout=300.0,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_message(
            userdata,
            f"SkyDisc: warning: cannot save the Batocera overlay for theme logos: {exc}",
        )
        return
    output = (result.stdout or "").strip()
    if output:
        log_message(userdata, "SkyDisc overlay save output: " + output.replace("\n", " | "))
    if result.returncode != 0:
        log_message(
            userdata,
            "SkyDisc: warning: batocera-save-overlay failed (exit code "
            f"{result.returncode}): {_last_error_line(output)}; built-in theme "
            "logo copies may be lost after a reboot. Run batocera-save-overlay "
            "from SSH to keep them.",
        )
        return
    log_message(
        userdata,
        "SkyDisc: saved the Batocera overlay for built-in theme logo copies.",
    )


def _install_theme_logos(userdata: Path) -> None:
    """Put SkyDisc logos into installed themes, so any selected theme works."""
    src_dir = userdata / "system/skydisc/theme"
    if not (src_dir / "skydisc.svg").is_file():
        log_message(
            userdata,
            "SkyDisc: warning: the SkyDisc logo is missing from the archive; "
            "themes were left unchanged.",
        )
        return
    override = userdata / "roms/skydisc/theme.xml"
    override_exists = override.exists() or override.is_symlink()
    if _remove_theme_override(userdata):
        log_message(
            userdata,
            "SkyDisc: old system theme override removed; the selected theme is used.",
        )
    elif override_exists:
        log_message(
            userdata,
            f"SkyDisc: warning: {override} exists and was not made by SkyDisc; "
            "left unchanged. It overrides the selected theme for SkyDisc.",
        )
    if _remove_old_theme_wrapper(userdata):
        log_message(userdata, "SkyDisc: old theme wrapper removed.")
    sources = _theme_logo_sources(src_dir)
    copies = _load_theme_copies(userdata)
    _prune_theme_copies(copies)
    installed = 0
    found_any = False
    system_changed = False
    for theme_dir, is_system in _iter_themes(userdata):
        for logo_dir, exts in _theme_logo_dirs(theme_dir):
            found_any = True
            for name, data in sorted(sources.items()):
                if Path(name).suffix.lower() not in exts:
                    continue
                target = logo_dir / name
                if target.exists() or target.is_symlink():
                    continue
                try:
                    target.write_bytes(data)
                    os.chmod(target, 0o644)
                except OSError as exc:
                    log_message(userdata, f"SkyDisc: warning: cannot write {target}: {exc}")
                    continue
                copies[str(target)] = {
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "system": is_system,
                }
                installed += 1
                if is_system:
                    system_changed = True
    _write_theme_copies(userdata, copies)
    if not found_any:
        log_message(
            userdata,
            "SkyDisc: warning: no theme logo folders were found; SkyDisc uses "
            "the selected theme with a text logo.",
        )
    elif installed:
        log_message(
            userdata,
            f"SkyDisc: installed {installed} logo copies in the installed themes.",
        )
    if system_changed:
        _save_overlay(userdata)


def _install_extract_xiso(userdata: Path, progress: Progress | None = None) -> None:
    """Fetch extract-xiso (pinned release and checksum) for Xbox XISO jobs."""
    if os.environ.get("SUNSET_SKIP_XISO", "") == "1":
        log_message(userdata, "SkyDisc: extract-xiso download skipped (SUNSET_SKIP_XISO=1).")
        return
    url = os.environ.get("SUNSET_XISO_URL") or XISO_URL
    expected = (os.environ.get("SUNSET_XISO_SHA256") or XISO_SHA256).lower()
    work = userdata / "system/skydisc/.xiso-download"
    shutil.rmtree(work, ignore_errors=True)
    try:
        work.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log_message(userdata, f"SkyDisc: warning: cannot make {work}: {exc}")
        return
    archive = work / "extract-xiso.zip"
    try:
        download_file(url, archive, progress, "Downloading extract-xiso...")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest != expected:
            log_message(
                userdata,
                "SkyDisc: warning: the extract-xiso download has the wrong "
                "checksum; it was not installed.",
            )
            return
        with zipfile.ZipFile(archive) as zf:
            binary = zf.read("extract-xiso")
            try:
                license_text = zf.read("LICENSE.TXT")
            except KeyError:
                license_text = None
        dest = userdata / "system/skydisc/bin/extract-xiso"
        dest.write_bytes(binary)
        os.chmod(dest, 0o755)
        if license_text is not None:
            license_dest = userdata / "system/skydisc/licenses/extract-xiso-LICENSE.TXT"
            license_dest.parent.mkdir(parents=True, exist_ok=True)
            license_dest.write_bytes(license_text)
            os.chmod(license_dest, 0o644)
        log_message(userdata, "SkyDisc: extract-xiso installed.")
    except InstallError as exc:
        log_message(
            userdata,
            f"SkyDisc: warning: cannot download extract-xiso from {url}: {exc}",
        )
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        log_message(
            userdata,
            f"SkyDisc: warning: cannot unpack extract-xiso from the download: {exc}",
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _check_chdman(userdata: Path) -> None:
    found = None
    for candidate in ("/usr/bin/chdman", "/usr/bin/mame/chdman"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            found = candidate
            break
    if found is None:
        found = shutil.which("chdman")
    if found:
        log_message(userdata, f"SkyDisc: chdman found at {found}.")
    else:
        log_message(
            userdata,
            "SkyDisc: warning: chdman was not found. CHD jobs need it.",
        )


def _es_reload() -> None:
    """Best effort: ask a running EmulationStation to reload its game lists."""
    base = os.environ.get("SUNSET_ES_URL", "http://127.0.0.1:1234").rstrip("/")
    try:
        with urllib.request.urlopen(base + "/isIdle", timeout=1.0) as response:
            idle = response.read(64).lower()
    except OSError:
        return
    if b"true" not in idle:
        return
    try:
        urllib.request.urlopen(base + "/reloadgames", timeout=2.0).read(64)
    except OSError:
        pass


SKYDISC_REQUIRED_FILES = (
    "system/skydisc/bin/skydisc-scan",
    "system/skydisc/bin/skydisc-launch",
    "system/skydisc/bin/skydisc-builder",
    "system/skydisc/bin/xorriso",
    "system/services/skydisc_loader",
    "system/configs/emulationstation/es_systems_skydisc.cfg",
    "system/skydisc/platforms.json",
)


def _copy_skydisc_overlay(overlay: Path, userdata: Path) -> None:
    system_dir = userdata / "system"
    target = system_dir / "skydisc"
    try:
        (system_dir / "services").mkdir(parents=True, exist_ok=True)
        (system_dir / "configs/emulationstation").mkdir(parents=True, exist_ok=True)
        (userdata / "roms/skydisc").mkdir(parents=True, exist_ok=True)
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(
            overlay / "system/skydisc", target,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        for folder in [target, *(p for p in target.rglob("*") if p.is_dir())]:
            os.chmod(folder, 0o755)
        for path in (p for p in target.rglob("*") if p.is_file()):
            os.chmod(path, 0o644)
        for name in ("skydisc-scan", "skydisc-launch", "skydisc-builder", "xorriso"):
            path = target / "bin" / name
            if path.is_file():
                os.chmod(path, 0o755)
        service_dst = system_dir / "services" / SKYDISC_SERVICE
        if service_dst.is_dir():
            shutil.rmtree(service_dst)
        shutil.copyfile(overlay / "system/services" / SKYDISC_SERVICE, service_dst)
        os.chmod(service_dst, 0o755)
        cfg_dst = system_dir / "configs/emulationstation/es_systems_skydisc.cfg"
        if cfg_dst.is_dir():
            shutil.rmtree(cfg_dst)
        shutil.copyfile(
            overlay / "system/configs/emulationstation/es_systems_skydisc.cfg", cfg_dst
        )
        os.chmod(cfg_dst, 0o644)
        keep = overlay / "roms/skydisc/.keep"
        if keep.is_file():
            keep_dst = userdata / "roms/skydisc/.keep"
            shutil.copyfile(keep, keep_dst)
            os.chmod(keep_dst, 0o644)
    except OSError as exc:
        raise InstallError(f"Cannot copy the SkyDisc files into {userdata}: {exc}") from exc


def install_skydisc(
    userdata: str | Path, progress: Progress | None = None
) -> None:
    """Install SkyDisc straight from its GitHub archive (no installer script)."""
    userdata = Path(userdata)
    url = _skydisc_archive_url()
    work = Path(tempfile.mkdtemp(prefix="sunset-"))
    try:
        archive = work / "skydisc.tar.gz"
        try:
            download_file(url, archive, progress, "Downloading SkyDisc...")
        except InstallError as exc:
            raise InstallError(
                "Cannot download SkyDisc from GitHub. Check the internet connection. "
                f"({exc})"
            ) from exc
        if progress:
            progress("Unpacking SkyDisc...", 0, None)
        extract_dir = work / "src"
        extract_dir.mkdir()
        root = _extract_tar(archive, extract_dir)
        overlay = root / "overlay"
        if not overlay.is_dir():
            raise InstallError("The SkyDisc archive has no overlay folder.")
        for rel in SKYDISC_REQUIRED_FILES:
            if not (overlay / rel).is_file():
                raise InstallError(f"The SkyDisc archive is missing overlay/{rel}.")
        if progress:
            progress("Installing SkyDisc files...", 0, None)
        log_message(userdata, "SkyDisc: installing overlay into " + str(userdata))
        services = _services_cmd(userdata)
        if services:
            _call_services(services, "stop", False, userdata)
        _cleanup_bios_leftovers(userdata)
        _copy_skydisc_overlay(overlay, userdata)
        _install_theme_logos(userdata)
        if not is_installed("skydisc", userdata):
            raise InstallError("The SkyDisc files were not found after the install.")
        if services:
            _call_services(services, "enable", True, userdata)
            _call_services(services, "start", True, userdata)
            _es_reload()
            log_message(userdata, "SkyDisc: service skydisc_loader is enabled and started.")
        else:
            log_message(
                userdata,
                "SkyDisc: service registration skipped (not a running Batocera /userdata target).",
            )
        if progress:
            progress("Finishing SkyDisc setup...", 0, None)
        _install_extract_xiso(userdata, progress)
        _check_chdman(userdata)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _remove_file(path: Path) -> None:
    """Remove one file or link. Missing files are fine, folders are left."""
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
    except OSError as exc:
        raise InstallError(f"Cannot remove {path}: {exc}") from exc


def _remove_tree(path: Path) -> None:
    """Remove a file, link or folder tree. Missing paths are fine."""
    try:
        if path.is_symlink() or path.is_file():
            path.unlink()
        elif path.is_dir():
            shutil.rmtree(path)
    except OSError as exc:
        raise InstallError(f"Cannot remove {path}: {exc}") from exc


def _remove_theme_logo(userdata: Path) -> None:
    """Remove the old theme override, wrapper and unchanged SkyDisc logo copies."""
    if _remove_theme_override(userdata):
        log_message(userdata, "SkyDisc: system theme removed.")
    if _remove_old_theme_wrapper(userdata):
        log_message(userdata, "SkyDisc: old theme wrapper removed.")
    copies = _load_theme_copies(userdata)
    removed = 0
    system_changed = False
    for target, record in sorted(copies.items()):
        dest = Path(target)
        try:
            if (
                dest.is_file()
                and not dest.is_symlink()
                and hashlib.sha256(dest.read_bytes()).hexdigest() == record["sha256"]
            ):
                dest.unlink()
                removed += 1
                if record["system"]:
                    system_changed = True
        except OSError:
            continue
    manifest = userdata / SKYDISC_THEME_COPIES
    try:
        if manifest.exists() or manifest.is_symlink():
            manifest.unlink()
    except OSError as exc:
        log_message(userdata, f"SkyDisc: warning: cannot remove {manifest}: {exc}")
    if removed:
        log_message(
            userdata, f"SkyDisc: removed {removed} unchanged theme logo copies."
        )
    if system_changed:
        _save_overlay(userdata)


def _release_optical_mounts(userdata: Path) -> None:
    """Unmount and remove optical mount points left by the SkyDisc scanner."""
    media = Path(os.environ.get("SUNSET_MEDIA_DIR") or SKYDISC_MEDIA_DIR)
    try:
        mounts = sorted(media.glob("skydisc-sr*")) if media.is_dir() else []
    except OSError:
        mounts = []
    for mount_point in mounts:
        if mount_point.is_symlink() or not mount_point.is_dir():
            continue
        umount = shutil.which("umount")
        if umount:
            for args in (
                [umount, str(mount_point)],
                [umount, "-l", str(mount_point)],
            ):
                try:
                    result = subprocess.run(
                        args,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=30.0,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    continue
                if result.returncode == 0:
                    break
        try:
            os.rmdir(mount_point)
        except OSError:
            continue
        log_message(userdata, f"SkyDisc: released optical mount {mount_point}.")


def remove_skydisc(userdata: str | Path) -> None:
    """Remove SkyDisc, its service setup and the system theme it installed."""
    userdata = Path(userdata)
    services = _services_cmd(userdata)
    log_message(userdata, "SkyDisc: removing from " + str(userdata))
    stopped = disabled = False
    if services:
        stopped = _call_services(services, "stop", False, userdata)
        disabled = _call_services(services, "disable", False, userdata)
    else:
        log_message(
            userdata,
            "SkyDisc: service removal skipped (not a running Batocera /userdata target).",
        )
    _release_optical_mounts(userdata)
    _cleanup_bios_leftovers(userdata)
    _remove_theme_logo(userdata)
    _remove_file(userdata / "system/services" / SKYDISC_SERVICE)
    _remove_file(
        userdata / "system/configs/emulationstation/es_systems_skydisc.cfg"
    )
    _remove_tree(userdata / "system/skydisc")
    roms = userdata / "roms/skydisc"
    if roms.is_dir() and not roms.is_symlink():
        for name in (".keep", ".theme.xml.skydisc-tmp"):
            _remove_file(roms / name)
        try:
            entries = sorted(roms.glob("*.skydisc"))
        except OSError:
            entries = []
        for entry in entries:
            _remove_file(entry)
        try:
            os.rmdir(roms)
        except OSError:
            pass
    log_message(userdata, f"SkyDisc: files removed from {userdata}.")
    if services:
        if stopped and disabled:
            log_message(
                userdata, "SkyDisc: service skydisc_loader stopped and disabled."
            )
        _es_reload()


def _theme_files(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Check the theme ZIP layout and return the files to unpack."""
    members = zf.infolist()
    names = {info.filename for info in members}
    if "README.txt" not in names:
        raise InstallError("The ZIP file has no README.txt.")
    if f"{THEME_FOLDER}/theme.xml" not in names:
        raise InstallError(f"The ZIP file has no {THEME_FOLDER}/theme.xml.")
    files = []
    for info in members:
        name = info.filename
        if name.startswith("/") or "\\" in name or ".." in Path(name).parts:
            raise InstallError(f"The ZIP file has an unsafe path: {name}")
        if name == "README.txt" or name.startswith(f"{THEME_FOLDER}/"):
            if name != "README.txt" and not info.is_dir():
                files.append(info)
        else:
            raise InstallError(f"The ZIP file has an unexpected file: {name}")
    return files


def _unpack_theme(
    zf: zipfile.ZipFile, files: list[zipfile.ZipInfo], staging: Path,
    progress: Progress | None,
) -> None:
    total = len(files) or None
    if progress:
        progress("Unpacking the Night Sky theme...", 0, total)
    staging_root = staging.resolve()
    for done, info in enumerate(files, 1):
        dest = staging / info.filename
        if staging_root not in dest.resolve().parents:
            raise InstallError(f"The ZIP file has an unsafe path: {info.filename}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, dest.open("wb") as out:
            shutil.copyfileobj(src, out)
        os.chmod(dest, 0o644)
        if progress:
            progress("Unpacking the Night Sky theme...", done, total)
    for folder in [staging, *(p for p in staging.rglob("*") if p.is_dir())]:
        os.chmod(folder, 0o755)


def install_nightsky(
    userdata: str | Path, base_url: str, progress: Progress | None = None
) -> None:
    userdata = Path(userdata)
    addon = BUILTIN_BY_KEY["nightsky"]
    themes_dir = userdata / "themes"
    target = themes_dir / THEME_FOLDER
    staging = themes_dir / ".night-sky-staging"
    backup = themes_dir / ".night-sky-old"
    work = Path(tempfile.mkdtemp(prefix="sunset-"))
    zip_path = work / "night-sky.zip"
    try:
        download_file(
            addon_url(base_url, addon), zip_path, progress,
            "Downloading the Night Sky theme...",
        )
        try:
            zf = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile as exc:
            raise InstallError("The Night Sky download is not a valid ZIP file.") from exc
        with zf:
            files = _theme_files(zf)
            try:
                themes_dir.mkdir(parents=True, exist_ok=True)
                shutil.rmtree(staging, ignore_errors=True)
                staging.mkdir(parents=True)
                _unpack_theme(zf, files, staging, progress)
                new_theme = staging / THEME_FOLDER
                if not (new_theme / "theme.xml").is_file():
                    raise InstallError("The theme ZIP file did not unpack correctly.")
                shutil.rmtree(backup, ignore_errors=True)
                had_old = target.exists()
                if had_old:
                    target.rename(backup)
                try:
                    new_theme.rename(target)
                except OSError:
                    if had_old and not target.exists():
                        backup.rename(target)
                    raise
                shutil.rmtree(backup, ignore_errors=True)
            except zipfile.BadZipFile as exc:
                raise InstallError("The theme ZIP file is damaged.") from exc
            except OSError as exc:
                raise InstallError(f"Cannot write the theme into {themes_dir}: {exc}") from exc
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        if not (target / "theme.xml").is_file():
            raise InstallError("The theme files were not found after the install.")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _rgsx_url() -> str:
    override = os.environ.get("SUNSET_RGSX_URL", "").strip()
    return override or RGSX_URL


def _drop_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path, ignore_errors=True)


def _rgsx_port_files(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Check the RGSX release ZIP and return the ports/ files to unpack."""
    files: list[zipfile.ZipInfo] = []
    names = set()
    for info in zf.infolist():
        name = info.filename
        if not name:
            continue
        if name.startswith("/") or "\\" in name or ".." in Path(name).parts:
            raise InstallError(f"The RGSX ZIP file has an unsafe path: {name}")
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)
        if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise InstallError(
                f"The RGSX ZIP file has an unsupported entry: {name}"
            )
        if not name.startswith("ports/") or info.is_dir():
            continue
        if name == "ports/gamelist.xml":
            continue
        files.append(info)
        names.add(name)
    if "ports/RGSX/RGSX.sh" not in names:
        raise InstallError("The RGSX ZIP file has no ports/RGSX/RGSX.sh.")
    return files


def _unpack_rgsx(
    zf: zipfile.ZipFile, files: list[zipfile.ZipInfo], staging: Path,
    progress: Progress | None,
) -> None:
    total = len(files) or None
    if progress:
        progress("Unpacking RGSX...", 0, total)
    staging_root = staging.resolve()
    for done, info in enumerate(files, 1):
        dest = staging / info.filename
        if staging_root not in dest.resolve().parents:
            raise InstallError(f"The RGSX ZIP file has an unsafe path: {info.filename}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, dest.open("wb") as out:
            shutil.copyfileobj(src, out)
        os.chmod(dest, 0o755 if info.filename.endswith(".sh") else 0o644)
        if progress:
            progress("Unpacking RGSX...", done, total)
    for folder in [staging, *(p for p in staging.rglob("*") if p.is_dir())]:
        os.chmod(folder, 0o755)


def _merge_rgsx_ports(staging_ports: Path, ports: Path) -> None:
    """Merge the unpacked ports/ tree into ports; the RGSX folder is separate."""
    for child in sorted(staging_ports.iterdir()):
        if child.name == "RGSX":
            continue
        if child.is_dir():
            for src in sorted(child.rglob("*")):
                dest = ports / src.relative_to(staging_ports)
                if src.is_dir():
                    if dest.exists() and (dest.is_symlink() or not dest.is_dir()):
                        raise InstallError(
                            f"Cannot replace {dest} with a folder."
                        )
                    dest.mkdir(parents=True, exist_ok=True)
                    continue
                if dest.is_dir() and not dest.is_symlink():
                    raise InstallError(f"Cannot replace folder {dest} with a file.")
                dest.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dest)
        else:
            dest = ports / child.name
            if dest.is_dir() and not dest.is_symlink():
                raise InstallError(f"Cannot replace folder {dest} with a file.")
            os.replace(child, dest)


def _update_rgsx_gamelist(userdata: Path) -> None:
    """Add or update the RGSX entry in the Ports gamelist, keeping other entries."""
    path = userdata / "roms/ports/gamelist.xml"
    if path.exists() and not path.is_file():
        log_message(userdata, f"RGSX: warning: {path} is not a file; it was left unchanged.")
        return
    try:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        if path.is_file() and path.stat().st_size > 0:
            tree = ET.parse(path, parser=parser)
            root = tree.getroot()
            if root.tag != "gameList":
                raise ValueError("root tag is not gameList")
        else:
            root = ET.Element("gameList")
            tree = ET.ElementTree(root)
    except (OSError, ET.ParseError, ValueError) as exc:
        log_message(
            userdata,
            f"RGSX: warning: {path} is not valid XML ({exc}); it was left unchanged.",
        )
        return
    games = root.findall("game")
    mine = [
        game for game in games
        if (game.findtext("path") or "").strip() in RGSX_GAMELIST_PATHS
    ]
    if mine:
        game = mine[0]
        for other in mine[1:]:
            root.remove(other)
    else:
        game = ET.SubElement(root, "game")
    for tag, value in RGSX_GAMELIST_FIELDS.items():
        find = game.find(tag)
        if find is None:
            find = ET.SubElement(game, tag)
        find.text = value
    try:
        ET.indent(tree, space="  ")
    except AttributeError:
        pass
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tree.write(tmp, encoding="UTF-8", xml_declaration=True)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        log_message(userdata, f"RGSX: gamelist entry updated ({path}).")
    except OSError as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        log_message(userdata, f"RGSX: warning: cannot write {path}: {exc}")


def install_rgsx(userdata: str | Path, progress: Progress | None = None) -> None:
    """Download the RGSX release ZIP and merge its ports/ folder into userdata."""
    userdata = Path(userdata)
    ports = userdata / "roms" / "ports"
    target = ports / "RGSX"
    staging = ports / ".rgsx-staging"
    backup = ports / ".rgsx-old"
    work = Path(tempfile.mkdtemp(prefix="sunset-rgsx-"))
    zip_path = work / "RGSX_full_latest.zip"
    url = _rgsx_url()
    try:
        try:
            download_file(url, zip_path, progress, "Downloading RGSX...")
        except InstallError as exc:
            raise InstallError(f"Cannot download RGSX: {exc}") from exc
        try:
            zf = zipfile.ZipFile(zip_path)
        except zipfile.BadZipFile as exc:
            raise InstallError("The RGSX download is not a valid ZIP file.") from exc
        with zf:
            files = _rgsx_port_files(zf)
            try:
                ports.mkdir(parents=True, exist_ok=True)
                _drop_path(staging)
                _drop_path(backup)
                staging.mkdir(parents=True)
                try:
                    _unpack_rgsx(zf, files, staging, progress)
                    staging_ports = staging / "ports"
                    new_rgsx = staging_ports / "RGSX"
                    if not (new_rgsx / "RGSX.sh").is_file():
                        raise InstallError("The RGSX ZIP file did not unpack correctly.")
                    if progress:
                        progress("Installing RGSX files...", 0, None)
                    had_old = target.exists() or target.is_symlink()
                    if had_old:
                        target.rename(backup)
                    try:
                        _merge_rgsx_ports(staging_ports, ports)
                        new_rgsx.rename(target)
                        if not (target / "RGSX.sh").is_file():
                            raise InstallError(
                                "The RGSX files were not found after the install."
                            )
                    except (OSError, InstallError) as exc:
                        if had_old and (backup.exists() or backup.is_symlink()):
                            if target.exists() or target.is_symlink():
                                _drop_path(target)
                            try:
                                backup.rename(target)
                            except OSError:
                                pass
                        if isinstance(exc, InstallError):
                            raise
                        raise InstallError(
                            f"Cannot write the RGSX files into {ports}: {exc}"
                        ) from exc
                    _drop_path(backup)
                except zipfile.BadZipFile as exc:
                    raise InstallError("The RGSX ZIP file is damaged.") from exc
                except InstallError:
                    raise
                except OSError as exc:
                    raise InstallError(
                        f"Cannot write the RGSX files into {ports}: {exc}"
                    ) from exc
            finally:
                _drop_path(staging)
        _update_rgsx_gamelist(userdata)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _repo_archive_url(repo: str, branch: str) -> str:
    encoded = urllib.parse.quote(branch, safe="/")
    return f"{_codeload_base()}/{repo}/tar.gz/refs/heads/{encoded}"


def _tar_members(tf: tarfile.TarFile) -> list[tarfile.TarInfo]:
    members = tf.getmembers()
    if not members:
        raise InstallError("The repository archive is empty.")
    for member in members:
        name = member.name
        if (
            not name
            or name.startswith("/")
            or "\\" in name
            or ".." in Path(name).parts
        ):
            raise InstallError(f"The repository archive has an unsafe path: {name}")
        if not (member.isfile() or member.isdir()):
            raise InstallError(f"The repository archive has an unsupported entry: {name}")
    return members


def _extract_tar(archive: Path, dest: Path) -> Path:
    try:
        with tarfile.open(archive, "r:gz") as tf:
            members = _tar_members(tf)
            if hasattr(tarfile, "data_filter"):
                tf.extractall(dest, members=members, filter="data")
            else:
                tf.extractall(dest, members=members)
    except InstallError:
        raise
    except (tarfile.TarError, OSError) as exc:
        raise InstallError(f"The GitHub archive is not valid: {exc}") from exc
    entries = list(dest.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest


def install_github(addon: Addon, userdata: str | Path, progress: Progress | None = None) -> None:
    """Download a GitHub repo archive and run its root install.sh."""
    userdata = Path(userdata)
    repo = addon.target
    work = Path(tempfile.mkdtemp(prefix="sunset-"))
    try:
        archive = work / "repo.tar.gz"
        branches = [addon.branch] if addon.branch else ["main", "master"]
        chosen = None
        last_error: InstallError | None = None
        for branch in branches:
            try:
                download_file(
                    _repo_archive_url(repo, branch), archive, progress,
                    f"Downloading {addon.name} from GitHub...",
                )
                chosen = branch
                break
            except InstallError as exc:
                last_error = exc
                if "HTTP 404" not in str(exc):
                    raise
        if chosen is None:
            raise InstallError(
                f"Cannot download {repo} from GitHub. "
                f"Check the repo name, the internet connection and that the repo has a main or master branch. ({last_error})"
            )
        if progress:
            progress(f"Unpacking {addon.name}...", 0, None)
        extract_dir = work / "src"
        extract_dir.mkdir()
        root = _extract_tar(archive, extract_dir)
        installer = root / "install.sh"
        if not installer.is_file():
            raise InstallError(f"{repo} has no install.sh at its root.")
        args = ["sh", str(installer)]
        if os.path.abspath(str(userdata)) != DEFAULT_USERDATA:
            args += ["--userdata", str(userdata)]
        if progress:
            progress(f"Running the install script of {addon.name}...", 0, None)
        log_message(userdata, f"{repo}: running installer: " + " ".join(args))
        result = _run_command(args, root)
        if result.stdout:
            log_message(userdata, f"{repo} installer output:\n" + result.stdout.rstrip())
        if result.returncode != 0:
            raise InstallError(
                f"The install script of {repo} failed "
                f"(exit code {result.returncode}): {_last_error_line(result.stdout or '')}"
            )
        marker = repo_marker_path(userdata, repo)
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(
                f"{repo}\n{chosen}\n{time.strftime('%Y-%m-%d %H:%M:%S')}\n",
                encoding="utf-8",
            )
        except OSError as exc:
            raise InstallError(f"Cannot save the install marker for {repo}: {exc}") from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_install(
    addon: Addon | str,
    userdata: str | Path,
    base_url: str = SITE_URL,
    progress: Progress | None = None,
) -> Addon:
    """Install one add-on (Addon or key). Raise InstallError on a user-visible problem."""
    if isinstance(addon, str):
        found = find_addon(addon, userdata)
        if found is None:
            raise InstallError(f"Unknown add-on: {addon}")
        addon = found
    if not isinstance(addon, Addon):
        raise InstallError("Unknown add-on.")
    log_message(userdata, f"Starting install: {addon.name}")
    if addon.kind == "skydisc":
        install_skydisc(userdata, progress)
    elif addon.kind == "nightsky":
        install_nightsky(userdata, base_url, progress)
    elif addon.kind == "rgsx":
        install_rgsx(userdata, progress)
    elif addon.kind == "github":
        install_github(addon, userdata, progress)
    else:
        raise InstallError(f"Unknown add-on: {addon.key}")
    log_message(userdata, f"Finished install: {addon.name}")
    return addon


def can_remove(addon: Addon | None) -> bool:
    """Return True if Sunset can remove this add-on."""
    return isinstance(addon, Addon) and addon.kind == "skydisc"


def remove_addon(addon: Addon | str, userdata: str | Path) -> Addon:
    """Remove one add-on (Addon or key). Raise InstallError on a problem."""
    if isinstance(addon, str):
        wanted = addon.strip().casefold()
        found = None
        for candidate in load_catalog(userdata):
            if (
                candidate.key.casefold() == wanted
                or candidate.name.casefold() == wanted
            ):
                found = candidate
                break
        if found is None:
            raise InstallError(f"Unknown add-on: {addon}")
        addon = found
    if not isinstance(addon, Addon):
        raise InstallError("Unknown add-on.")
    if not can_remove(addon):
        raise InstallError(f"{addon.name} cannot be removed from Sunset.")
    log_message(userdata, f"Starting removal: {addon.name}")
    if addon.kind == "skydisc":
        remove_skydisc(userdata)
    log_message(userdata, f"Finished removal: {addon.name}")
    return addon
