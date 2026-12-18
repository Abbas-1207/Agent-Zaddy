"""Entry point for the packaged OpenDive binaries (PyInstaller).

A frozen app has no Python interpreter to run `-m module`, but the app starts its agent
(`-m opendive.cli`) and the pill (`-m opendive.overlay_qt`) as child processes of
sys.executable. This entry handles those, so one binary is the app, the CLI and the pill:

    OpenDive                    the app
    OpenDive -m opendive.cli …  the agent (also: OpenDive cli …)
"""
import multiprocessing
import runpy
import sys


def main():
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--finish-update":     # see opendive/update.py
        from opendive.update import finish
        finish(args[1], args[2])
        return
    if len(args) >= 2 and args[0] == "-m" and args[1].startswith("opendive."):
        sys.argv = [sys.argv[0], *args[2:]]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
        return
    if args and args[0] == "cli":
        sys.argv = [sys.argv[0], *args[1:]]
        from opendive.cli import main as cli
        sys.exit(cli())
    from opendive.app import main as app
    app()


if __name__ == "__main__":
    main()
