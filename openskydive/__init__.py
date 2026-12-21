"""UltraDive used to be called OpenSkydive. This keeps `import openskydive` (old plugins) and
`python -m openskydive.cli` working: every openskydive.X module is loaded from the ultradive package."""
from pathlib import Path as _Path

__path__ = [str(_Path(__file__).resolve().parent.parent / "ultradive")]
from ultradive import __version__  # noqa: E402,F401
