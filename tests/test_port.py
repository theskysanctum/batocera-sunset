#!/usr/bin/env python3
"""Tests for Sunset, the Batocera add-ons port.

Run from the project folder:
    python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import hashlib
import http.server
import io
import json
import os
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

PROJECT = Path(__file__).resolve().parent.parent
APP_DIR = PROJECT / "overlay" / "roms" / "ports" / ".data" / "sunset"
sys.path.insert(0, str(APP_DIR))

import sunset_core as core  # noqa: E402
import sunset_ui as ui  # noqa: E402

SKYDISC_TOP = "batocera-skydisc-main"
XISO_BINARY = b"#!/bin/sh\necho extract-xiso test build\n"
XISO_LICENSE = b"extract-xiso test license\n"
SKYDISC_FILES = {
    "overlay/system/skydisc/bin/skydisc-scan": "#!/bin/sh\necho scan\n",
    "overlay/system/skydisc/bin/skydisc-launch": "#!/bin/sh\necho launch\n",
    "overlay/system/skydisc/bin/skydisc-builder": "#!/bin/sh\necho builder\n",
    "overlay/system/skydisc/bin/xorriso": "#!/bin/sh\necho xorriso\n",
    "overlay/system/skydisc/lib/skydisc_common.py": "# common\n",
    "overlay/system/skydisc/platforms.json": '{"psx": "psx"}\n',
    "overlay/system/skydisc/licenses/xorriso-NOTICE.txt": "xorriso notice\n",
    "overlay/system/skydisc/theme/skydisc.svg": "<svg>skydisc</svg>\n",
    "overlay/system/skydisc/theme/skydisc-w.svg": "<svg>skydisc-w</svg>\n",
    "overlay/system/skydisc/theme/skydisc.png": "PNG skydisc\n",
    "overlay/system/skydisc/theme/skydisc-w.png": "PNG skydisc-w\n",
    "overlay/system/services/skydisc_loader": "#!/bin/bash\n# fake service\n",
    "overlay/system/configs/emulationstation/es_systems_skydisc.cfg": "<systemList/>\n",
    "overlay/roms/skydisc/.keep": "",
    # This trap must never run: Sunset installs the overlay itself.
    "install.sh": "#!/bin/sh\necho trap\nexit 99\n",
    "README.md": "# skydisc\n",
}


def make_skydisc_tar(files=None, drop=(), links=None, folder=SKYDISC_TOP):
    content = dict(SKYDISC_FILES)
    if files:
        content.update(files)
    for name in drop:
        content.pop(name, None)
    return make_tar_gz(folder, content, links)


def make_xiso_zip(binary=XISO_BINARY, license_text=XISO_LICENSE):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("extract-xiso", binary)
        if license_text is not None:
            zf.writestr("LICENSE.TXT", license_text)
    return buffer.getvalue()


XISO_ZIP = make_xiso_zip()

RGSX_FILES = {
    "ports/RGSX/RGSX.sh": b"#!/bin/bash\necho rgsx\n",
    "ports/RGSX/__main__.py": b"print('rgsx')\n",
    "ports/RGSX/assets/logo.txt": b"logo\n",
    "ports/images/RGSX.png": b"PNG image data\n",
    "ports/videos/RGSX.mp4": b"MP4 video data\n",
    "windows/RGSX Retrobat.bat": b"@echo off\n",
    "windows/python.zip": b"zip\n",
}


def make_rgsx_zip(extra=None, drop=(), links=None):
    content = dict(RGSX_FILES)
    if extra:
        content.update(extra)
    for name in drop:
        content.pop(name, None)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in content.items():
            zf.writestr(name, data)
        for name, target in (links or {}).items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, target)
    return buffer.getvalue()


def make_sunset_archive():
    buffer = io.BytesIO()
    root = PROJECT / "overlay"
    with tarfile.open(fileobj=buffer, mode="w:gz") as tf:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            name = "batocera-sunset-main/overlay/" + path.relative_to(root).as_posix()
            tf.add(path, arcname=name)
    return buffer.getvalue()


COOL_INSTALLER = """#!/bin/sh
userdata="/userdata"
while [ $# -gt 0 ]; do
    case "$1" in
        --userdata) shift; userdata="$1" ;;
    esac
    shift
done
mkdir -p "$userdata/system/cool-theme"
printf 'cool theme files\\n' > "$userdata/system/cool-theme/installed.txt"
echo "Cool Theme installed."
"""

FALLBACK_INSTALLER = """#!/bin/sh
userdata="/userdata"
while [ $# -gt 0 ]; do
    case "$1" in
        --userdata) shift; userdata="$1" ;;
    esac
    shift
done
mkdir -p "$userdata/system/fallback-repo"
printf 'fallback repo files\\n' > "$userdata/system/fallback-repo/installed.txt"
echo "Fallback repo installed."
"""

REMOVABLE_INSTALLER = """#!/bin/sh
userdata="/userdata"
while [ $# -gt 0 ]; do
    case "$1" in
        --userdata) shift; userdata="$1" ;;
    esac
    shift
done
mkdir -p "$userdata/system/removable-tool"
printf 'removable tool files\\n' > "$userdata/system/removable-tool/installed.txt"
echo "Removable Tool installed."
"""

REMOVABLE_UNINSTALLER = """#!/bin/sh
userdata="/userdata"
while [ $# -gt 0 ]; do
    case "$1" in
        --userdata) shift; userdata="$1" ;;
    esac
    shift
done
rm -rf "$userdata/system/removable-tool"
echo "Removable Tool removed."
"""

BROKEN_UNINSTALLER = """#!/bin/sh
echo "ERROR: simulated uninstall failure"
exit 4
"""

BROKEN_UNINSTALL_INSTALLER = """#!/bin/sh
userdata="/userdata"
while [ $# -gt 0 ]; do
    case "$1" in
        --userdata) shift; userdata="$1" ;;
    esac
    shift
done
mkdir -p "$userdata/system/broken-uninstall"
printf 'broken uninstall files\\n' > "$userdata/system/broken-uninstall/installed.txt"
echo "Broken Uninstall installed."
"""

REPO_META = {
    "acme/cool-theme": {
        "name": "Cool Theme",
        "description": "A cool theme for tests.",
        "default_branch": "main",
    },
    "acme/removable-tool": {
        "name": "Removable Tool",
        "description": "A tool with an uninstall script.",
        "default_branch": "main",
    },
    "acme/broken-uninstall": {
        "name": "Broken Uninstall",
        "description": "A tool whose uninstall script fails.",
        "default_branch": "main",
    },
    "acme/broken-tool": {
        "name": "Broken Tool",
        "description": "A tool that fails on install.",
        "default_branch": "main",
    },
    "acme/no-installer": {
        "name": "No Installer",
        "description": "A repo with no install script.",
        "default_branch": "main",
    },
    "acme/unsafe": {
        "name": "Unsafe",
        "description": "A repo with a bad archive.",
        "default_branch": "main",
    },
}


def make_theme_zip(extra=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        entries = {
            "README.txt": b"Night Sky readme\n",
            "Night Sky/theme.xml": b"<theme><name>Night Sky</name></theme>\n",
            "Night Sky/art/logo.txt": b"logo\n",
            "Night Sky/art/fonts/font.txt": b"font\n",
            "Night Sky/shots/shot.bin": bytes(range(64)) * 40,
        }
        for name, data in entries.items():
            zf.writestr(name, data)
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return buffer.getvalue()


def make_tar_gz(folder, files, links=None):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tf:
        for name, data in files.items():
            payload = data.encode("utf-8") if isinstance(data, str) else data
            info = tarfile.TarInfo(f"{folder}/{name}" if folder else name)
            info.size = len(payload)
            info.mode = 0o755 if name in ("install.sh", "uninstall.sh") else 0o644
            tf.addfile(info, io.BytesIO(payload))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(f"{folder}/{name}" if folder else name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tf.addfile(info)
    return buffer.getvalue()


REPO_ARCHIVES = {
    (core.SKYDISC_REPO, "main"): make_skydisc_tar,
    ("acme/cool-theme", "main"): lambda: make_tar_gz(
        "cool-theme-main", {"install.sh": COOL_INSTALLER, "README.md": "# cool\n"}
    ),
    ("acme/removable-tool", "main"): lambda: make_tar_gz(
        "removable-tool-main",
        {
            "install.sh": REMOVABLE_INSTALLER,
            "uninstall.sh": REMOVABLE_UNINSTALLER,
            "data.txt": "removable tool\n",
        },
    ),
    ("acme/broken-uninstall", "main"): lambda: make_tar_gz(
        "broken-uninstall-main",
        {
            "install.sh": BROKEN_UNINSTALL_INSTALLER,
            "uninstall.sh": BROKEN_UNINSTALLER,
        },
    ),
    ("acme/fallback-repo", "master"): lambda: make_tar_gz(
        "fallback-repo-master",
        {"install.sh": FALLBACK_INSTALLER, "data.txt": "fallback\n"},
    ),
    ("acme/broken-tool", "main"): lambda: make_tar_gz(
        "broken-tool-main",
        {"install.sh": "#!/bin/sh\necho 'ERROR: simulated failure'\nexit 3\n"},
    ),
    ("acme/no-installer", "main"): lambda: make_tar_gz(
        "no-installer-main", {"README.md": "# no installer\n"}
    ),
    ("acme/unsafe", "main"): lambda: make_tar_gz(
        "",
        {"install.sh": "#!/bin/sh\necho bad\n", "../escape.txt": "bad\n"},
    ),
    ("acme/symlink", "main"): lambda: make_tar_gz(
        "symlink-main",
        {"install.sh": "#!/bin/sh\necho bad\n"},
        links={"link": "/etc/passwd"},
    ),
}


class Handler(http.server.BaseHTTPRequestHandler):
    HITS = []

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body=b"", content_type="text/plain"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        Handler.HITS.append(path)
        if path == "/batocera/night-sky/night-sky.zip":
            self._send(200, make_theme_zip(), "application/zip")
        elif path == "/bad/batocera/night-sky/night-sky.zip":
            self._send(
                200,
                make_theme_zip({"Night Sky/theme.xml": b"x", "Other/evil.txt": b"bad"}),
                "application/zip",
            )
        elif path == "/slip/batocera/night-sky/night-sky.zip":
            body = make_theme_zip({"Night Sky/../../evil.txt": b"bad"})
            self._send(200, body, "application/zip")
        elif path == "/rgsx/RGSX_full_latest.zip":
            self._send(200, make_rgsx_zip(), "application/zip")
        elif path == "/rgsx/extra.zip":
            self._send(200, make_rgsx_zip(extra={
                "ports/gamelist.xml": b"<gameList><game><path>./mine.sh</path></game></gameList>",
                "README.md": b"readme\n",
            }), "application/zip")
        elif path == "/rgsx/bad.zip":
            self._send(200, b"not a zip at all", "application/zip")
        elif path == "/rgsx/slip.zip":
            self._send(200, make_rgsx_zip(extra={"ports/../../evil.txt": b"bad"}), "application/zip")
        elif path == "/rgsx/link.zip":
            self._send(200, make_rgsx_zip(links={"ports/RGSX/evil": "/etc/passwd"}), "application/zip")
        elif path == "/rgsx/missing-port.zip":
            self._send(200, make_rgsx_zip(drop=("ports/RGSX/RGSX.sh",)), "application/zip")
        elif path == "/skydisc/no-overlay.tar.gz":
            self._send(200, make_tar_gz(SKYDISC_TOP, {"README.md": "# no overlay\n"}), "application/gzip")
        elif path == "/skydisc/missing-file.tar.gz":
            body = make_skydisc_tar(drop=("overlay/system/skydisc/platforms.json",))
            self._send(200, body, "application/gzip")
        elif path == "/skydisc/unsafe.tar.gz":
            body = make_skydisc_tar(files={"../escape.txt": "bad\n"})
            self._send(200, body, "application/gzip")
        elif path == "/xiso/extract-xiso_Linux.zip":
            self._send(200, XISO_ZIP, "application/zip")
        elif path == "/xiso/bad.zip":
            self._send(200, b"not a zip at all")
        elif path == "/sunset-repo.tar.gz":
            self._send(200, make_sunset_archive(), "application/gzip")
        elif path == "/sunset-bad.tar.gz":
            self._send(200, make_tar_gz("batocera-sunset-main", {"README.md": "x"}), "application/gzip")
        elif path == "/isIdle":
            self._send(200, b"true")
        elif path == "/reloadgames":
            self._send(200, b"ok")
        elif path.startswith("/api/repos/"):
            repo = path[len("/api/repos/"):]
            meta = REPO_META.get(repo)
            if meta:
                self._send(200, json.dumps(meta).encode(), "application/json")
            else:
                self._send(404, b'{"message": "Not Found"}', "application/json")
        elif path.startswith("/codeload/"):
            rest = path[len("/codeload/"):]
            parts = rest.split("/tar.gz/refs/heads/", 1)
            if len(parts) != 2:
                self._send(404, b"not found")
                return
            repo, branch = parts
            maker = REPO_ARCHIVES.get((repo, branch))
            if maker is None:
                self._send(404, b"not found")
            else:
                self._send(200, maker(), "application/gzip")
        else:
            self._send(404, b"not found")


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls._old_github_api = core.GITHUB_API
        cls._old_codeload = core.GITHUB_CODELOAD
        cls._old_xiso_url = core.XISO_URL
        cls._old_xiso_sha = core.XISO_SHA256
        core.GITHUB_API = cls.base_url + "/api"
        core.GITHUB_CODELOAD = cls.base_url + "/codeload"
        core.XISO_URL = cls.base_url + "/xiso/extract-xiso_Linux.zip"
        core.XISO_SHA256 = hashlib.sha256(XISO_ZIP).hexdigest()

    @classmethod
    def tearDownClass(cls):
        core.GITHUB_API = cls._old_github_api
        core.GITHUB_CODELOAD = cls._old_codeload
        core.XISO_URL = cls._old_xiso_url
        core.XISO_SHA256 = cls._old_xiso_sha
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.userdata = Path(self.tmp.name) / "userdata"
        self.userdata.mkdir()
        Handler.HITS.clear()
        for name in (
            "SUNSET_SKYDISC_ARCHIVE_URL", "SUNSET_XISO_URL", "SUNSET_XISO_SHA256",
            "SUNSET_SKIP_XISO", "SUNSET_THEMES_DIR", "SUNSET_BATOCERA_SERVICES",
            "SUNSET_ES_URL", "SUNSET_ARCHIVE_URL", "SUNSET_MEDIA_DIR",
            "SUNSET_RGSX_URL", "SUNSET_SAVE_OVERLAY",
        ):
            os.environ.pop(name, None)

    def tearDown(self):
        self.tmp.cleanup()


class CoreTests(ServerCase):
    def test_skydisc_install_uses_repo_archive_without_installer(self):
        events = []
        addon = core.run_install(
            "skydisc", self.userdata, self.base_url,
            lambda stage, done, total: events.append((stage, done, total)),
        )
        self.assertEqual(addon.key, "skydisc")
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        ud = self.userdata
        scan = ud / "system/skydisc/bin/skydisc-scan"
        self.assertIn("echo scan", scan.read_text())
        self.assertEqual(oct(stat.S_IMODE(scan.stat().st_mode)), "0o755")
        for name in ("skydisc-launch", "skydisc-builder", "xorriso", "extract-xiso"):
            path = ud / "system/skydisc/bin" / name
            self.assertTrue(path.is_file(), name)
            self.assertEqual(oct(stat.S_IMODE(path.stat().st_mode)), "0o755", name)
        self.assertEqual(oct(stat.S_IMODE((ud / "system/skydisc/lib/skydisc_common.py").stat().st_mode)), "0o644")
        self.assertEqual(oct(stat.S_IMODE((ud / "system/skydisc/platforms.json").stat().st_mode)), "0o644")
        self.assertEqual(oct(stat.S_IMODE((ud / "system/skydisc/licenses/xorriso-NOTICE.txt").stat().st_mode)), "0o644")
        self.assertEqual(oct(stat.S_IMODE((ud / "system/services/skydisc_loader").stat().st_mode)), "0o755")
        cfg = ud / "system/configs/emulationstation/es_systems_skydisc.cfg"
        self.assertEqual(oct(stat.S_IMODE(cfg.stat().st_mode)), "0o644")
        self.assertTrue((ud / "roms/skydisc/.keep").is_file())
        self.assertIn("skydisc", (ud / "system/skydisc/theme/skydisc.svg").read_text())
        self.assertEqual((ud / "system/skydisc/bin/extract-xiso").read_bytes(), XISO_BINARY)
        license_file = ud / "system/skydisc/licenses/extract-xiso-LICENSE.TXT"
        self.assertEqual(license_file.read_bytes(), XISO_LICENSE)
        self.assertEqual(oct(stat.S_IMODE(license_file.stat().st_mode)), "0o644")
        self.assertFalse((ud / "system/skydisc/.xiso-download").exists())
        self.assertEqual(oct(stat.S_IMODE((ud / "system/skydisc").stat().st_mode)), "0o755")
        stages = [event[0] for event in events]
        for expected in (
            "Downloading SkyDisc...", "Unpacking SkyDisc...",
            "Installing SkyDisc files...", "Finishing SkyDisc setup...",
            "Downloading extract-xiso...",
        ):
            self.assertIn(expected, stages)
        self.assertTrue(any(total is None for _, _, total in events))
        archive_hit = "/codeload/theskysanctum/batocera-skydisc/tar.gz/refs/heads/main"
        self.assertEqual(Handler.HITS.count(archive_hit), 1)
        self.assertEqual(Handler.HITS.count("/xiso/extract-xiso_Linux.zip"), 1)
        self.assertFalse(any("install.sh" in hit for hit in Handler.HITS))
        log = core.log_path(ud).read_text()
        self.assertIn("SkyDisc: installing overlay into", log)
        self.assertIn("SkyDisc: extract-xiso installed.", log)
        self.assertIn("service registration skipped", log)
        self.assertIn("Finished install: SkyDisc", log)
        # No themes on this test machine: the logo step warns.
        self.assertIn("no theme logo folders were found", log)
        self.assertFalse((ud / "roms/skydisc/theme.xml").exists())

    def test_skydisc_replaces_old_files_and_cleans_bios(self):
        old = self.userdata / "system/skydisc"
        (old / "lib").mkdir(parents=True)
        (old / "stale.txt").write_text("old")
        marker = self.userdata / "bios-cleanup.txt"
        helper = old / "lib/skydisc_bios.py"
        helper.write_text(
            "import os, sys\n"
            f"open({str(marker)!r}, 'w').write("
            "os.environ.get('SKYDISC_BIOS_DIR', '') + '|' + "
            "os.environ.get('SKYDISC_BIOS_STATE', '') + '|' + ' '.join(sys.argv[1:]))\n"
        )
        core.run_install("skydisc", self.userdata, self.base_url)
        self.assertFalse((old / "stale.txt").exists())
        self.assertFalse((old / "lib/skydisc_bios.py").exists())
        expected = (
            f"{self.userdata / 'bios'}|{self.userdata / 'system/skydisc/bios-state.json'}|--cleanup"
        )
        self.assertEqual(marker.read_text(), expected)

    def test_skydisc_installs_logos_in_all_themes_without_theme_override(self):
        root = Path(self.tmp.name)
        system_themes = root / "system-themes"
        carbon_logos = system_themes / "es-theme-carbon/art/logos"
        carbon_jp = carbon_logos / "jp"
        night_logos = self.userdata / "themes/Night Sky/art/logos"
        clean_ui = self.userdata / "themes/Clean UI/tema/loghi/cleanui"
        clean_classic = self.userdata / "themes/Clean UI/tema/loghi/classic"
        clean_controllers = self.userdata / "themes/Clean UI/tema/controllers"
        custom_dir = self.userdata / "themes/Mine/art/logos"
        svg_probes = ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg", "psx.svg")
        png_probes = ("ports.png", "snes.png", "nes.png", "megadrive.png", "psx.png")
        for folder, names in (
            (carbon_logos, svg_probes + ("ports.png", "snes.png")),
            (carbon_jp, svg_probes),
            (night_logos, svg_probes),
            (clean_ui, svg_probes),
            (clean_classic, png_probes),
            (clean_controllers, svg_probes),
            (custom_dir, svg_probes),
        ):
            folder.mkdir(parents=True, exist_ok=True)
            for name in names:
                (folder / name).write_text("probe\n")
        svg = SKYDISC_FILES["overlay/system/skydisc/theme/skydisc.svg"].encode()
        svg_w = SKYDISC_FILES["overlay/system/skydisc/theme/skydisc-w.svg"].encode()
        png = SKYDISC_FILES["overlay/system/skydisc/theme/skydisc.png"].encode()
        png_w = SKYDISC_FILES["overlay/system/skydisc/theme/skydisc-w.png"].encode()
        (night_logos / "skydisc.svg").write_bytes(svg)
        (custom_dir / "skydisc.svg").write_text("<svg>my custom logo</svg>\n")
        wrapper = self.userdata / "system/configs/emulationstation/themes" / core.BUILTIN_THEME
        wrapper.mkdir(parents=True)
        (wrapper / ".skydisc-theme").write_text("old")
        roms = self.userdata / "roms/skydisc"
        roms.mkdir(parents=True)
        (roms / "theme.xml").write_text(
            "<!-- skydisc-system-theme: old -->\n"
            "<theme><formatVersion>7</formatVersion></theme>\n"
        )
        overlay_log = root / "overlay.log"
        overlay = root / "batocera-save-overlay"
        overlay.write_text(
            f"#!/bin/sh\necho saved >> '{overlay_log}'\necho 'Success.'\n"
        )
        os.chmod(overlay, 0o755)
        os.environ["SUNSET_THEMES_DIR"] = str(system_themes)
        os.environ["SUNSET_SAVE_OVERLAY"] = str(overlay)
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            os.environ.pop("SUNSET_THEMES_DIR", None)
            os.environ.pop("SUNSET_SAVE_OVERLAY", None)
        self.assertFalse((roms / "theme.xml").exists())
        self.assertFalse(wrapper.exists())
        self.assertEqual((carbon_logos / "skydisc.svg").read_bytes(), svg)
        self.assertEqual((carbon_logos / "skydisc-w.svg").read_bytes(), svg_w)
        self.assertEqual((carbon_logos / "skydisc.png").read_bytes(), png)
        self.assertEqual((carbon_logos / "skydisc-w.png").read_bytes(), png_w)
        self.assertEqual(
            oct(stat.S_IMODE((carbon_logos / "skydisc.svg").stat().st_mode)), "0o644"
        )
        self.assertFalse((carbon_jp / "skydisc.svg").exists())
        self.assertEqual((night_logos / "skydisc.svg").read_bytes(), svg)
        self.assertEqual((night_logos / "skydisc-w.svg").read_bytes(), svg_w)
        self.assertFalse((night_logos / "skydisc.png").exists())
        self.assertEqual((clean_ui / "skydisc.svg").read_bytes(), svg)
        self.assertEqual((clean_ui / "skydisc-w.svg").read_bytes(), svg_w)
        self.assertFalse((clean_ui / "skydisc.png").exists())
        self.assertEqual((clean_classic / "skydisc.png").read_bytes(), png)
        self.assertEqual((clean_classic / "skydisc-w.png").read_bytes(), png_w)
        self.assertFalse((clean_classic / "skydisc.svg").exists())
        self.assertFalse((clean_controllers / "skydisc.svg").exists())
        self.assertEqual((custom_dir / "skydisc.svg").read_text(), "<svg>my custom logo</svg>\n")
        self.assertEqual((custom_dir / "skydisc-w.svg").read_bytes(), svg_w)
        self.assertEqual(overlay_log.read_text().splitlines(), ["saved"])
        manifest = json.loads(
            (self.userdata / "system/skydisc-theme-copies.json").read_text()
        )["copies"]
        self.assertEqual(len(manifest), 10)
        recorded = {Path(item["path"]): item["system"] for item in manifest}
        self.assertTrue(recorded[carbon_logos / "skydisc.svg"])
        self.assertFalse(recorded[night_logos / "skydisc-w.svg"])
        self.assertNotIn(night_logos / "skydisc.svg", recorded)
        self.assertNotIn(custom_dir / "skydisc.svg", recorded)
        log = core.log_path(self.userdata).read_text()
        self.assertIn("old system theme override removed; the selected theme is used", log)
        self.assertIn("old theme wrapper removed", log)
        self.assertIn("installed 10 logo copies", log)
        self.assertIn("saved the Batocera overlay", log)
        self.assertIn("Success.", log)

    def test_skydisc_keeps_theme_view_type_and_layout(self):
        root = Path(self.tmp.name)
        system_themes = root / "system-themes"
        carbon = system_themes / "es-theme-carbon"
        night = self.userdata / "themes/Night Sky"
        clean = self.userdata / "themes/Clean UI"
        for folder, names in (
            (carbon / "art/logos", ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg")),
            (
                night / "art/logos",
                ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg", "auto-allgames.svg"),
            ),
            (clean / "tema/loghi/cleanui", ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg")),
            (clean / "tema/loghi/classic", ("ports.png", "snes.png", "nes.png", "megadrive.png")),
        ):
            folder.mkdir(parents=True, exist_ok=True)
            for name in names:
                (folder / name).write_text("probe\n")
        layout_files = {
            carbon / "theme.xml": b'<theme defaultView="basic"><view name="system">carbon</view></theme>\n',
            carbon / "views/system.xml": b'<theme><view name="system"><text>carbon</text></view></theme>\n',
            carbon / "views/basic.xml": b'<theme><view name="basic"><text>carbon</text></view></theme>\n',
            night / "theme.xml": b'<theme defaultView="basic"><view name="system">night</view></theme>\n',
            night / "views/system.xml": b'<theme><view name="system"><text>night</text></view></theme>\n',
            night / "views/basic.xml": b'<theme><view name="basic"><text>night</text></view></theme>\n',
            clean / "theme.xml": b'<theme defaultView="detailed">clean</theme>\n',
        }
        for path, data in layout_files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        es_config = self.userdata / "system/configs/emulationstation"
        es_config.mkdir(parents=True, exist_ok=True)
        settings = es_config / "es_settings.cfg"
        settings_data = (
            b'<config><string name="ThemeSet" value="Night Sky" />'
            b'<string name="defaultView" value="basic" /></config>\n'
        )
        settings.write_bytes(settings_data)
        es_systems = es_config / "es_systems.cfg"
        es_systems_data = b"<systemList><system><name>skydisc</name></system></systemList>\n"
        es_systems.write_bytes(es_systems_data)
        theme_roots = (carbon, night, clean)

        def theme_files():
            return sorted(
                p.relative_to(root).as_posix()
                for base in theme_roots
                for p in base.rglob("*")
                if p.is_file()
            )

        before = theme_files()
        os.environ["SUNSET_THEMES_DIR"] = str(system_themes)
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
            added = sorted(set(theme_files()) - set(before))
            self.assertEqual(
                added,
                sorted(
                    [
                        "system-themes/es-theme-carbon/art/logos/skydisc-w.svg",
                        "system-themes/es-theme-carbon/art/logos/skydisc.svg",
                        "userdata/themes/Clean UI/tema/loghi/classic/skydisc-w.png",
                        "userdata/themes/Clean UI/tema/loghi/classic/skydisc.png",
                        "userdata/themes/Clean UI/tema/loghi/cleanui/skydisc-w.svg",
                        "userdata/themes/Clean UI/tema/loghi/cleanui/skydisc.svg",
                        "userdata/themes/Night Sky/art/logos/skydisc-w.svg",
                        "userdata/themes/Night Sky/art/logos/skydisc.svg",
                    ]
                ),
            )
            self.assertEqual(set(before) - set(theme_files()), set())
            for path, data in layout_files.items():
                self.assertEqual(path.read_bytes(), data, path)
            self.assertEqual(settings.read_bytes(), settings_data)
            self.assertEqual(es_systems.read_bytes(), es_systems_data)
            self.assertFalse((self.userdata / "roms/skydisc/theme.xml").exists())
            core.remove_addon("SkyDisc", self.userdata)
            self.assertEqual(theme_files(), before)
            for path, data in layout_files.items():
                self.assertEqual(path.read_bytes(), data, path)
            self.assertEqual(settings.read_bytes(), settings_data)
            self.assertEqual(es_systems.read_bytes(), es_systems_data)
        finally:
            os.environ.pop("SUNSET_THEMES_DIR", None)

    def test_skydisc_overlay_save_failure_is_a_warning(self):
        root = Path(self.tmp.name)
        logos = root / "system-themes/es-theme-carbon/art/logos"
        logos.mkdir(parents=True)
        for name in ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg"):
            (logos / name).write_text("probe\n")
        overlay = root / "batocera-save-overlay"
        overlay.write_text("#!/bin/sh\necho 'ERROR: overlay busy'\nexit 1\n")
        os.chmod(overlay, 0o755)
        os.environ["SUNSET_THEMES_DIR"] = str(root / "system-themes")
        os.environ["SUNSET_SAVE_OVERLAY"] = str(overlay)
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            os.environ.pop("SUNSET_THEMES_DIR", None)
            os.environ.pop("SUNSET_SAVE_OVERLAY", None)
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        self.assertTrue((logos / "skydisc.svg").is_file())
        self.assertFalse((self.userdata / "roms/skydisc/theme.xml").exists())
        log = core.log_path(self.userdata).read_text()
        self.assertIn("batocera-save-overlay failed (exit code 1)", log)
        self.assertIn("ERROR: overlay busy", log)
        self.assertIn("Finished install: SkyDisc", log)

    def test_skydisc_keeps_custom_system_theme(self):
        themes = Path(self.tmp.name) / "themes"
        builtin = themes / core.BUILTIN_THEME
        builtin.mkdir(parents=True)
        (builtin / "theme.xml").write_text("<theme/>")
        roms = self.userdata / "roms/skydisc"
        roms.mkdir(parents=True)
        (roms / "theme.xml").write_text("<custom theme/>")
        os.environ["SUNSET_THEMES_DIR"] = str(themes)
        core.run_install("skydisc", self.userdata, self.base_url)
        self.assertEqual((roms / "theme.xml").read_text(), "<custom theme/>")
        self.assertIn(
            "exists and was not made by SkyDisc; left unchanged",
            core.log_path(self.userdata).read_text(),
        )

    def test_skydisc_service_registration(self):
        calls = Path(self.tmp.name) / "services.log"
        services = Path(self.tmp.name) / "batocera-services"
        services.write_text(f"#!/bin/sh\necho \"$@\" >> '{calls}'\nexit 0\n")
        os.chmod(services, 0o755)
        old_ud, old_svc = core.DEFAULT_USERDATA, core.BATOCERA_SERVICES
        core.DEFAULT_USERDATA = str(self.userdata)
        core.BATOCERA_SERVICES = str(services)
        os.environ["SUNSET_ES_URL"] = self.base_url
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            core.DEFAULT_USERDATA, core.BATOCERA_SERVICES = old_ud, old_svc
        self.assertEqual(calls.read_text().splitlines(), [
            "stop skydisc_loader", "enable skydisc_loader", "start skydisc_loader",
        ])
        self.assertIn("/isIdle", Handler.HITS)
        self.assertIn("/reloadgames", Handler.HITS)
        self.assertIn(
            "service skydisc_loader is enabled and started",
            core.log_path(self.userdata).read_text(),
        )

    def test_skydisc_service_failure_is_reported(self):
        calls = Path(self.tmp.name) / "services.log"
        services = Path(self.tmp.name) / "batocera-services"
        services.write_text(
            "#!/bin/sh\n"
            f"echo \"$@\" >> '{calls}'\n"
            "if [ \"$1\" = stop ]; then exit 1; fi\n"
            "echo 'ERROR: service enable failed'\n"
            "exit 1\n"
        )
        os.chmod(services, 0o755)
        old_ud, old_svc = core.DEFAULT_USERDATA, core.BATOCERA_SERVICES
        core.DEFAULT_USERDATA = str(self.userdata)
        core.BATOCERA_SERVICES = str(services)
        try:
            with self.assertRaises(core.InstallError) as ctx:
                core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            core.DEFAULT_USERDATA, core.BATOCERA_SERVICES = old_ud, old_svc
        self.assertIn("Cannot enable the SkyDisc service", str(ctx.exception))
        self.assertIn("service enable failed", str(ctx.exception))
        log = core.log_path(self.userdata).read_text()
        self.assertIn("warning: Cannot stop the SkyDisc service", log)

    def test_skydisc_bad_xiso_checksum_is_skipped(self):
        old_sha = core.XISO_SHA256
        core.XISO_SHA256 = "0" * 64
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            core.XISO_SHA256 = old_sha
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        self.assertFalse((self.userdata / "system/skydisc/bin/extract-xiso").exists())
        self.assertFalse((self.userdata / "system/skydisc/.xiso-download").exists())
        self.assertIn("wrong checksum", core.log_path(self.userdata).read_text())

    def test_skydisc_missing_xiso_does_not_fail_install(self):
        old_url = core.XISO_URL
        core.XISO_URL = self.base_url + "/missing-xiso.zip"
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            core.XISO_URL = old_url
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        self.assertFalse((self.userdata / "system/skydisc/bin/extract-xiso").exists())
        self.assertFalse((self.userdata / "system/skydisc/.xiso-download").exists())
        log = core.log_path(self.userdata).read_text()
        self.assertIn("cannot download extract-xiso", log)
        self.assertIn("Finished install: SkyDisc", log)

    def test_skydisc_bad_xiso_zip_does_not_fail_install(self):
        old_url, old_sha = core.XISO_URL, core.XISO_SHA256
        core.XISO_URL = self.base_url + "/xiso/bad.zip"
        core.XISO_SHA256 = hashlib.sha256(b"not a zip at all").hexdigest()
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
        finally:
            core.XISO_URL, core.XISO_SHA256 = old_url, old_sha
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        self.assertFalse((self.userdata / "system/skydisc/bin/extract-xiso").exists())
        self.assertIn("cannot unpack extract-xiso", core.log_path(self.userdata).read_text())

    def test_skydisc_skip_xiso(self):
        os.environ["SUNSET_SKIP_XISO"] = "1"
        core.run_install("skydisc", self.userdata, self.base_url)
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        self.assertFalse((self.userdata / "system/skydisc/bin/extract-xiso").exists())
        self.assertNotIn("/xiso/extract-xiso_Linux.zip", Handler.HITS)
        self.assertIn("extract-xiso download skipped", core.log_path(self.userdata).read_text())

    def test_skydisc_download_error(self):
        os.environ["SUNSET_SKYDISC_ARCHIVE_URL"] = self.base_url + "/missing-skydisc.tar.gz"
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install("skydisc", self.userdata, self.base_url)
        message = str(ctx.exception)
        self.assertIn("Cannot download SkyDisc from GitHub", message)
        self.assertIn("HTTP 404", message)
        self.assertFalse(core.is_installed("skydisc", self.userdata))

    def test_skydisc_bad_archives_are_rejected(self):
        cases = (
            ("/skydisc/no-overlay.tar.gz", "has no overlay folder"),
            ("/skydisc/missing-file.tar.gz", "missing overlay/system/skydisc/platforms.json"),
            ("/skydisc/unsafe.tar.gz", "unsafe path"),
        )
        for path, message in cases:
            with self.subTest(path=path):
                os.environ["SUNSET_SKYDISC_ARCHIVE_URL"] = self.base_url + path
                with self.assertRaises(core.InstallError) as ctx:
                    core.run_install("skydisc", self.userdata, self.base_url)
                self.assertIn(message, str(ctx.exception))
                self.assertFalse(core.is_installed("skydisc", self.userdata))
                self.assertFalse((Path(self.tmp.name) / "escape.txt").exists())

    def test_remove_skydisc_files_theme_and_bios(self):
        root = Path(self.tmp.name)
        themes = root / "themes"
        builtin_logos = themes / core.BUILTIN_THEME / "art/logos"
        builtin_logos.mkdir(parents=True)
        for name in ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg"):
            (builtin_logos / name).write_text("probe\n")
        night_logos = self.userdata / "themes/Night Sky/art/logos"
        night_logos.mkdir(parents=True)
        for name in ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg"):
            (night_logos / name).write_text("probe\n")
        svg = SKYDISC_FILES["overlay/system/skydisc/theme/skydisc.svg"]
        (night_logos / "skydisc.svg").write_text(svg)
        mine_logos = self.userdata / "themes/Mine/art/logos"
        mine_logos.mkdir(parents=True)
        for name in ("ports.svg", "snes.svg", "nes.svg", "megadrive.svg"):
            (mine_logos / name).write_text("probe\n")
        (mine_logos / "skydisc.svg").write_text("<svg>my logo</svg>\n")
        overlay_log = root / "overlay.log"
        overlay = root / "batocera-save-overlay"
        overlay.write_text(f"#!/bin/sh\necho saved >> '{overlay_log}'\n")
        os.chmod(overlay, 0o755)
        os.environ["SUNSET_THEMES_DIR"] = str(themes)
        os.environ["SUNSET_SAVE_OVERLAY"] = str(overlay)
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
            ud = self.userdata
            self.assertTrue(core.is_installed("skydisc", ud))
            self.assertFalse((ud / "roms/skydisc/theme.xml").exists())
            self.assertTrue((builtin_logos / "skydisc.svg").is_file())
            self.assertTrue((builtin_logos / "skydisc-w.svg").is_file())
            self.assertTrue((night_logos / "skydisc-w.svg").is_file())
            self.assertTrue((mine_logos / "skydisc-w.svg").is_file())
            self.assertTrue((ud / "system/skydisc-theme-copies.json").is_file())
            self.assertEqual(overlay_log.read_text().splitlines(), ["saved"])
            # A user edit to an installed copy makes it the user's file.
            (night_logos / "skydisc-w.svg").write_text("<svg>edited</svg>\n")
            manual = ud / "themes/MyTheme/art/logos/skydisc.svg"
            manual.parent.mkdir(parents=True)
            manual.write_text(svg)
            old = ud / "system/skydisc"
            marker = ud / "bios-cleanup.txt"
            (old / "lib/skydisc_bios.py").write_text(
                "import os, sys\n"
                f"open({str(marker)!r}, 'w').write("
                "os.environ.get('SKYDISC_BIOS_DIR', '') + '|' + "
                "os.environ.get('SKYDISC_BIOS_STATE', '') + '|' + ' '.join(sys.argv[1:]))\n"
            )
            wrapper = ud / "system/configs/emulationstation/themes" / core.BUILTIN_THEME
            wrapper.mkdir(parents=True)
            (wrapper / ".skydisc-theme").write_text("old")
            other_wrapper = ud / "system/configs/emulationstation/themes/other-theme"
            other_wrapper.mkdir(parents=True)
            (other_wrapper / ".skydisc-theme").write_text("foreign")
            plain_wrapper = ud / "system/configs/emulationstation/themes/plain"
            plain_wrapper.mkdir(parents=True)
            (plain_wrapper / "theme.xml").write_text("<theme/>")
            roms = ud / "roms/skydisc"
            (roms / "theme.xml").write_text(
                "<!-- skydisc-system-theme: old -->\n<theme/>\n"
            )
            (roms / ".theme.xml.skydisc-tmp").write_text("tmp")
            (roms / "Game.skydisc").write_text("generated")
            user_file = roms / "My Folder/note.txt"
            user_file.parent.mkdir(parents=True)
            user_file.write_text("keep")

            addon = core.remove_addon("SkyDisc", ud)
        finally:
            os.environ.pop("SUNSET_THEMES_DIR", None)
            os.environ.pop("SUNSET_SAVE_OVERLAY", None)

        self.assertEqual(addon.key, "skydisc")
        self.assertFalse(core.is_installed("skydisc", ud))
        self.assertFalse((ud / "system/skydisc").exists())
        self.assertFalse((ud / "system/skydisc-theme-copies.json").exists())
        self.assertFalse((ud / "system/services/skydisc_loader").exists())
        self.assertFalse(
            (ud / "system/configs/emulationstation/es_systems_skydisc.cfg").exists()
        )
        self.assertFalse((roms / "theme.xml").exists())
        self.assertFalse((roms / ".keep").exists())
        self.assertFalse((roms / ".theme.xml.skydisc-tmp").exists())
        self.assertFalse((roms / "Game.skydisc").exists())
        self.assertEqual(user_file.read_text(), "keep")
        self.assertFalse(wrapper.exists())
        self.assertTrue((other_wrapper / ".skydisc-theme").is_file())
        self.assertTrue((plain_wrapper / "theme.xml").is_file())
        self.assertFalse((builtin_logos / "skydisc.svg").exists())
        self.assertFalse((builtin_logos / "skydisc-w.svg").exists())
        self.assertTrue((builtin_logos / "ports.svg").is_file())
        self.assertFalse((mine_logos / "skydisc-w.svg").exists())
        self.assertEqual((mine_logos / "skydisc.svg").read_text(), "<svg>my logo</svg>\n")
        self.assertEqual((night_logos / "skydisc.svg").read_text(), svg)
        self.assertEqual((night_logos / "skydisc-w.svg").read_text(), "<svg>edited</svg>\n")
        self.assertEqual(manual.read_text(), svg)
        self.assertEqual(overlay_log.read_text().splitlines(), ["saved", "saved"])
        expected = (
            f"{ud / 'bios'}|{ud / 'system/skydisc/bios-state.json'}|--cleanup"
        )
        self.assertEqual(marker.read_text(), expected)
        log = core.log_path(ud).read_text()
        self.assertIn("Starting removal: SkyDisc", log)
        self.assertIn("SkyDisc: system theme removed.", log)
        self.assertIn("SkyDisc: old theme wrapper removed.", log)
        self.assertIn("SkyDisc: removed 3 unchanged theme logo copies.", log)
        self.assertIn("saved the Batocera overlay for built-in theme logo copies.", log)
        self.assertIn("service removal skipped", log)
        self.assertIn("Finished removal: SkyDisc", log)

    def test_remove_skydisc_keeps_custom_theme_and_files(self):
        ud = self.userdata
        roms = ud / "roms/skydisc"
        roms.mkdir(parents=True)
        (roms / "theme.xml").write_text("<custom theme/>")
        (roms / "notes.txt").write_text("mine")
        wrapper = ud / "system/configs/emulationstation/themes" / core.BUILTIN_THEME
        wrapper.mkdir(parents=True)
        (wrapper / "theme.xml").write_text("<custom/>")
        core.remove_addon(core.BUILTIN_BY_KEY["skydisc"], ud)
        self.assertEqual((roms / "theme.xml").read_text(), "<custom theme/>")
        self.assertEqual((roms / "notes.txt").read_text(), "mine")
        self.assertTrue((wrapper / "theme.xml").is_file())
        log = core.log_path(ud).read_text()
        self.assertNotIn("SkyDisc: system theme removed.", log)
        self.assertNotIn("old theme wrapper removed", log)

    def test_remove_skydisc_on_batocera_services_and_mounts(self):
        calls = Path(self.tmp.name) / "services.log"
        services = Path(self.tmp.name) / "batocera-services"
        services.write_text(f"#!/bin/sh\necho \"$@\" >> '{calls}'\nexit 0\n")
        os.chmod(services, 0o755)
        bin_dir = Path(self.tmp.name) / "bin"
        bin_dir.mkdir()
        umount_log = Path(self.tmp.name) / "umount.log"
        umount = bin_dir / "umount"
        umount.write_text(f"#!/bin/sh\necho \"$@\" >> '{umount_log}'\nexit 0\n")
        os.chmod(umount, 0o755)
        media = Path(self.tmp.name) / "media"
        mounts = [media / "skydisc-sr0", media / "skydisc-sr1"]
        for mount in mounts:
            mount.mkdir(parents=True)
        other = media / "other"
        other.mkdir()
        old_ud, old_svc = core.DEFAULT_USERDATA, core.BATOCERA_SERVICES
        old_path = os.environ.get("PATH", "")
        core.DEFAULT_USERDATA = str(self.userdata)
        core.BATOCERA_SERVICES = str(services)
        os.environ["SUNSET_ES_URL"] = self.base_url
        os.environ["SUNSET_MEDIA_DIR"] = str(media)
        os.environ["PATH"] = str(bin_dir) + os.pathsep + old_path
        try:
            core.run_install("skydisc", self.userdata, self.base_url)
            calls.unlink()
            Handler.HITS.clear()
            core.remove_addon("skydisc", self.userdata)
        finally:
            core.DEFAULT_USERDATA, core.BATOCERA_SERVICES = old_ud, old_svc
            os.environ["PATH"] = old_path
        self.assertEqual(calls.read_text().splitlines(), [
            "stop skydisc_loader", "disable skydisc_loader",
        ])
        self.assertIn("/isIdle", Handler.HITS)
        self.assertIn("/reloadgames", Handler.HITS)
        umount_lines = umount_log.read_text().splitlines()
        self.assertEqual(len(umount_lines), 2)
        for mount, line in zip(mounts, umount_lines):
            self.assertIn(str(mount), line)
            self.assertFalse(mount.exists(), mount)
        self.assertTrue(other.is_dir())
        log = core.log_path(self.userdata).read_text()
        self.assertIn("SkyDisc: service skydisc_loader stopped and disabled.", log)
        self.assertIn("released optical mount", log)

    def test_remove_skydisc_service_failure_continues(self):
        calls = Path(self.tmp.name) / "services.log"
        services = Path(self.tmp.name) / "batocera-services"
        services.write_text(
            "#!/bin/sh\n"
            f"echo \"$@\" >> '{calls}'\n"
            "echo 'ERROR: service failed'\n"
            "exit 1\n"
        )
        os.chmod(services, 0o755)
        ud = self.userdata
        (ud / "system/skydisc/bin").mkdir(parents=True)
        (ud / "system/skydisc/bin/skydisc-scan").write_text("x")
        (ud / "system/services").mkdir(parents=True)
        (ud / "system/services/skydisc_loader").write_text("x")
        old_ud, old_svc = core.DEFAULT_USERDATA, core.BATOCERA_SERVICES
        core.DEFAULT_USERDATA = str(ud)
        core.BATOCERA_SERVICES = str(services)
        try:
            core.remove_addon("skydisc", ud)
        finally:
            core.DEFAULT_USERDATA, core.BATOCERA_SERVICES = old_ud, old_svc
        self.assertFalse((ud / "system/skydisc").exists())
        self.assertFalse((ud / "system/services/skydisc_loader").exists())
        log = core.log_path(ud).read_text()
        self.assertIn("warning: Cannot stop the SkyDisc service", log)
        self.assertIn("warning: Cannot disable the SkyDisc service", log)
        self.assertNotIn("stopped and disabled.", log)

    def test_remove_addon_errors_and_other_addons_stay(self):
        self.assertTrue(core.can_remove(core.BUILTIN_BY_KEY["skydisc"]))
        self.assertFalse(core.can_remove(core.BUILTIN_BY_KEY["nightsky"]))
        self.assertFalse(core.can_remove(None))
        with self.assertRaises(core.InstallError) as ctx:
            core.remove_addon("nightsky", self.userdata)
        self.assertIn("Night Sky cannot be removed from Sunset.", str(ctx.exception))
        with self.assertRaises(core.InstallError) as ctx:
            core.remove_addon("does-not-exist", self.userdata)
        self.assertIn("Unknown add-on: does-not-exist", str(ctx.exception))
        core.run_install("nightsky", self.userdata, self.base_url)
        core.remove_addon("skydisc", self.userdata)
        self.assertTrue(core.is_installed("nightsky", self.userdata))
        self.assertFalse(core.is_installed("skydisc", self.userdata))
        log = core.log_path(self.userdata).read_text()
        self.assertIn("Starting removal: SkyDisc", log)
        self.assertIn("Finished removal: SkyDisc", log)

    def test_nightsky_install_and_update(self):
        events = []
        addon = core.run_install(
            "nightsky", self.userdata, self.base_url,
            lambda stage, done, total: events.append((stage, done, total)),
        )
        self.assertEqual(addon.key, "nightsky")
        self.assertTrue(core.is_installed("nightsky", self.userdata))
        theme = self.userdata / "themes" / "Night Sky"
        self.assertIn("Night Sky", (theme / "theme.xml").read_text())
        self.assertTrue((theme / "art/fonts/font.txt").is_file())
        self.assertFalse((theme / "README.txt").exists())
        self.assertEqual(oct(stat.S_IMODE((theme / "theme.xml").stat().st_mode)), "0o644")
        self.assertEqual(oct(stat.S_IMODE(theme.stat().st_mode)), "0o755")
        self.assertTrue(any(t == 4 for _, _, t in events if t))
        self.assertFalse((self.userdata / "themes" / ".night-sky-staging").exists())
        (theme / "stale.txt").write_text("old")
        core.run_install("nightsky", self.userdata, self.base_url)
        self.assertFalse((theme / "stale.txt").exists())
        self.assertTrue((theme / "theme.xml").is_file())
        self.assertEqual(sorted(p.name for p in (self.userdata / "themes").iterdir()), ["Night Sky"])

    def test_nightsky_rejects_unexpected_file(self):
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install("nightsky", self.userdata, self.base_url + "/bad")
        self.assertIn("unexpected file", str(ctx.exception))
        self.assertFalse((self.userdata / "themes" / "Night Sky").exists())

    def test_nightsky_rejects_zip_slip(self):
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install("nightsky", self.userdata, self.base_url + "/slip")
        self.assertIn("unsafe path", str(ctx.exception))
        self.assertFalse((self.userdata / "evil.txt").exists())
        self.assertFalse((self.userdata / "themes" / "evil.txt").exists())

    def test_nightsky_keeps_old_theme_on_failed_update(self):
        core.run_install("nightsky", self.userdata, self.base_url)
        theme = self.userdata / "themes" / "Night Sky"
        (theme / "marker.txt").write_text("keep")
        with self.assertRaises(core.InstallError):
            core.run_install("nightsky", self.userdata, self.base_url + "/bad")
        self.assertEqual((theme / "marker.txt").read_text(), "keep")

    def test_nightsky_rejects_missing_theme_xml(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.writestr("README.txt", "x")
            zf.writestr("Night Sky/art/a.txt", "a")
        with zipfile.ZipFile(buffer) as zf:
            with self.assertRaises(core.InstallError) as ctx:
                core._theme_files(zf)
        self.assertIn("theme.xml", str(ctx.exception))

    def test_rgsx_install_update_and_keeps_other_ports(self):
        ports = self.userdata / "roms" / "ports"
        (ports / "images").mkdir(parents=True)
        (ports / "videos").mkdir()
        (ports / "Sunset.sh").write_text("#!/bin/sh\necho sunset\n")
        (ports / "images" / "sunset.png").write_bytes(b"sunset icon")
        (ports / "videos" / "other.mp4").write_bytes(b"other video")
        (ports / "gamelist.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<gameList>\n"
            "  <!-- keep this comment -->\n"
            "  <game>\n"
            "    <path>./Sunset.sh</path>\n"
            "    <name>Sunset</name>\n"
            "  </game>\n"
            "</gameList>\n",
            encoding="utf-8",
        )
        events = []
        os.environ["SUNSET_RGSX_URL"] = self.base_url + "/rgsx/RGSX_full_latest.zip"
        try:
            addon = core.run_install(
                "rgsx", self.userdata, self.base_url,
                lambda stage, done, total: events.append((stage, done, total)),
            )
            self.assertEqual(addon.key, "rgsx")
            self.assertEqual(addon.name, "RGSX")
            self.assertTrue(core.is_installed("rgsx", self.userdata))
            self.assertTrue(core.is_installed(addon, self.userdata))
            rgsx = ports / "RGSX"
            for rel in ("RGSX.sh", "__main__.py", "assets/logo.txt"):
                self.assertTrue((rgsx / rel).is_file(), rel)
            self.assertEqual(
                (rgsx / "RGSX.sh").read_bytes(), RGSX_FILES["ports/RGSX/RGSX.sh"]
            )
            self.assertEqual(oct(stat.S_IMODE((rgsx / "RGSX.sh").stat().st_mode)), "0o755")
            self.assertEqual(oct(stat.S_IMODE((rgsx / "__main__.py").stat().st_mode)), "0o644")
            self.assertEqual(oct(stat.S_IMODE(rgsx.stat().st_mode)), "0o755")
            self.assertEqual(
                (ports / "images/RGSX.png").read_bytes(), RGSX_FILES["ports/images/RGSX.png"]
            )
            self.assertEqual(
                oct(stat.S_IMODE((ports / "images/RGSX.png").stat().st_mode)), "0o644"
            )
            self.assertEqual(
                (ports / "videos/RGSX.mp4").read_bytes(), RGSX_FILES["ports/videos/RGSX.mp4"]
            )
            # The windows/ folder in the ZIP is not unpacked.
            self.assertFalse((ports / "windows").exists())
            self.assertFalse((self.userdata / "roms/windows").exists())
            self.assertFalse((self.userdata / "windows").exists())
            # Other ports and their files stay.
            self.assertTrue((ports / "Sunset.sh").is_file())
            self.assertEqual((ports / "images/sunset.png").read_bytes(), b"sunset icon")
            self.assertEqual((ports / "videos/other.mp4").read_bytes(), b"other video")
            gamelist = ports / "gamelist.xml"
            root = ET.parse(gamelist).getroot()
            games = {
                (game.findtext("path") or "").strip(): game
                for game in root.findall("game")
            }
            self.assertEqual(set(games), {"./Sunset.sh", "./RGSX/RGSX.sh"})
            entry = games["./RGSX/RGSX.sh"]
            self.assertEqual(entry.findtext("name"), "RGSX")
            self.assertEqual(entry.findtext("image"), "./images/RGSX.png")
            self.assertEqual(entry.findtext("video"), "./videos/RGSX.mp4")
            self.assertEqual(entry.findtext("developer"), "RetroGameSets.fr")
            self.assertEqual(entry.findtext("genre"), "Various / Utilities")
            self.assertEqual(oct(stat.S_IMODE(gamelist.stat().st_mode)), "0o644")
            self.assertIn("keep this comment", gamelist.read_text(encoding="utf-8"))
            stages = [event[0] for event in events]
            for expected in (
                "Downloading RGSX...", "Unpacking RGSX...", "Installing RGSX files...",
            ):
                self.assertIn(expected, stages)
            self.assertTrue(any(total is None for _, _, total in events))
            self.assertEqual(Handler.HITS.count("/rgsx/RGSX_full_latest.zip"), 1)
            log = core.log_path(self.userdata).read_text()
            self.assertIn("Starting install: RGSX", log)
            self.assertIn("RGSX: gamelist entry updated", log)
            self.assertIn("Finished install: RGSX", log)
            # An update replaces the RGSX folder and does not duplicate the entry.
            (rgsx / "stale.txt").write_text("old")
            core.run_install("rgsx", self.userdata, self.base_url)
            self.assertFalse((rgsx / "stale.txt").exists())
            self.assertTrue((rgsx / "RGSX.sh").is_file())
            self.assertTrue((ports / "Sunset.sh").is_file())
            root = ET.parse(gamelist).getroot()
            self.assertEqual(len(root.findall("game")), 2)
            self.assertEqual(
                sorted(p.name for p in ports.iterdir()),
                ["RGSX", "Sunset.sh", "gamelist.xml", "images", "videos"],
            )
            self.assertFalse((ports / ".rgsx-staging").exists())
            self.assertFalse((ports / ".rgsx-old").exists())
        finally:
            os.environ.pop("SUNSET_RGSX_URL", None)

    def test_rgsx_ignores_zip_gamelist_and_other_folders(self):
        os.environ["SUNSET_RGSX_URL"] = self.base_url + "/rgsx/extra.zip"
        try:
            core.run_install("rgsx", self.userdata, self.base_url)
        finally:
            os.environ.pop("SUNSET_RGSX_URL", None)
        ports = self.userdata / "roms" / "ports"
        self.assertTrue((ports / "RGSX/RGSX.sh").is_file())
        self.assertFalse((self.userdata / "roms/README.md").exists())
        self.assertFalse((ports / "README.md").exists())
        root = ET.parse(ports / "gamelist.xml").getroot()
        paths = [(game.findtext("path") or "").strip() for game in root.findall("game")]
        self.assertEqual(paths, ["./RGSX/RGSX.sh"])
        self.assertTrue(core.is_installed("rgsx", self.userdata))

    def test_rgsx_rejects_bad_archives(self):
        cases = (
            ("/rgsx/missing.zip", "Cannot download RGSX"),
            ("/rgsx/bad.zip", "not a valid ZIP file"),
            ("/rgsx/slip.zip", "unsafe path"),
            ("/rgsx/link.zip", "unsupported entry"),
            ("/rgsx/missing-port.zip", "no ports/RGSX/RGSX.sh"),
        )
        for path, expected in cases:
            os.environ["SUNSET_RGSX_URL"] = self.base_url + path
            try:
                with self.assertRaises(core.InstallError, msg=path) as ctx:
                    core.run_install("rgsx", self.userdata, self.base_url)
            finally:
                os.environ.pop("SUNSET_RGSX_URL", None)
            self.assertIn(expected, str(ctx.exception), path)
            self.assertFalse(core.is_installed("rgsx", self.userdata), path)
            self.assertFalse((self.userdata / "roms/ports").exists(), path)
        self.assertFalse((self.userdata / "roms/evil.txt").exists())
        self.assertFalse((self.userdata / "evil.txt").exists())

    def test_rgsx_keeps_old_install_on_failed_update(self):
        os.environ["SUNSET_RGSX_URL"] = self.base_url + "/rgsx/RGSX_full_latest.zip"
        try:
            core.run_install("rgsx", self.userdata, self.base_url)
            rgsx = self.userdata / "roms/ports/RGSX"
            (rgsx / "marker.txt").write_text("keep")
            gamelist_path = self.userdata / "roms/ports/gamelist.xml"
            before = gamelist_path.read_bytes()
            for path in ("/rgsx/bad.zip", "/rgsx/slip.zip", "/rgsx/missing-port.zip"):
                os.environ["SUNSET_RGSX_URL"] = self.base_url + path
                with self.assertRaises(core.InstallError, msg=path):
                    core.run_install("rgsx", self.userdata, self.base_url)
                self.assertEqual((rgsx / "marker.txt").read_text(), "keep")
                self.assertTrue(core.is_installed("rgsx", self.userdata))
                self.assertEqual(gamelist_path.read_bytes(), before)
            self.assertFalse((self.userdata / "roms/ports/.rgsx-staging").exists())
            self.assertFalse((self.userdata / "roms/ports/.rgsx-old").exists())
        finally:
            os.environ.pop("SUNSET_RGSX_URL", None)

    def test_rgsx_leaves_invalid_gamelist_alone(self):
        ports = self.userdata / "roms" / "ports"
        ports.mkdir(parents=True)
        bad = "<gameList><game><path>./broken.sh</path>"
        (ports / "gamelist.xml").write_text(bad, encoding="utf-8")
        os.environ["SUNSET_RGSX_URL"] = self.base_url + "/rgsx/RGSX_full_latest.zip"
        try:
            core.run_install("rgsx", self.userdata, self.base_url)
        finally:
            os.environ.pop("SUNSET_RGSX_URL", None)
        self.assertEqual((ports / "gamelist.xml").read_text(encoding="utf-8"), bad)
        self.assertTrue(core.is_installed("rgsx", self.userdata))
        self.assertFalse((ports / "gamelist.xml.tmp").exists())
        self.assertIn("is not valid XML", core.log_path(self.userdata).read_text())

    def test_http_error_404(self):
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install("nightsky", self.userdata, self.base_url + "/missing")
        self.assertIn("HTTP 404", str(ctx.exception))

    def test_unreachable_server(self):
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install("nightsky", self.userdata, "http://127.0.0.1:9")
        self.assertIn("Cannot reach", str(ctx.exception))

    def test_unknown_addon(self):
        with self.assertRaises(core.InstallError):
            core.run_install("skyprofiles", self.userdata, self.base_url)

    def test_builtin_categories(self):
        catalog = core.load_catalog(self.userdata)
        self.assertEqual([a.key for a in catalog], ["skydisc", "nightsky", "rgsx"])
        groups = core.group_addons(catalog)
        self.assertEqual(
            [name for name, _ in groups],
            ["Discs & Drives", "Themes", "Game Downloads"],
        )
        self.assertEqual([a.key for a in groups[0][1]], ["skydisc"])
        self.assertEqual([a.key for a in groups[1][1]], ["nightsky"])
        self.assertEqual([a.key for a in groups[2][1]], ["rgsx"])

    def test_parse_repo_spec(self):
        self.assertEqual(core.parse_repo_spec("theskysanctum/batocera-skydisc"),
                         "theskysanctum/batocera-skydisc")
        self.assertEqual(core.parse_repo_spec("https://github.com/acme/cool-theme/"),
                         "acme/cool-theme")
        self.assertEqual(core.parse_repo_spec("acme/cool-theme.git"), "acme/cool-theme")
        for bad in ("", "owner", "a/b/c", "bad owner/repo", "owner/..", "owner/", "/repo"):
            with self.assertRaises(core.InstallError, msg=bad):
                core.parse_repo_spec(bad)

    def test_add_repo_fetches_metadata_and_categories(self):
        addon = core.add_repo(self.userdata, "acme/cool-theme", "themes")
        self.assertEqual(addon.key, "github:acme/cool-theme")
        self.assertEqual(addon.name, "Cool Theme")
        self.assertEqual(addon.category, "Themes")
        self.assertEqual(addon.branch, "main")
        self.assertEqual(addon.description, "A cool theme for tests.")
        self.assertTrue(core.repos_path(self.userdata).is_file())
        groups = core.group_addons(core.load_catalog(self.userdata))
        self.assertEqual(
            [name for name, _ in groups],
            ["Discs & Drives", "Themes", "Game Downloads"],
        )
        self.assertEqual([a.key for a in groups[1][1]], ["nightsky", "github:acme/cool-theme"])
        # A new category sorts after the built-in categories.
        core.add_repo(self.userdata, "acme/broken-tool", "Tools")
        groups = core.group_addons(core.load_catalog(self.userdata))
        self.assertEqual(
            [name for name, _ in groups],
            ["Discs & Drives", "Themes", "Game Downloads", "Tools"],
        )
        # Adding the same repo again moves it and does not make a duplicate.
        moved = core.add_repo(self.userdata, "ACME/COOL-THEME", "Emulation")
        self.assertEqual(moved.category, "Emulation")
        self.assertEqual(moved.name, "Cool Theme")
        groups = core.group_addons(core.load_catalog(self.userdata))
        self.assertEqual(
            [name for name, _ in groups],
            ["Discs & Drives", "Themes", "Game Downloads", "Emulation", "Tools"],
        )
        self.assertEqual(core.load_repo_records(self.userdata)[0]["category"], "Emulation")

    def test_add_repo_without_metadata_uses_master_fallback(self):
        addon = core.add_repo(self.userdata, "acme/fallback-repo", "Tools")
        self.assertEqual(addon.name, "fallback-repo")
        self.assertEqual(addon.branch, "")
        self.assertIn("GitHub add-on repository", addon.description)
        core.run_install(addon, self.userdata, self.base_url + "/missing")
        self.assertTrue(core.is_installed(addon, self.userdata))
        self.assertIn("fallback repo files",
                      (self.userdata / "system/fallback-repo/installed.txt").read_text())
        marker = core.repo_marker_path(self.userdata, "acme/fallback-repo")
        self.assertTrue(marker.is_file())
        self.assertIn("master", marker.read_text())

    def test_github_install(self):
        addon = core.add_repo(self.userdata, "acme/cool-theme", "Themes")
        events = []
        result = core.run_install(
            addon, self.userdata, self.base_url,
            lambda stage, done, total: events.append((stage, done, total)),
        )
        self.assertEqual(result.key, addon.key)
        self.assertTrue(core.is_installed(addon, self.userdata))
        self.assertIn("cool theme files",
                      (self.userdata / "system/cool-theme/installed.txt").read_text())
        stages = [event[0] for event in events]
        self.assertTrue(any("Downloading Cool Theme" in s for s in stages))
        self.assertTrue(any("Unpacking Cool Theme" in s for s in stages))
        self.assertTrue(any("Running the install script of Cool Theme" in s for s in stages))
        log = core.log_path(self.userdata).read_text()
        self.assertIn("Cool Theme installed.", log)
        self.assertIn("Finished install: Cool Theme", log)
        self.assertTrue(core.repo_marker_path(self.userdata, "acme/cool-theme").is_file())

    def test_github_installer_failure(self):
        addon = core.add_repo(self.userdata, "acme/broken-tool", "Tools")
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install(addon, self.userdata, self.base_url)
        message = str(ctx.exception)
        self.assertIn("failed (exit code 3)", message)
        self.assertIn("ERROR: simulated failure", message)
        self.assertFalse(core.is_installed(addon, self.userdata))
        self.assertFalse(core.repo_marker_path(self.userdata, "acme/broken-tool").exists())

    def test_github_repo_without_installer(self):
        addon = core.add_repo(self.userdata, "acme/no-installer", "Tools")
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install(addon, self.userdata, self.base_url)
        self.assertIn("no install.sh", str(ctx.exception))
        self.assertFalse(core.is_installed(addon, self.userdata))

    def test_github_unsafe_archive_rejected(self):
        addon = core.add_repo(self.userdata, "acme/unsafe", "Tools")
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install(addon, self.userdata, self.base_url)
        self.assertIn("unsafe path", str(ctx.exception))
        self.assertFalse(core.is_installed(addon, self.userdata))

    def test_github_symlink_archive_rejected(self):
        addon = core.add_repo(self.userdata, "acme/symlink", "Tools")
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install(addon, self.userdata, self.base_url)
        self.assertIn("unsupported entry", str(ctx.exception))
        self.assertFalse(core.is_installed(addon, self.userdata))

    def test_github_repo_not_found(self):
        addon = core.add_repo(self.userdata, "acme/missing-repo", "Tools")
        with self.assertRaises(core.InstallError) as ctx:
            core.run_install(addon, self.userdata, self.base_url)
        self.assertIn("Cannot download acme/missing-repo from GitHub", str(ctx.exception))
        self.assertFalse(core.is_installed(addon, self.userdata))

    def test_remove_repo(self):
        core.add_repo(self.userdata, "acme/cool-theme", "Themes")
        self.assertTrue(core.remove_repo(self.userdata, "acme/cool-theme"))
        self.assertEqual(core.load_repo_records(self.userdata), [])
        self.assertEqual(
            [a.key for a in core.load_catalog(self.userdata)],
            ["skydisc", "nightsky", "rgsx"],
        )
        self.assertFalse(core.remove_repo(self.userdata, "acme/cool-theme"))

    def test_corrupt_repos_file_is_ignored(self):
        path = core.repos_path(self.userdata)
        path.parent.mkdir(parents=True)
        path.write_text("{broken json", encoding="utf-8")
        self.assertEqual(core.load_repo_records(self.userdata), [])
        self.assertEqual(len(core.load_catalog(self.userdata)), 3)
        self.assertIn("Cannot read", core.log_path(self.userdata).read_text())


class InstallerTests(ServerCase):
    def run_install(self, *args, env_extra=None):
        env = dict(os.environ)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            ["sh", str(PROJECT / "install.sh"), *args],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )

    def run_piped(self, script, *args, env_extra=None):
        env = dict(os.environ)
        env.pop("SUNSET_ARCHIVE_URL", None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            ["sh", "-s", "--", *args], input=script, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
            cwd=str(PROJECT),
        )

    def test_shell_scripts_parse(self):
        for args in (
            ["sh", "-n", str(PROJECT / "install.sh")],
            ["bash", "-n", str(PROJECT / "install.sh")],
            ["bash", "-n", str(PROJECT / "overlay/roms/ports/Sunset.sh")],
        ):
            result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)

    def test_install_refuses_without_batocera(self):
        result = self.run_install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("for Batocera", result.stdout)
        self.assertFalse((self.userdata / "roms").exists())

    def test_piped_install_and_uninstall(self):
        script = (PROJECT / "install.sh").read_text()
        archive = self.base_url + "/sunset-repo.tar.gz"
        result = self.run_piped(
            script, "--userdata", str(self.userdata),
            env_extra={"SUNSET_ARCHIVE_URL": archive},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Downloading the Sunset overlay from " + archive, result.stdout)
        self.assertIn("Downloaded.", result.stdout)
        self.assertIn("Installed Sunset in", result.stdout)
        ports = self.userdata / "roms" / "ports"
        for rel in (
            "Sunset.sh", "images/sunset.png",
            ".data/sunset/sunset_core.py", ".data/sunset/sunset_ui.py",
            ".data/sunset/background.png", ".data/sunset/fonts/Outfit-Bold.ttf",
        ):
            self.assertTrue((ports / rel).is_file(), rel)
        self.assertEqual(oct(stat.S_IMODE((ports / "Sunset.sh").stat().st_mode)), "0o755")
        self.assertIn("Sunset", (ports / "gamelist.xml").read_text())
        self.assertFalse((ports / ".data/sunset/__pycache__").exists())
        # Piped uninstall does not need the archive; a bad archive URL is fine.
        result = self.run_piped(
            script, "uninstall", "--userdata", str(self.userdata),
            env_extra={"SUNSET_ARCHIVE_URL": self.base_url + "/missing-sunset.tar.gz"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Removed Sunset", result.stdout)
        self.assertFalse((ports / "Sunset.sh").exists())
        self.assertFalse((ports / ".data/sunset").exists())

    def test_piped_install_download_error(self):
        script = (PROJECT / "install.sh").read_text()
        result = self.run_piped(
            script, "--userdata", str(self.userdata),
            env_extra={"SUNSET_ARCHIVE_URL": self.base_url + "/missing-sunset.tar.gz"},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ERROR: cannot download Sunset from", result.stdout)
        self.assertFalse((self.userdata / "roms/ports/Sunset.sh").exists())

    def test_piped_install_bad_archive(self):
        script = (PROJECT / "install.sh").read_text()
        result = self.run_piped(
            script, "--userdata", str(self.userdata),
            env_extra={"SUNSET_ARCHIVE_URL": self.base_url + "/sunset-bad.tar.gz"},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("has no overlay folder where expected", result.stdout)
        self.assertFalse((self.userdata / "roms/ports/Sunset.sh").exists())

    def test_install_merge_and_uninstall(self):
        ports = self.userdata / "roms" / "ports"
        ports.mkdir(parents=True)
        existing = ('<?xml version="1.0"?>\n<gameList>\n'
                    '  <game><path>./Other.sh</path><name>Other</name></game>\n</gameList>\n')
        (ports / "gamelist.xml").write_text(existing)
        (self.userdata / "themes" / "Night Sky").mkdir(parents=True)
        (self.userdata / "themes" / "Night Sky" / "theme.xml").write_text("remove me")
        other_theme = self.userdata / "themes" / "Other Theme"
        other_theme.mkdir(parents=True)
        (other_theme / "theme.xml").write_text("keep me")

        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        port = ports / "Sunset.sh"
        self.assertTrue(port.is_file())
        self.assertEqual(oct(stat.S_IMODE(port.stat().st_mode)), "0o755")
        image = ports / "images" / "sunset.png"
        self.assertTrue(image.is_file())
        self.assertEqual(image.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        data = ports / ".data" / "sunset"
        for name in ("sunset_core.py", "sunset_ui.py", "background.png",
                     "fonts/Outfit-Bold.ttf", "fonts/OFL-DMSans.txt"):
            self.assertTrue((data / name).is_file(), name)
        self.assertEqual(oct(stat.S_IMODE((data / "sunset_ui.py").stat().st_mode)), "0o644")
        self.assertFalse((data / "__pycache__").exists())

        root = ET.parse(ports / "gamelist.xml").getroot()
        games = root.findall("game")
        self.assertEqual([g.findtext("path") for g in games], ["./Other.sh", "./Sunset.sh"])
        mine = games[1]
        self.assertEqual(mine.findtext("name"), "Sunset")
        self.assertEqual(mine.findtext("image"), "./images/sunset.png")
        self.assertEqual(mine.findtext("developer"), "The Sky Sanctum")
        self.assertIn("SkyDisc", mine.findtext("desc"))

        # A second install must not add a duplicate entry.
        result = self.run_install("install", "--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        root = ET.parse(ports / "gamelist.xml").getroot()
        self.assertEqual(len(root.findall("game")), 2)

        # Uninstall removes the port, its entry and its add-ons; other games stay.
        result = self.run_install("uninstall", "--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse(port.exists())
        self.assertFalse(image.exists())
        self.assertFalse(data.exists())
        root = ET.parse(ports / "gamelist.xml").getroot()
        self.assertEqual([g.findtext("path") for g in root.findall("game")], ["./Other.sh"])
        self.assertFalse((self.userdata / "themes" / "Night Sky").exists())
        self.assertEqual((other_theme / "theme.xml").read_text(), "keep me")

    def test_uninstall_removes_installed_addons_and_keeps_other_files(self):
        ports = self.userdata / "roms" / "ports"
        ports.mkdir(parents=True)
        (ports / "images").mkdir()
        (ports / "videos").mkdir()
        (ports / "Other.sh").write_text("#!/bin/sh\necho other\n")
        (ports / "images" / "other.png").write_bytes(b"other image")
        (ports / "videos" / "other.mp4").write_bytes(b"other video")
        (ports / "gamelist.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<gameList>\n"
            "  <!-- keep this comment -->\n"
            "  <game>\n"
            "    <path>./Other.sh</path>\n"
            "    <name>Other</name>\n"
            "  </game>\n"
            "</gameList>\n",
            encoding="utf-8",
        )
        other_theme = self.userdata / "themes" / "Other Theme"
        other_theme.mkdir(parents=True)
        (other_theme / "theme.xml").write_text("<theme/>")
        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        core.run_install("skydisc", self.userdata, self.base_url)
        core.run_install("nightsky", self.userdata, self.base_url)
        os.environ["SUNSET_RGSX_URL"] = self.base_url + "/rgsx/RGSX_full_latest.zip"
        try:
            core.run_install("rgsx", self.userdata, self.base_url)
        finally:
            os.environ.pop("SUNSET_RGSX_URL", None)
        # GDL is a separate fork of RGSX: port folder, image, save data and
        # gamelist entries (with or without the folder prefix).
        (ports / "GDL").mkdir()
        (ports / "GDL" / "GDL.sh").write_text("#!/bin/bash\necho gdl\n")
        (ports / "GDL" / "gdl_ui.py").write_text("print('gdl')\n")
        (ports / "images" / "GDL.png").write_bytes(b"GDL image")
        (ports / "videos" / "GDL.mp4").write_bytes(b"GDL video")
        gdl_saves = self.userdata / "saves" / "ports" / "gdl"
        gdl_saves.mkdir(parents=True)
        (gdl_saves / "gdl.sqlite3").write_bytes(b"gdl database")
        (gdl_saves / "gdl_settings.json").write_text("{}\n")
        (gdl_saves / "1FichierAPI.txt").write_text("key\n")
        (ports / "gamelist.xml").write_text(
            (ports / "gamelist.xml").read_text(encoding="utf-8").replace(
                "</gameList>",
                "  <game><path>./GDL/GDL.sh</path><name>GDL</name></game>\n"
                "  <game><path>./GDL.sh</path><name>GDL old</name></game>\n"
                "</gameList>",
            ),
            encoding="utf-8",
        )
        repo_addon = core.add_repo(self.userdata, "acme/cool-theme", "Themes")
        core.run_install(repo_addon, self.userdata, self.base_url)
        repo_file = self.userdata / "system/cool-theme/installed.txt"
        self.assertTrue((self.userdata / "system/skydisc/bin/skydisc-scan").is_file())
        self.assertTrue((self.userdata / "themes/Night Sky/theme.xml").is_file())
        self.assertTrue((ports / "RGSX/RGSX.sh").is_file())
        self.assertTrue((ports / "GDL/GDL.sh").is_file())
        self.assertTrue((gdl_saves / "gdl_settings.json").is_file())
        self.assertTrue(repo_file.is_file())
        self.assertTrue((self.userdata / "system/sunset/repos.json").is_file())

        result = self.run_install(
            "uninstall", "--userdata", str(self.userdata),
            env_extra={"SUNSET_GITHUB_CODELOAD": self.base_url + "/codeload"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("GitHub repo add-on acme/cool-theme has no uninstall.sh; its files stay.", result.stdout)
        self.assertIn("Removed SkyDisc.", result.stdout)
        self.assertIn("Removed Night Sky.", result.stdout)
        self.assertIn("Removed RGSX.", result.stdout)
        self.assertIn("Removed GDL.", result.stdout)
        self.assertIn("Removed Sunset and its add-ons.", result.stdout)
        self.assertFalse((ports / "Sunset.sh").exists())
        self.assertFalse((ports / ".data/sunset").exists())
        self.assertFalse((self.userdata / "system/skydisc").exists())
        self.assertFalse(
            (self.userdata / "system/configs/emulationstation/es_systems_skydisc.cfg").exists()
        )
        self.assertFalse((self.userdata / "system/services/skydisc_loader").exists())
        self.assertFalse((self.userdata / "roms/skydisc").exists())
        self.assertFalse((self.userdata / "themes/Night Sky").exists())
        self.assertTrue((other_theme / "theme.xml").is_file())
        self.assertFalse((ports / "RGSX").exists())
        self.assertFalse((ports / "images/RGSX.png").exists())
        self.assertFalse((ports / "videos/RGSX.mp4").exists())
        self.assertFalse((ports / "GDL").exists())
        self.assertFalse((ports / "images/GDL.png").exists())
        self.assertFalse((ports / "videos/GDL.mp4").exists())
        self.assertFalse((self.userdata / "saves/ports/gdl").exists())
        self.assertEqual((ports / "images/other.png").read_bytes(), b"other image")
        self.assertEqual((ports / "videos/other.mp4").read_bytes(), b"other video")
        self.assertTrue((ports / "Other.sh").is_file())
        gamelist = (ports / "gamelist.xml").read_text(encoding="utf-8")
        self.assertIn("keep this comment", gamelist)
        root = ET.parse(ports / "gamelist.xml").getroot()
        self.assertEqual([g.findtext("path") for g in root.findall("game")], ["./Other.sh"])
        self.assertEqual(oct(stat.S_IMODE((ports / "gamelist.xml").stat().st_mode)), "0o644")
        self.assertFalse((self.userdata / "system/sunset").exists())
        self.assertTrue(repo_file.is_file())

    def test_uninstall_runs_optional_repo_uninstall_scripts(self):
        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        removable = core.add_repo(self.userdata, "acme/removable-tool", "Tools")
        core.run_install(removable, self.userdata, self.base_url)
        broken = core.add_repo(self.userdata, "acme/broken-uninstall", "Tools")
        core.run_install(broken, self.userdata, self.base_url)
        tool_dir = self.userdata / "system/removable-tool"
        broken_dir = self.userdata / "system/broken-uninstall"
        self.assertTrue((tool_dir / "installed.txt").is_file())
        self.assertTrue((broken_dir / "installed.txt").is_file())

        # Markers for repos with unsafe, linked or missing archives. Their own
        # files must stay, and their uninstall scripts must never run.
        for repo, folder in (
            ("acme/unsafe", "unsafe"),
            ("acme/symlink", "symlink"),
            ("acme/missing-repo", "missing-repo"),
        ):
            keep = self.userdata / "system" / folder / "keep.txt"
            keep.parent.mkdir(parents=True)
            keep.write_text("keep")
            marker = core.repo_marker_path(self.userdata, repo)
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(f"{repo}\nmain\n2026-01-01 00:00:00\n", encoding="utf-8")
        installed = self.userdata / "system/sunset/installed"
        (installed / "not-a-repo.installed").write_text("../evil\nmain\n", encoding="utf-8")
        Handler.HITS.clear()

        result = self.run_install(
            "uninstall", "--userdata", str(self.userdata),
            env_extra={"SUNSET_GITHUB_CODELOAD": self.base_url + "/codeload"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Removed GitHub repo add-on acme/removable-tool.", result.stdout)
        self.assertFalse(tool_dir.exists())
        self.assertIn(
            "WARNING: Cannot remove GitHub repo add-on acme/broken-uninstall: "
            "the uninstall script failed (exit code 4): ERROR: simulated uninstall failure",
            result.stdout,
        )
        self.assertTrue((broken_dir / "installed.txt").is_file())
        self.assertIn(
            "WARNING: Cannot remove GitHub repo add-on acme/unsafe: "
            "the repository archive has an unsafe path: ../escape.txt",
            result.stdout,
        )
        self.assertIn(
            "WARNING: Cannot remove GitHub repo add-on acme/symlink: "
            "the repository archive has an unsupported entry: symlink-main/link",
            result.stdout,
        )
        self.assertIn(
            "WARNING: Cannot remove GitHub repo add-on acme/missing-repo: "
            "github.com/acme/missing-repo has no branch main (HTTP 404).",
            result.stdout,
        )
        self.assertIn(
            "WARNING: Skipped GitHub repo marker not-a-repo.installed: "
            "it has an invalid name or branch.",
            result.stdout,
        )
        for folder in ("unsafe", "symlink", "missing-repo"):
            self.assertEqual(
                (self.userdata / "system" / folder / "keep.txt").read_text(), "keep"
            )
        self.assertFalse((self.userdata / "system/sunset").exists())
        self.assertFalse((self.userdata / "roms/ports/Sunset.sh").exists())
        self.assertIn("Removed Sunset and its add-ons.", result.stdout)
        self.assertIn(
            "/codeload/acme/removable-tool/tar.gz/refs/heads/main", Handler.HITS
        )
        log = core.log_path(self.userdata).read_text()
        self.assertIn("acme/removable-tool: running uninstaller:", log)
        self.assertIn("Removable Tool removed.", log)
        self.assertIn("acme/removable-tool: uninstall finished.", log)
        self.assertIn("acme/broken-uninstall: warning: the uninstall script failed", log)
        self.assertIn("acme/unsafe: warning: the repository archive has an unsafe path", log)

    def test_uninstall_skips_repos_without_install_markers(self):
        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        core.add_repo(self.userdata, "acme/removable-tool", "Tools")
        Handler.HITS.clear()
        result = self.run_install(
            "uninstall", "--userdata", str(self.userdata),
            env_extra={"SUNSET_GITHUB_CODELOAD": self.base_url + "/codeload"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("acme/removable-tool", result.stdout)
        self.assertFalse(any("removable-tool" in hit for hit in Handler.HITS))
        self.assertIn("Removed GitHub repo add-on records.", result.stdout)
        self.assertFalse((self.userdata / "system/sunset").exists())

    def test_invalid_gamelist_is_left_alone(self):
        ports = self.userdata / "roms" / "ports"
        ports.mkdir(parents=True)
        bad = "<gameList><game>broken"
        (ports / "gamelist.xml").write_text(bad)
        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("not valid XML", result.stdout)
        self.assertEqual((ports / "gamelist.xml").read_text(), bad)
        self.assertTrue((ports / "Sunset.sh").is_file())

    def test_install_creates_new_gamelist(self):
        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        gamelist = self.userdata / "roms" / "ports" / "gamelist.xml"
        self.assertIn("Sunset", gamelist.read_text())

    def test_uninstall_does_not_create_gamelist(self):
        result = self.run_install("uninstall", "--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse((self.userdata / "roms" / "ports" / "gamelist.xml").exists())

    def test_uninstall_keeps_gamelist_without_entry(self):
        ports = self.userdata / "roms" / "ports"
        ports.mkdir(parents=True)
        text = ('<?xml version="1.0"?>\n<gameList>\n'
                '  <game><path>./Other.sh</path><name>Other</name></game>\n</gameList>\n')
        (ports / "gamelist.xml").write_text(text)
        result = self.run_install("uninstall", "--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual((ports / "gamelist.xml").read_text(), text)

    def test_port_launcher_runs_windowed(self):
        result = self.run_install("--userdata", str(self.userdata))
        self.assertEqual(result.returncode, 0, result.stdout)
        env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
                   SUNSET_USERDATA=str(self.userdata))
        proc = subprocess.Popen(
            ["sh", str(self.userdata / "roms/ports/Sunset.sh"), "--windowed"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        try:
            time.sleep(2.0)
            self.assertIsNone(proc.poll(), proc.stdout.read() if proc.poll() is not None else "")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        log = core.log_path(self.userdata).read_text()
        self.assertIn("Sunset 1.1 started", log)

    def test_cli_add_and_remove_repo(self):
        env = dict(
            os.environ,
            SUNSET_GITHUB_API=self.base_url + "/api",
            SUNSET_GITHUB_CODELOAD=self.base_url + "/codeload",
            SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
        )
        script = str(APP_DIR / "sunset_ui.py")
        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--add-repo", "acme/cool-theme", "--category", "themes"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Added acme/cool-theme to Themes: Cool Theme", result.stdout)
        records = core.load_repo_records(self.userdata)
        self.assertEqual(records[0]["repo"], "acme/cool-theme")
        self.assertEqual(records[0]["category"], "Themes")
        self.assertEqual(records[0]["branch"], "main")

        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--remove-repo", "acme/cool-theme"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Removed acme/cool-theme", result.stdout)
        self.assertEqual(core.load_repo_records(self.userdata), [])

        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--add-repo", "not-a-repo"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("owner/repo", result.stdout)


    def test_cli_remove_addon(self):
        env = dict(
            os.environ,
            SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
        )
        script = str(APP_DIR / "sunset_ui.py")
        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--remove-addon", "skydisc"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Removed SkyDisc.", result.stdout)
        core.run_install("skydisc", self.userdata, self.base_url)
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--remove-addon", "SkyDisc"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Removed SkyDisc.", result.stdout)
        self.assertFalse(core.is_installed("skydisc", self.userdata))
        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--remove-addon", "nightsky"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Night Sky cannot be removed from Sunset.", result.stdout)
        result = subprocess.run(
            [sys.executable, script, "--userdata", str(self.userdata),
             "--remove-addon", "nope"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown add-on: nope", result.stdout)


class UiTests(ServerCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import pygame
        cls.pygame = pygame
        pygame.init()
        cls.screen = pygame.display.set_mode((ui.WIDTH, ui.HEIGHT))

    @classmethod
    def tearDownClass(cls):
        cls.pygame.quit()
        super().tearDownClass()

    def wait(self, app, timeout=15.0):
        end = time.time() + timeout
        while app.state == "busy" and time.time() < end:
            app.update(0.05)
            time.sleep(0.01)
        self.assertNotEqual(app.state, "busy", "install did not finish in time")

    def test_main_screen_and_navigation(self):
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        self.assertEqual(app.state, "main")
        self.assertEqual(app.selected, 0)
        self.assertEqual([row[2] for row in app.row_layout if row[0] == "header"],
                         ["DISCS & DRIVES", "THEMES", "GAME DOWNLOADS"])
        self.assertEqual([a.key for a in app.addons], ["skydisc", "nightsky", "rgsx"])
        self.assertFalse(app.installed["skydisc"])
        self.assertFalse(app.installed["nightsky"])
        self.assertFalse(app.installed["rgsx"])
        app.draw()
        self.assertGreater(app.max_scroll, 0)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertEqual(app.selected, 1)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertEqual(app.selected, 2)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertEqual(app.selected, 0)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_UP))
        self.assertEqual(app.selected, 2)
        app.handle_event(self.pygame.event.Event(self.pygame.JOYHATMOTION, hat=0, value=(0, 1)))
        self.assertEqual(app.selected, 1)
        app.handle_event(self.pygame.event.Event(self.pygame.JOYHATMOTION, hat=0, value=(0, -1)))
        self.assertEqual(app.selected, 2)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_ESCAPE))
        self.assertTrue(app.quit)

    def test_joystick_axis_debounce(self):
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        down = self.pygame.event.Event(self.pygame.JOYAXISMOTION, axis=1, value=0.9)
        app.handle_event(down)
        self.assertEqual(app.selected, 1)
        app.handle_event(down)
        self.assertEqual(app.selected, 1)
        app.handle_event(self.pygame.event.Event(self.pygame.JOYAXISMOTION, axis=1, value=0.0))
        app.handle_event(self.pygame.event.Event(self.pygame.JOYAXISMOTION, axis=1, value=-0.9))
        self.assertEqual(app.selected, 0)

    def test_install_both_with_keys_and_gamepad(self):
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
        self.assertEqual(app.state, "busy")
        self.assertEqual(app.busy_addon.key, "skydisc")
        app.draw()
        self.wait(app)
        self.assertEqual(app.state, "done", app.result_message)
        self.assertEqual(app.result_title, "SkyDisc installed")
        self.assertTrue(core.is_installed("skydisc", self.userdata))
        app.draw()
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_ESCAPE))
        self.assertEqual(app.state, "main")
        self.assertTrue(app.installed["skydisc"])
        self.assertFalse(app.installed["nightsky"])
        app.handle_event(self.pygame.event.Event(self.pygame.JOYHATMOTION, hat=0, value=(0, -1)))
        self.assertEqual(app.selected, 1)
        app.handle_event(self.pygame.event.Event(self.pygame.JOYBUTTONDOWN, button=0))
        self.assertEqual(app.state, "busy")
        self.assertEqual(app.busy_addon.key, "nightsky")
        self.wait(app)
        self.assertEqual(app.state, "done", app.result_message)
        self.assertEqual(app.result_title, "Night Sky installed")
        self.assertTrue(core.is_installed("nightsky", self.userdata))
        app.handle_event(self.pygame.event.Event(self.pygame.JOYBUTTONDOWN, button=1))
        self.assertEqual(app.state, "main")
        self.assertTrue(app.installed["nightsky"])
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
        self.wait(app)
        self.assertEqual(app.state, "done")
        app.draw()

    def test_error_flow(self):
        os.environ["SUNSET_SKYDISC_ARCHIVE_URL"] = self.base_url + "/missing-skydisc.tar.gz"
        try:
            app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
            app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
            self.wait(app)
        finally:
            os.environ.pop("SUNSET_SKYDISC_ARCHIVE_URL", None)
        self.assertEqual(app.state, "error")
        self.assertEqual(app.result_title, "Install failed")
        self.assertIn("Cannot download SkyDisc from GitHub", app.result_message)
        self.assertIn("HTTP 404", app.result_message)
        app.draw()
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
        self.assertEqual(app.state, "main")
        self.assertFalse(app.installed["skydisc"])
        log = core.log_path(self.userdata).read_text()
        self.assertIn("FAILED: Cannot download SkyDisc from GitHub", log)

    def test_events_ignored_while_busy(self):
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
        self.assertEqual(app.state, "busy")
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_ESCAPE))
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertFalse(app.quit)
        self.assertEqual(app.selected, 0)
        self.assertEqual(app.state, "busy")
        self.wait(app)

    def test_mouse_selects_and_clicks_install(self):
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        app.handle_event(self.pygame.event.Event(
            self.pygame.MOUSEBUTTONDOWN, button=1, pos=app.addon_rect(1).center))
        self.assertEqual(app.selected, 1)
        self.assertEqual(app.state, "main")
        app.handle_event(self.pygame.event.Event(
            self.pygame.MOUSEBUTTONDOWN, button=1, pos=app.button_rect(1).center))
        self.assertEqual(app.state, "busy")
        self.assertEqual(app.busy_addon.key, "nightsky")
        self.wait(app)
        self.assertEqual(app.state, "done")
        app.handle_event(self.pygame.event.Event(
            self.pygame.MOUSEBUTTONDOWN, button=1, pos=(10, 10)))
        self.assertEqual(app.state, "main")
        # A click outside the list area does not select an add-on.
        app.selected = 0
        app.handle_event(self.pygame.event.Event(
            self.pygame.MOUSEBUTTONDOWN, button=1, pos=(500, 690)))
        self.assertEqual(app.selected, 0)

    def test_categories_with_repos_and_scrolling(self):
        core.add_repo(self.userdata, "acme/cool-theme", "themes")
        core.add_repo(self.userdata, "acme/broken-tool", "Tools")
        core.add_repo(self.userdata, "acme/fallback-repo", "Emulation")
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        self.assertEqual(
            [row[2] for row in app.row_layout if row[0] == "header"],
            ["DISCS & DRIVES", "THEMES", "GAME DOWNLOADS", "EMULATION", "TOOLS"],
        )
        self.assertEqual([a.key for a in app.addons], [
            "skydisc", "nightsky", "github:acme/cool-theme", "rgsx",
            "github:acme/fallback-repo", "github:acme/broken-tool",
        ])
        self.assertGreater(app.max_scroll, 0)
        app.draw()
        # Mouse wheel scrolls the list, clamped to its bounds.
        app.handle_event(self.pygame.event.Event(self.pygame.MOUSEWHEEL, y=-1))
        self.assertEqual(app.scroll, 72)
        app.handle_event(self.pygame.event.Event(self.pygame.MOUSEWHEEL, y=1))
        self.assertEqual(app.scroll, 0)
        # Keyboard selection scrolls the selected card into view.
        for _ in range(4):
            app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertEqual(app.selected, 4)
        self.assertGreater(app.scroll, 0)
        rect = app.addon_rect(4)
        self.assertGreaterEqual(rect.top, ui.VIEW_TOP)
        self.assertLessEqual(rect.bottom, ui.VIEW_BOTTOM)
        app.draw()
        # Select the repo in Themes and install it with the mouse button.
        app.selected = 2
        app.ensure_visible()
        app.draw()
        app.handle_event(self.pygame.event.Event(
            self.pygame.MOUSEBUTTONDOWN, button=1, pos=app.button_rect(2).center))
        self.assertEqual(app.state, "busy")
        self.assertEqual(app.busy_addon.target, "acme/cool-theme")
        self.wait(app)
        self.assertEqual(app.state, "done", app.result_message)
        self.assertEqual(app.result_title, "Cool Theme installed")
        self.assertTrue(app.installed["github:acme/cool-theme"])
        self.assertTrue(core.repo_marker_path(self.userdata, "acme/cool-theme").is_file())
        app.draw()
        app.handle_event(self.pygame.event.Event(self.pygame.KEYDOWN, key=self.pygame.K_ESCAPE))
        self.assertEqual(app.state, "main")

    def test_remove_skydisc_mouse_confirm_cancel_and_done(self):
        core.run_install("skydisc", self.userdata, self.base_url)
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        self.assertTrue(app.installed["skydisc"])
        remove_btn = app.remove_button_rect(0)
        self.assertIsNotNone(remove_btn)
        self.assertIsNone(app.remove_button_rect(1))
        self.assertTrue(app.addon_rect(0).contains(remove_btn))
        app.draw()

        def click(rect):
            return self.pygame.event.Event(
                self.pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center
            )

        app.handle_event(click(remove_btn))
        self.assertEqual(app.state, "confirm")
        self.assertEqual(app.confirm_addon.key, "skydisc")
        self.assertTrue(app.installed["skydisc"])
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertEqual(app.state, "confirm")
        self.assertEqual(app.selected, 0)
        app.draw()
        panel, lines, confirm_btn, cancel_btn = app.confirm_rects()
        self.assertTrue(panel.contains(confirm_btn))
        self.assertTrue(panel.contains(cancel_btn))
        self.assertTrue(1 <= len(lines) <= 4)
        app.handle_event(click(cancel_btn))
        self.assertEqual(app.state, "main")
        self.assertIsNone(app.confirm_addon)
        self.assertTrue(app.installed["skydisc"])
        app.handle_event(click(remove_btn))
        self.assertEqual(app.state, "confirm")
        app.handle_event(self.pygame.event.Event(
            self.pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5)))
        self.assertEqual(app.state, "main")
        app.handle_event(click(remove_btn))
        self.assertEqual(app.state, "confirm")
        app.handle_event(click(confirm_btn))
        self.assertEqual(app.state, "busy")
        self.assertEqual(app.action, "remove")
        self.assertEqual(app.busy_addon.key, "skydisc")
        app.draw()
        self.wait(app)
        self.assertEqual(app.state, "done", app.result_message)
        self.assertEqual(app.result_title, "SkyDisc removed")
        self.assertIn("SkyDisc", app.result_message)
        self.assertFalse(app.installed["skydisc"])
        self.assertFalse(core.is_installed("skydisc", self.userdata))
        self.assertIsNone(app.remove_button_rect(0))
        app.draw()
        app.handle_event(click(self.pygame.Rect(10, 10, 2, 2)))
        self.assertEqual(app.state, "main")

    def test_remove_skydisc_keyboard_and_gamepad(self):
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_DELETE))
        self.assertEqual(app.state, "main")
        core.run_install("skydisc", self.userdata, self.base_url)
        core.run_install("nightsky", self.userdata, self.base_url)
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_DELETE))
        self.assertEqual(app.state, "confirm")
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_ESCAPE))
        self.assertEqual(app.state, "main")
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_DELETE))
        self.assertEqual(app.state, "confirm")
        app.handle_event(self.pygame.event.Event(
            self.pygame.JOYBUTTONDOWN, button=1))
        self.assertEqual(app.state, "main")
        app.handle_event(self.pygame.event.Event(
            self.pygame.JOYBUTTONDOWN, button=2))
        self.assertEqual(app.state, "confirm")
        app.handle_event(self.pygame.event.Event(
            self.pygame.JOYBUTTONDOWN, button=0))
        self.assertEqual(app.state, "busy")
        self.assertEqual(app.action, "remove")
        self.wait(app)
        self.assertEqual(app.state, "done")
        self.assertEqual(app.result_title, "SkyDisc removed")
        self.assertFalse(app.installed["skydisc"])
        self.assertTrue(app.installed["nightsky"])
        self.assertTrue(core.is_installed("nightsky", self.userdata))
        app.handle_event(self.pygame.event.Event(
            self.pygame.JOYBUTTONDOWN, button=1))
        self.assertEqual(app.state, "main")
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_DOWN))
        self.assertEqual(app.selected, 1)
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_DELETE))
        app.handle_event(self.pygame.event.Event(
            self.pygame.JOYBUTTONDOWN, button=2))
        self.assertEqual(app.state, "main")
        self.assertTrue(app.installed["nightsky"])

    def test_remove_error_flow(self):
        core.run_install("skydisc", self.userdata, self.base_url)
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        original = core.remove_addon

        def fail(addon, userdata):
            raise core.InstallError("simulated removal failure")

        core.remove_addon = fail
        try:
            app.handle_event(self.pygame.event.Event(
                self.pygame.KEYDOWN, key=self.pygame.K_DELETE))
            app.handle_event(self.pygame.event.Event(
                self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
            self.wait(app)
        finally:
            core.remove_addon = original
        self.assertEqual(app.state, "error")
        self.assertEqual(app.result_title, "Remove failed")
        self.assertIn("simulated removal failure", app.result_message)
        app.draw()
        app.handle_event(self.pygame.event.Event(
            self.pygame.KEYDOWN, key=self.pygame.K_RETURN))
        self.assertEqual(app.state, "main")
        self.assertTrue(app.installed["skydisc"])
        self.assertIsNotNone(app.remove_button_rect(0))

    def test_install_rgsx_from_card(self):
        os.environ["SUNSET_RGSX_URL"] = self.base_url + "/rgsx/RGSX_full_latest.zip"
        try:
            app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
            self.assertEqual([a.key for a in app.addons], ["skydisc", "nightsky", "rgsx"])
            self.assertFalse(app.installed["rgsx"])
            app.selected = 2
            app.ensure_visible()
            app.draw()
            app.handle_event(self.pygame.event.Event(
                self.pygame.MOUSEBUTTONDOWN, button=1, pos=app.button_rect(2).center))
            self.assertEqual(app.state, "busy")
            self.assertEqual(app.busy_addon.key, "rgsx")
            self.wait(app)
            self.assertEqual(app.state, "done", app.result_message)
            self.assertEqual(app.result_title, "RGSX installed")
            self.assertTrue(core.is_installed("rgsx", self.userdata))
            self.assertTrue(app.installed["rgsx"])
            self.assertIsNone(app.remove_button_rect(2))
            app.draw()
        finally:
            os.environ.pop("SUNSET_RGSX_URL", None)

    def test_update_badge_after_install(self):
        core.run_install("nightsky", self.userdata, self.base_url)
        app = ui.AddonsApp(self.userdata, self.base_url, self.screen)
        self.assertTrue(app.installed["nightsky"])
        self.assertFalse(app.installed["skydisc"])
        self.assertFalse(app.installed["rgsx"])


if __name__ == "__main__":
    unittest.main()
