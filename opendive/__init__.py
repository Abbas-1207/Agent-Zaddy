"""OpenSkydive used to be called OpenDive. This keeps `import opendive` and `python -m opendive.cli`
working: every opendive.X module is loaded from the openskydive package."""
from pathlib import Path as _Path

__path__ = [str(_Path(__file__).resolve().parent.parent / "openskydive")]
from openskydive import __version__  # noqa: E402,F401
