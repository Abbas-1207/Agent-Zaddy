# MCP

[MCP](https://modelcontextprotocol.io) (the Model Context Protocol) is the standard way to give an AI tools. OpenSkydive
works both ways: it can **use** MCP servers, and it **is** an MCP server other agents can use.

## Give OpenSkydive tools

Settings → Advanced → MCP → **MCP servers** → *Edit*, and paste the same `mcpServers` JSON that Claude Desktop or
Cursor use:

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/home/me/Documents"]
    },
    "github": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-github"],
      "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "…" }
    }
  }
}
```

Each server is started at the beginning of a task, and its tools are listed for the agent next to clicking and typing.
The agent calls one with `{"a":"mcp","server":"github","tool":"search_repositories","args":{"query":"…"}}` and reads the
result at its next look. It picks whichever is quicker: an API through MCP, or the screen.

Add `"disabled": true` to switch a server off without deleting it, or run with `--no-mcp` to skip them all.
OpenSkydive supports servers that run on your computer (the `command` kind, over stdio).

A server is a program that runs with your permissions: only add ones you trust.

## Use OpenSkydive from another agent

`openskydive mcp` runs OpenSkydive as an MCP server with two tools:

| Tool | What it does |
|---|---|
| `run_task(task)` | Does the task on your screen and returns the summary |
| `screenshot()` | Returns what's on the screen now, as an image |

**Claude Code:**

```bash
claude mcp add openskydive -- openskydive mcp
```

**Claude Desktop, Cursor and others:**

```json
{ "mcpServers": { "openskydive": { "command": "openskydive", "args": ["mcp"] } } }
```

With the downloaded app, use the app's own path as the command and `["cli", "mcp"]` as the arguments.
Settings → Advanced → MCP → *Copy command* gives you the exact line for your computer.

The tasks it runs use the model and settings from your OpenSkydive settings, with the pill and the usual
[safety checks](safety.md).
