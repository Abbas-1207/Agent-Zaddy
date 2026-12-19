"""Build the OpenSkydive binary for this OS with PyInstaller, and pack it for a GitHub release.

    python packaging/build.py            # -> dist/OpenSkydive-<version>-<os>-<arch>.(zip|tar.gz)

One binary is the app, the agent CLI and the pill (see packaging/entry.py). Voice (faster-whisper)
is included; the Claude Code backend still needs the `claude` CLI on PATH.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "OpenSkydive"


def icon_png(out: Path) -> Path:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from openskydive.app import app_icon
    app_icon().pixmap(256, 256).save(str(out))
    return out


def main():
    from openskydive import __version__ as version
    osname = {"linux": "linux", "win32": "windows", "darwin": "macos"}[sys.platform]
    arch = {"x86_64": "x64", "amd64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower())
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    icon = icon_png(build / "openskydive.png")
    sep = os.pathsep
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--name", NAME,
           "--icon", str(icon), "--windowed", "--onedir",
           "--distpath", str(ROOT / "dist"), "--workpath", str(build / "pyi"), "--specpath", str(build),
           "--collect-submodules", "openskydive", "--collect-data", "openskydive",
           "--collect-submodules", "pynput",
           "--exclude-module", "playwright", "--exclude-module", "pytest",
           "--add-data", f"{icon}{sep}openskydive/assets"]
    for pkg in ("faster_whisper", "ctranslate2", "_sounddevice_data", "piper_tts", "onnxruntime",
                "kokoro_onnx", "espeakng_loader", "phonemizer", "cv2"):
        try:
            __import__(pkg)
            cmd += ["--collect-all", pkg]
        except Exception:
            pass
    if sys.platform == "darwin":
        cmd += ["--osx-bundle-identifier", "io.github.reallyfloppypenguin.openskydive"]
    cmd.append(str(ROOT / "packaging" / "entry.py"))
    subprocess.run(cmd, check=True, cwd=ROOT)

    dist = ROOT / "dist"
    stem = f"{NAME}-{version}-{osname}-{arch}"
    # OpenSkydive was called OpenDive. Installs from before the rename look for an "OpenDive" program in
    # the update and start it by that name, so the archive (not the installers) carries a copy named so.
    if sys.platform == "darwin":
        exe = dist / f"{NAME}.app" / "Contents" / "MacOS" / NAME
    else:
        exe = dist / NAME / (NAME + (".exe" if sys.platform == "win32" else ""))
    compat = exe.with_name("OpenDive" + exe.suffix)
    shutil.copy2(exe, compat)
    if sys.platform == "darwin":
        # macOS ends an app that opens the microphone or camera without saying why in Info.plist.
        import plistlib
        app = dist / f"{NAME}.app"
        info = app / "Contents" / "Info.plist"
        with open(info, "rb") as fh:
            pl = plistlib.load(fh)
        pl["NSMicrophoneUsageDescription"] = "OpenSkydive listens when you talk to it. Audio stays on this Mac."
        pl["NSCameraUsageDescription"] = "OpenSkydive looks through the camera when you ask it to (Beta: Camera)."
        pl["NSAppleEventsUsageDescription"] = "OpenSkydive controls apps for you when you ask it to."
        with open(info, "wb") as fh:
            plistlib.dump(pl, fh)
        subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)   # re-seal, ad hoc
    if sys.platform == "darwin":
        out = dist / f"{stem}.zip"     # ditto keeps the .app's symlinks and permissions
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(dist / f"{NAME}.app"), str(out)], check=True)
    elif sys.platform == "win32":
        out = Path(shutil.make_archive(str(dist / stem), "zip", dist, NAME))
    else:
        out = dist / f"{stem}.tar.gz"
        with tarfile.open(out, "w:gz") as tar:
            tar.add(dist / NAME, arcname=stem)
    compat.unlink()
    print(out)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as fh:
            fh.write(f"asset={out}\n")


if __name__ == "__main__":
    main()
