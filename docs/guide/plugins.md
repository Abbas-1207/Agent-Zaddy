# Plugins

A plugin gives the agent a new action: look something up, call an API, or drive an app through its own command line.
It's one Python file in `~/.openskydive/plugins/` (Settings → Advanced → Plugins → *Open folder*; *Add example* writes
a dice roller).

```python
NAME = "Weather"
DESCRIPTION = "Look up the weather for a city."

from openskydive.plugins import action

@action("weather", example='{"a":"weather","city":"Paris"}', help="current weather for a city")
def weather(args, ctx):
    import urllib.request
    with urllib.request.urlopen(f"https://wttr.in/{args.get('city', '')}?format=3", timeout=10) as r:
        return r.read().decode()             # goes back to the model at its next look

RULES = "Use weather instead of opening a weather website."      # optional, added to the prompt
```

- `args` is the action the model wrote, as a dict.
- `ctx.say(text)` shows text on the pill; `ctx.progress(value, text)` shows a progress bar (0 to 1).
- Whatever the function returns goes back to the model.

Plugins are **off until you switch each one on** in Settings, because a plugin runs with your permissions. OpenSkydive
reads their names and descriptions without running them. Packages can offer plugins through the `openskydive.plugins`
entry-point group. `--no-plugins` skips them all for one run.

Action names already used by OpenSkydive (`click`, `type`, `mcp`, `window`, `camera`, …) can't be taken by a plugin.

For tools that already exist as MCP servers, [MCP](mcp.md) is usually easier than writing a plugin.
