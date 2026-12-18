"""Entry point for the packaged OpenSkydive binaries (PyInstaller).

A frozen app has no Python interpreter to run `-m module`, but the app starts its agent
(`-m openskydive.cli`) and the pill (`-m openskydive.overlay_qt`) as child processes of
sys.executable. This entry handles those, so one binary is the app, the CLI and the pill:

    OpenSkydive                    the app
    OpenSkydive -m openskydive.cli …  the agent (also: OpenSkydive cli …)
"""
import multiprocessing
import runpy
import sys


def _console_mode(run):
    """In the CLI or pill, an error should print and exit, not open a dialog that waits for a click."""
    try:
        run()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        try:
            traceback.print_exc()
        except Exception:
            pass
        sys.exit(1)


def main():
    multiprocessing.freeze_support()
    args = sys.argv[1:]
    for s in (sys.stdout, sys.stderr):           # a legacy console code page must not crash a print
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(args) == 3 and args[0] == "--finish-update":     # see openskydive/update.py
        from openskydive.update import finish
        finish(args[1], args[2])
        return
    if len(args) >= 2 and args[0] == "-m" and args[1].startswith("openskydive."):
        sys.argv = [sys.argv[0], *args[2:]]
        _console_mode(lambda: runpy.run_module(args[1], run_name="__main__", alter_sys=True))
        return
    if args and args[0] == "cli":
        sys.argv = [sys.argv[0], *args[1:]]
        from openskydive.cli import main as cli
        _console_mode(lambda: sys.exit(cli()))
        return
    from openskydive.app import main as app
    app()


if __name__ == "__main__":
    main()
