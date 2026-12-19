"""Plugins: give the agent new actions with a small Python file.

Put a file in the plugins folder (~/.openskydive/plugins, or Settings → Plugins → Open folder):

    # weather.py
    NAME = "Weather"
    DESCRIPTION = "Look up the weather for a city."

    from openskydive.plugins import action

    @action("weather", example='{"a":"weather","city":"Paris"}', help="current weather for a city")
    def weather(args, ctx):
        import urllib.request
        city = args.get("city", "")
        with urllib.request.urlopen(f"https://wttr.in/{city}?format=3", timeout=10) as r:
            return r.read().decode()

    RULES = "Use weather instead of opening a weather website."      # optional, added to the prompt

The action's return value (text) goes back to the model the next time it looks.
`ctx` has `log(text)`, `say(text)` (shows on the pill) and `progress(value, text)`.

Plugins are off until you switch them on in Settings: a plugin is ordinary Python and runs
with your permissions, so only turn on ones you trust. NAME and DESCRIPTION are read without
running the file, so listing plugins is safe.

Installed packages can also offer plugins through the "openskydive.plugins" entry-point group.
"""
from __future__ import annotations

import ast
import importlib.util
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import config

RESERVED = {"click", "double_click", "right_click", "move", "drag", "scroll", "point", "type", "key", "hotkey",
            "wait", "look", "say", "ask", "done", "remember", "open", "later", "schedule", "progress", "heard",
            "launch", "navigate", "clear", "mcp", "window", "camera"}
MAX_RESULT = 2000

_registering: list = []          # actions declared while a plugin module is being imported


@dataclass
class Action:
    name: str
    fn: Callable
    example: str = ""
    help: str = ""
    plugin: str = ""


@dataclass
class Plugin:
    id: str                       # file stem or entry-point name
    name: str
    description: str = ""
    path: str = ""
    enabled: bool = False
    actions: list[Action] = field(default_factory=list)
    rules: str = ""
    error: str = ""


def action(name: str, example: str = "", help: str = ""):
    """Decorator: register fn(args: dict, ctx) -> str | None as the action {"a": name, ...}."""
    def deco(fn):
        _registering.append(Action(name=name, fn=fn, example=example, help=help))
        return fn
    return deco


def folder() -> Path:
    d = config.home() / "plugins"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _meta(path: Path) -> tuple[str, str]:
    """NAME and DESCRIPTION from a plugin file, without running it."""
    name, desc = path.stem.replace("_", " ").title(), ""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return name, "(can't be read)"
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            key = node.targets[0].id
            if key in ("NAME", "DESCRIPTION") and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                if key == "NAME":
                    name = node.value.value
                else:
                    desc = node.value.value
    if not desc:
        desc = (ast.get_docstring(tree) or "").strip().splitlines()[0:1]
        desc = desc[0] if desc else ""
    return name, desc


def enabled_ids() -> dict:
    return dict(config.load().get("plugins") or {})


def set_enabled(pid: str, on: bool):
    config.update(plugins={pid: bool(on)})


def discover() -> list[Plugin]:
    """Every plugin found, enabled or not. Nothing is run."""
    on = enabled_ids()
    out = []
    for p in sorted(folder().glob("*.py")):
        if p.name.startswith("_"):
            continue
        name, desc = _meta(p)
        out.append(Plugin(id=p.stem, name=name, description=desc, path=str(p), enabled=bool(on.get(p.stem))))
    try:
        from importlib.metadata import entry_points
        for ep in entry_points(group="openskydive.plugins"):
            out.append(Plugin(id=f"pkg:{ep.name}", name=ep.name, description=f"from the {ep.value} package",
                              path=ep.value, enabled=bool(on.get(f"pkg:{ep.name}"))))
    except Exception:
        pass
    return out


def _import(p: Plugin):
    global _registering
    _registering = []
    if p.id.startswith("pkg:"):
        from importlib.metadata import entry_points
        ep = next(e for e in entry_points(group="openskydive.plugins") if f"pkg:{e.name}" == p.id)
        mod = ep.load()
        import inspect
        mod = mod if inspect.ismodule(mod) else sys.modules.get(getattr(mod, "__module__", ""), mod)
    else:
        spec = importlib.util.spec_from_file_location(f"openskydive_plugin_{p.id}", p.path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    p.name = str(getattr(mod, "NAME", p.name))
    p.description = str(getattr(mod, "DESCRIPTION", p.description))
    p.rules = str(getattr(mod, "RULES", "") or "")
    acts, _registering = _registering, []
    for a in acts:
        a.plugin = p.name
    p.actions = acts


def load(only_enabled: bool = True) -> list[Plugin]:
    """Import the enabled plugins. A plugin that fails to load is reported, not fatal."""
    out = []
    for p in discover():
        if only_enabled and not p.enabled:
            continue
        try:
            _import(p)
        except Exception as e:
            p.error = f"{type(e).__name__}: {e}"
        out.append(p)
    return out


class Registry:
    """The actions from loaded plugins, for the agent."""

    def __init__(self, plugins: list[Plugin]):
        self.plugins = plugins
        self.actions: dict[str, Action] = {}
        self.skipped: list[str] = []
        for p in plugins:
            for a in p.actions:
                if a.name in RESERVED or a.name in self.actions:
                    self.skipped.append(f"{p.name}: action '{a.name}' clashes with a built-in or another plugin")
                    continue
                self.actions[a.name] = a

    def __bool__(self):
        return bool(self.actions)

    def prompt_actions(self) -> str:
        out = ""
        for a in self.actions.values():
            ex = a.example or '{"a":"%s"}' % a.name
            out += f"{ex:<48} {a.help or a.name}  (plugin: {a.plugin})\n"
        return out

    def prompt_rules(self) -> str:
        return "".join(f"\n- {p.rules.strip()}" for p in self.plugins if p.rules.strip() and not p.error)

    def run(self, args: dict, ctx) -> str:
        a = self.actions[args.get("a")]
        try:
            r = a.fn(dict(args), ctx)
        except Exception as e:
            tb = traceback.format_exc(limit=2).strip().splitlines()[-1]
            return f"{a.name} failed: {tb or e}"
        text = "" if r is None else str(r)
        if len(text) > MAX_RESULT:
            text = text[:MAX_RESULT] + "… (cut)"
        return f"{a.name} → {text}" if text else f"{a.name} done"


TEMPLATE = '''"""Example plugin: rename this file and change it (see openskydive/plugins.py for the details)."""
NAME = "Dice"
DESCRIPTION = "Roll dice, as an example of a plugin action."

import random

from openskydive.plugins import action


@action("roll", example='{"a":"roll","sides":6}', help="roll a die and get the number")
def roll(args, ctx):
    sides = max(2, int(args.get("sides", 6)))
    n = random.randint(1, sides)
    ctx.say(f"Rolled a {n}")
    return str(n)
'''


def write_example() -> Path:
    p = folder() / "example_dice.py"
    if not p.exists():
        p.write_text(TEMPLATE, encoding="utf-8")
    return p
