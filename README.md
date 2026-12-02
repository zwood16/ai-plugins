# zwood-tools

A [Claude Code plugin marketplace](https://code.claude.com/docs/en/plugins/host-marketplace) with skills and MCP servers for industrial automation work (Studio 5000, Ignition) and general development. Install only the plugins you want.

| Plugin | Type | What it does |
|---|---|---|
| `ignition-docs` | Skill | Search and read the official Ignition SCADA user manual (8.1, 8.3, 2027 beta). Needs Python 3.11+. |
| `python-style` | Skill | Python conventions: uv, ruff with Google-style docstrings, pytest, type hints. |
| `logix-help` | MCP server | [logix-help-mcp](https://github.com/zwood16/logix-help-mcp): Studio 5000 Logix Designer instruction help. Needs [uv](https://docs.astral.sh/uv/). |

## Install

Add the marketplace once, then install the plugins you want:

```
/plugin marketplace add zwood16/claude-plugins
/plugin install ignition-docs@zwood-tools
```

From a shell:

```bash
claude plugin marketplace add zwood16/claude-plugins
claude plugin install ignition-docs@zwood-tools
```

This works in the Claude Code CLI, the VS Code extension (`/plugins`) and the Claude Desktop Code tab (**+** > **Add plugins**). Plugin skills are namespaced, e.g. `ignition-docs:ignition-docs`.

## Update

Auto-update is off by default for third-party marketplaces. Either turn it on in `/plugin` > **Marketplaces**, or update by hand:

```
/plugin marketplace update zwood-tools
```

## Without the plugin system

Each skill is a plain [Agent Skill](https://code.claude.com/docs/en/skills) folder. To use one without plugins, copy `plugins/<plugin>/skills/<skill>/` into `~/.claude/skills/` (all projects) or `.claude/skills/` (one project). You'll need to copy it again to update.

## Plugin notes

### logix-help

Build the help index once before first use (see the [logix-help-mcp README](https://github.com/zwood16/logix-help-mcp#quick-start)):

```bash
uvx logix-help-mcp --build --all
```

If Studio 5000 is not in the default Windows location, set **Studio 5000 folder** when you install the plugin (or later with `claude plugin configure logix-help@zwood-tools`).

## Adding a plugin (maintainers)

1. Create `plugins/<name>/` with `.claude-plugin/plugin.json` (`name`, `version`, `description`).
2. Add components in the standard layout:
   - Skills: `skills/<skill-name>/SKILL.md` (plus any `scripts/`). Refer to bundled files relative to the skill's base directory, not `~/.claude/skills/...`.
   - MCP servers: `mcpServers` in `plugin.json` (or `.mcp.json`). Prefer a pinned PyPI release (`uvx package@1.2.3`).
   - Commands, agents, hooks: `commands/`, `agents/`, `hooks/hooks.json`.
3. Add an entry to `.claude-plugin/marketplace.json` with `"source": "./plugins/<name>"`. A plugin in its own repo can be listed with `"source": {"source": "github", "repo": "owner/repo"}` instead.
4. Bump `version` in `plugin.json` on every release. Users only get updates when it changes.
5. Validate and test locally:

   ```bash
   claude plugin validate .
   claude plugin marketplace add ./
   claude plugin install <name>@zwood-tools
   ```
