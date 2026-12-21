"""Entry point for the packaged UltraDive binaries (PyInstaller).

A frozen app has no Python interpreter to run `-m module`, but the app starts its agent
(`-m ultradive.cli`) and the pill (`-m ultradive.overlay_qt`) as child processes of
sys.executable. This entry handles those, so one binary is the app, the CLI and the pill:

    UltraDive                    the app
    UltraDive -m ultradive.cli …  the agent (also: UltraDive cli …)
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
    if len(args) == 3 and args[0] == "--finish-update":     # see ultradive/update.py
        from ultradive.update import finish
        finish(args[1], args[2])
        return
    if len(args) >= 2 and args[0] == "-m" and args[1].startswith("ultradive."):
        sys.argv = [sys.argv[0], *args[2:]]
        _console_mode(lambda: runpy.run_module(args[1], run_name="__main__", alter_sys=True))
        return
    if args and args[0] == "cli":
        sys.argv = [sys.argv[0], *args[1:]]
        from ultradive.cli import main as cli
        _console_mode(lambda: sys.exit(cli()))
        return
    from ultradive.app import main as app
    app()


if __name__ == "__main__":
    main()
