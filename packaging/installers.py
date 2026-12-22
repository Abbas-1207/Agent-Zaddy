"""Turn the PyInstaller build in dist/ into the installers people expect, next to the archives.

    python packaging/installers.py      # after packaging/build.py

    Linux    AgentZaddy-<v>-linux-x64.AppImage    run it directly (chmod +x)
             ultradive_<v>_amd64.deb             sudo apt install ./ultradive_<v>_amd64.deb
    Windows  AgentZaddy-<v>-windows-x64-setup.exe  per-user install, Start menu entry, uninstaller
    macOS    AgentZaddy-<v>-macos-arm64.dmg        drag AgentZaddy to Applications

Needs: Linux dpkg-deb and appimagetool (downloaded if missing), Windows Inno Setup (iscc),
macOS hdiutil. The .zip/.tar.gz archives from build.py stay: the in-app updater uses them.
Prints one path per line and appends them to $GITHUB_OUTPUT as `installers`.
"""
from __future__ import annotations

import os
import platform
import shutil
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST, BUILD = ROOT / "dist", ROOT / "build"
NAME, APP_ID = "AgentZaddy", "io.github.abbas-1207.agentzaddy"
SUMMARY = "An AI agent that watches your screen and uses your computer for you"
HOMEPAGE = "https://github.com/Abbas-1207/Agent-Zaddy"
APPIMAGETOOL = ("https://github.com/AppImage/appimagetool/releases/download/continuous/"
                "appimagetool-x86_64.AppImage")


def _version() -> str:
    sys.path.insert(0, str(ROOT))
    from ultradive import __version__
    return __version__


def _arch() -> str:
    m = platform.machine().lower()
    return {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(m, m)


def _desktop_entry(exec_line: str, icon: str) -> str:
    return (f"[Desktop Entry]\nType=Application\nName={NAME}\nComment={SUMMARY}\nExec={exec_line}\n"
            f"Icon={icon}\nCategories=Utility;\nTerminal=false\nStartupWMClass={NAME}\n")


def _copytree(src: Path, dst: Path):
    shutil.copytree(src, dst, symlinks=True)


def deb(version: str) -> Path:
    """/opt/ultradive with the build, a launcher in /usr/bin and a menu entry."""
    arch = {"x64": "amd64", "arm64": "arm64"}[_arch()]
    root = BUILD / "deb"
    shutil.rmtree(root, ignore_errors=True)
    _copytree(DIST / NAME, root / "opt" / "ultradive")
    (root / "usr" / "bin").mkdir(parents=True)
    launcher = root / "usr" / "bin" / "ultradive-app"
    launcher.write_text('#!/bin/sh\nexec /opt/ultradive/AgentZaddy "$@"\n')
    cli = root / "usr" / "bin" / "ultradive"
    cli.write_text('#!/bin/sh\nexec /opt/ultradive/AgentZaddy cli "$@"\n')
    for f in (launcher, cli):
        f.chmod(0o755)
    for old in ("openskydive", "opendive"):                             # the old command names
        (root / "usr" / "bin" / old).symlink_to("ultradive")
    (root / "usr" / "bin" / "openskydive-app").symlink_to("ultradive-app")
    apps = root / "usr" / "share" / "applications"
    apps.mkdir(parents=True)
    (apps / f"{APP_ID}.desktop").write_text(_desktop_entry("/opt/ultradive/AgentZaddy", "ultradive"))
    icons = root / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    icons.mkdir(parents=True)
    shutil.copy(BUILD / "ultradive.png", icons / "ultradive.png")
    size_kb = sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) // 1024
    (root / "DEBIAN").mkdir()
    (root / "DEBIAN" / "control").write_text(
        f"Package: ultradive\nVersion: {version}\nArchitecture: {arch}\nMaintainer: AgentZaddy <noreply@github.com>\n"
        f"Installed-Size: {size_kb}\nSection: utils\nPriority: optional\nHomepage: {HOMEPAGE}\n"
        "Depends: libc6, libportaudio2, libxcb-cursor0\n"
        "Conflicts: openskydive, opendive\nReplaces: openskydive, opendive\n"   # its names before the renames
        "Provides: openskydive, opendive\n"
        "Recommends: xvfb\n"
        f"Description: {SUMMARY}\n"
        " Tell it what you want in words or by voice; it watches the screen and clicks and types.\n")
    out = DIST / f"ultradive_{version}_{arch}.deb"
    subprocess.run(["dpkg-deb", "--build", "--root-owner-group", "-Zxz", str(root), str(out)], check=True)
    return out


def appimage(version: str) -> Path:
    appdir = BUILD / f"{NAME}.AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    _copytree(DIST / NAME, appdir / "usr" / "lib" / "ultradive")
    run = appdir / "AppRun"
    run.write_text('#!/bin/sh\nHERE="$(dirname "$(readlink -f "$0")")"\n'
                   'exec "$HERE/usr/lib/ultradive/AgentZaddy" "$@"\n')
    run.chmod(0o755)
    (appdir / f"{APP_ID}.desktop").write_text(_desktop_entry("AgentZaddy", "ultradive"))
    shutil.copy(BUILD / "ultradive.png", appdir / "ultradive.png")
    tool = shutil.which("appimagetool")
    if not tool:
        tool = str(BUILD / "appimagetool")
        if not Path(tool).exists():
            urllib.request.urlretrieve(APPIMAGETOOL, tool)
        Path(tool).chmod(Path(tool).stat().st_mode | stat.S_IEXEC)
    out = DIST / f"{NAME}-{version}-linux-{_arch()}.AppImage"
    env = {**os.environ, "ARCH": {"x64": "x86_64", "arm64": "aarch64"}[_arch()],
           "APPIMAGE_EXTRACT_AND_RUN": "1"}        # CI runners have no FUSE
    subprocess.run([tool, "--no-appstream", str(appdir), str(out)], check=True, env=env)
    return out


ISS = r"""
#define V "{version}"
[Setup]
AppId={{{{96D4B63A-B815-48FB-8492-01981B51386B}}
AppName=AGENT ZADDY
AppVersion={{#V}}
AppPublisher=AGENT ZADDY
AppPublisherURL={homepage}
DefaultDirName={{localappdata}}\Programs\AgentZaddy
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir={dist}
OutputBaseFilename=AgentZaddy-{{#V}}-windows-{arch}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={{app}}\AgentZaddy.exe
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "{src}\*"; DestDir: "{{app}}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{{userprograms}}\AGENT ZADDY"; Filename: "{{app}}\AgentZaddy.exe"
Name: "{{userdesktop}}\AGENT ZADDY"; Filename: "{{app}}\AgentZaddy.exe"; Tasks: desktopicon

[Run]
Filename: "{{app}}\AgentZaddy.exe"; Description: "Open AGENT ZADDY"; Flags: nowait postinstall skipifsilent
"""


def windows_setup(version: str) -> Path:
    iss = BUILD / "ultradive.iss"
    iss.write_text(ISS.format(version=version, homepage=HOMEPAGE, dist=DIST, arch=_arch(), src=DIST / NAME))
    iscc = shutil.which("iscc") or next((str(p) for p in (
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe") if p.exists()), None)
    if not iscc:
        raise SystemExit("Inno Setup not found (choco install innosetup)")
    subprocess.run([iscc, "/Q", str(iss)], check=True)
    return DIST / f"{NAME}-{version}-windows-{_arch()}-setup.exe"


def dmg(version: str) -> Path:
    stage = BUILD / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    _copytree(DIST / f"{NAME}.app", stage / f"{NAME}.app")
    (stage / "Applications").symlink_to("/Applications")
    out = DIST / f"{NAME}-{version}-macos-{_arch()}.dmg"
    out.unlink(missing_ok=True)
    subprocess.run(["hdiutil", "create", "-volname", NAME, "-srcfolder", str(stage), "-ov", "-format", "UDZO",
                    str(out)], check=True)
    return out


def main():
    version = _version()
    if sys.platform.startswith("linux"):
        outs = [appimage(version), deb(version)]
    elif sys.platform == "win32":
        outs = [windows_setup(version)]
    else:
        outs = [dmg(version)]
    for o in outs:
        print(o)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as fh:
            fh.write("installers<<EOF\n" + "\n".join(str(o) for o in outs) + "\nEOF\n")


if __name__ == "__main__":
    main()
