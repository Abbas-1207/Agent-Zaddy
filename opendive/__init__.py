"""UltraDive used to be called OpenDive (then OpenSkydive). This keeps `import opendive` and `python -m opendive.cli`
working: every opendive.X module is loaded from the ultradive package."""
from pathlib import Path as _Path

__path__ = [str(_Path(__file__).resolve().parent.parent / "ultradive")]
from ultradive import __version__  # noqa: E402,F401
