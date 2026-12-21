"""Updates: find a newer release on GitHub and install it.

Downloaded app (the release binaries): download this OS's build of the latest release,
check it against the release's SHA256SUMS.txt, unpack it next to the current install, then
restart. The swap is done by the *new* binary after the old one exits (a running Windows
program can't replace its own files):

    UltraDive.update/…/UltraDive --finish-update <install dir> <old pid>
        waits for the old app to exit, replaces the install dir with the new files,
        starts the updated app, which then deletes UltraDive.update.

From source (a git checkout): `git pull --ff-only` when the working tree is clean.
"""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

from . import __version__

REPO = "ReallyFloppyPenguin/UltraDive"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
STAGING = "UltraDive.update"


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """The folder (or macOS .app bundle) that holds the running app."""
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        for p in exe.parents:
            if p.suffix == ".app":
                return p
    return exe.parent


def managed_install() -> str:
    """Why this copy can't replace itself ("" if it can): AppImages and system packages update by download."""
    if os.environ.get("APPIMAGE"):
        return "appimage"
    d = install_dir()
    if not os.access(d.parent, os.W_OK) or not os.access(d, os.W_OK):
        return "package"                   # e.g. the .deb in /opt, or Program Files
    return ""


def source_dir() -> Path | None:
    root = Path(__file__).resolve().parent.parent
    return root if (root / ".git").exists() else None


def _ver(v: str) -> tuple:
    out = []
    for part in v.lstrip("v").split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        out.append(int(num) if num else 0)
    return tuple(out)


def asset_suffix() -> str:
    osname = {"linux": "linux", "win32": "windows", "darwin": "macos"}.get(sys.platform, sys.platform)
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower())
    return f"-{osname}-{arch}"


def check(timeout: float = 8.0) -> dict:
    """{'current', 'latest', 'newer', 'notes', 'url', 'asset', 'asset_url', 'sums_url'}."""
    import httpx
    r = httpx.get(API, timeout=timeout, headers={"Accept": "application/vnd.github+json"}, follow_redirects=True)
    r.raise_for_status()
    rel = r.json()
    latest = rel.get("tag_name", "").lstrip("v")
    info = {"current": __version__, "latest": latest, "newer": _ver(latest) > _ver(__version__),
            "notes": rel.get("body") or "", "url": rel.get("html_url"), "asset": None, "asset_url": None,
            "sums_url": None}
    for a in rel.get("assets", []):
        name = a.get("name", "")
        if name == "SHA256SUMS.txt":
            info["sums_url"] = a.get("browser_download_url")
        elif asset_suffix() in name and name.endswith((".zip", ".tar.gz")):
            info["asset"], info["asset_url"] = name, a.get("browser_download_url")
    return info


def _download(url: str, dest: Path, progress=None):
    import httpx
    with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, connect=10)) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        got = 0
        with open(dest, "wb") as fh:
            for chunk in r.iter_bytes(1 << 20):
                fh.write(chunk)
                got += len(chunk)
                if progress and total:
                    progress(got / total)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _safe_extract(archive: Path, dest: Path):
    """Unpack, refusing any member that would land outside `dest`."""
    dest = dest.resolve()

    def ok(name: str) -> bool:
        target = (dest / name).resolve()
        return target == dest or dest in target.parents

    if archive.name.endswith(".zip"):
        if sys.platform == "darwin":                 # keep the .app's symlinks and permissions
            subprocess.run(["ditto", "-x", "-k", str(archive), str(dest)], check=True)
            return
        with zipfile.ZipFile(archive) as z:
            bad = [n for n in z.namelist() if not ok(n)]
            if bad:
                raise RuntimeError(f"unsafe path in update: {bad[0]}")
            z.extractall(dest)
    else:
        with tarfile.open(archive) as t:
            members = t.getmembers()
            bad = [m.name for m in members if not ok(m.name) or (m.issym() or m.islnk()) and not ok(
                os.path.join(os.path.dirname(m.name), m.linkname))]
            if bad:
                raise RuntimeError(f"unsafe path in update: {bad[0]}")
            t.extractall(dest, members=members)


def _new_exe(root: Path) -> Path:
    """The UltraDive executable inside an unpacked release."""
    names = (["UltraDive.exe", "OpenSkydive.exe", "OpenDive.exe"] if sys.platform == "win32"
             else ["UltraDive", "OpenSkydive", "OpenDive"])  # the names before the renames
    found = [p for p in sorted(root.rglob("*")) if p.name in names and p.is_file()
             and (sys.platform != "darwin" or p.parent.name == "MacOS")]
    for n in names:                                           # prefer the current name
        for p in found:
            if p.name == n:
                return p
    raise RuntimeError("the downloaded update has no UltraDive program in it")


def _new_root(exe: Path) -> Path:
    if sys.platform == "darwin":
        return exe.parent.parent.parent              # …/UltraDive.app/Contents/MacOS/UltraDive
    return exe.parent


def download_and_stage(info: dict, progress=None) -> Path:
    """Fetch, verify and unpack the update next to the install. Returns the new executable."""
    if not frozen():
        raise RuntimeError("not a downloaded build: update the source checkout instead")
    if not info.get("asset_url"):
        raise RuntimeError(f"the latest release has no build for this computer ({asset_suffix()[1:]})")
    if not info.get("sums_url"):
        raise RuntimeError("the latest release has no checksums, so it can't be verified")
    import httpx
    staging = install_dir().parent / STAGING
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    archive = staging / info["asset"]
    _download(info["asset_url"], archive, progress)
    sums = httpx.get(info["sums_url"], follow_redirects=True, timeout=20).text
    want = next((ln.split()[0] for ln in sums.splitlines() if ln.strip().endswith(info["asset"])), None)
    if not want or want.lower() != _sha256(archive):
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError("the download doesn't match the release's checksum; nothing was changed")
    unpacked = staging / "new"
    _safe_extract(archive, unpacked)
    archive.unlink()
    return _new_exe(unpacked)


def restart_into(new_exe: Path):
    """Start the new binary to finish the swap, then the caller should quit."""
    args = [str(new_exe), "--finish-update", str(install_dir()), str(os.getpid())]
    kw = {"start_new_session": True} if os.name != "nt" else {
        "creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def _alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def finish(target: str, pid: str):
    """Run by the new binary: replace `target` with this build once the old app (pid) exits."""
    target_p = Path(target)
    new_root = _new_root(Path(sys.executable).resolve())
    end = time.monotonic() + 60
    while _alive(int(pid)) and time.monotonic() < end:
        time.sleep(0.2)
    backup = target_p.with_name(target_p.name + ".old")
    shutil.rmtree(backup, ignore_errors=True)
    for _ in range(50):                               # Windows may hold files a moment after exit
        try:
            target_p.rename(backup)
            break
        except OSError:
            time.sleep(0.2)
    else:
        return                                        # couldn't move it: leave the old app in place
    try:
        shutil.copytree(new_root, target_p, symlinks=True)
    except Exception:
        shutil.rmtree(target_p, ignore_errors=True)
        backup.rename(target_p)                       # roll back
        raise
    shutil.rmtree(backup, ignore_errors=True)
    if sys.platform == "darwin":
        subprocess.Popen(["open", "-n", str(target_p)])
    else:
        exe = target_p / Path(sys.executable).name
        subprocess.Popen([str(exe)], start_new_session=os.name != "nt", cwd=str(target_p))


def cleanup():
    """Called at app start: remove a finished update's staging folder."""
    if frozen():
        for name in (STAGING, "OpenSkydive.update", "OpenDive.update"):   # also an old version's, by its name
            shutil.rmtree(install_dir().parent / name, ignore_errors=True)


def update_source() -> str:
    """git pull --ff-only in a clean checkout. Returns what happened."""
    root = source_dir()
    if not root:
        raise RuntimeError("not a git checkout")
    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                           capture_output=True, text=True).stdout.strip()
    if dirty:
        raise RuntimeError("you have local changes; commit or stash them, then pull")
    r = subprocess.run(["git", "pull", "--ff-only"], cwd=root, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300])
    return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "up to date"
