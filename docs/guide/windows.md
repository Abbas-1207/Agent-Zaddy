# Windows (Beta)

Some answers are better seen than said: a table of prices, a chart, a summary you want to keep on screen. With
**Windows** on (Settings → Beta, or `--windows`), OpenSkydive can open a window of its own and fill it using Python.

![A window made by OpenSkydive: a table of the four largest planets](../app-window.png)

The windows have the app's frame, icon, background and fonts, and follow your Light or Dark theme. What goes inside is
up to the agent. It writes an action like this:

```json
{"a": "window",
 "id": "planets",
 "title": "Four largest planets",
 "python": "win.table([['Jupiter', '139,820 km'], ['Saturn', '116,460 km']],
                      headers=['Planet', 'Diameter'])"}
```

The code gets a `win` object:

| Call | Shows |
|---|---|
| `win.markdown(text)` | Markdown, with clickable links |
| `win.text(text)` | Plain text |
| `win.table(rows, headers=[…])` | A table |
| `win.image(src)` | An image file, a PIL image, or a matplotlib figure |
| `win.html(html)` | Qt rich text |
| `win.add(widget)` | Any PySide6 widget (`win.layout` is the layout they go in) |
| `win.resize(w, h)` | Resizes the window |

`Qt`, `QtWidgets`, `QtGui` and `QtCore` are already imported, so the agent can build anything Qt can.

Each window runs in its own process, so a mistake can't take OpenSkydive down. If the code fails, the error goes back
to the agent so it can fix it. Opening a window with the same `id` replaces the old one. Windows stay open after the
task until you close them.

## Safety

Code that only draws runs straight away. Code that could change files, run programs or go online (`subprocess`,
`os.remove`, `open(…, "w")`, `requests`, `socket`, `eval`, …) goes through the same countdown and second-opinion
check as Send or Delete. You can cancel it with Esc. See [Safety](safety.md).
