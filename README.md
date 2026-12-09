# AI Tools

A Controls Engineer's Claude Code toolkit.

This is a collection of my personal tools. This mainly includes skills and mcp servers for interacting with Rockwell's Logix PLC and their Logix Designer software as this is a big part of my day job.

The tools are collected in a [Claude Code plugin marketplace](https://code.claude.com/docs/en/plugins/host-marketplace) named `zwood16-tools`, so you can add the marketplace once and install whatever you want. The individual projects are also listed below if you need to install them into a different harness or environment.

## Plugins

### Industrial Automation Oriented

| Plugin | Type | What it does | Source |
|---|---|---|---|
| `l5x-tools` | MCP server and viewer | Reads, edits, and creates Studio 5000 projects and components exported as `.L5X` files. It can also draw ladder and structured text routines in the chat window. | [l5x-tools-plugin](https://github.com/zwood16/l5x-tools-plugin) |
| `logix-tag` | MCP server | Reads live tag values from a running Logix PLC over EtherNet/IP. Writes are off by default. | [logix-tag-mcp](https://github.com/zwood16/logix-tag-mcp) |
| `logix-help` | MCP server | Searches the Studio 5000 Logix Designer instruction help. | [logix-help-mcp](https://github.com/zwood16/logix-help-mcp) |
| `logix-designer-sdk` | Skill | Runs Logix Designer SDK scripts: open, create and convert ACD/L5X/L5K projects, read and write tag values, partial import/export, build, and source protection. Windows only. | [plugins/logix-designer-sdk](plugins/logix-designer-sdk) |
| `ignition-docs` | Skill | Searches and reads the Ignition user manual. Supports all versions currently accessible on their website. | [plugins/ignition-docs](plugins/ignition-docs) |

### Miscellaneous

| Plugin | Type | What it does | Source |
|---|---|---|---|
| `python-style` | Skill | My personal Python conventions: uv, ruff with Google-style docstrings, pytest and type hints. | This repository |

### Optional Windows Tools

These tools are not Claude Code plugins and cannot be installed from this marketplace, but they are useful in tandem with the plugins, especially if you are using `l5x-tools`. These are Windows-only tools and meant to run alongside Studio 5000 Logix Designer.

| Tool | What it does |
|---|---|
| [ACD Auto Export](https://github.com/zwood16/acd-auto-export) | Automatically exports `.ACD` projects to `.L5X` with the Logix Designer SDK anytime the `.ACD` file is changed. Useful alongside `l5x-tools` which needs the L5X file format. |
| [Logix Clipboard](https://github.com/zwood16/logix-clipboard) | A background listener that lets you paste plain rung text into Studio 5000. Use it to paste rungs from the `l5x-tools` ladder viewer in a chat window. |

> [!NOTE]
> These projects are not affiliated with Rockwell Automation or Inductive Automation in any way.

## Requirements
- [uv](https://docs.astral.sh/uv/getting-started/installation/) 
   - All of the Python in this marketplace runs through uv, so you do not need to install Python yourself. The MCP servers run with `uvx` and a pinned version so they can easily be updated with the plugin system. The `ignition-docs` script runs with `uv run`. uv downloads a suitable Python version if you don't have one.
   - Install uv before using the plugins or use the linked repos above individually.

## Installation

Add the marketplace once, then install the plugins you want.

**In Claude Code (CLI, Desktop, IDE extensions):**

```
/plugin marketplace add zwood16/ai-plugins
/plugin install l5x-tools@zwood16-tools
```

**Or from a shell:**

```bash
claude plugin marketplace add zwood16/ai-plugins
claude plugin install l5x-tools@zwood16-tools
```

## Update

Auto-update is off by default for third-party marketplaces. Turn it on in `/plugin` > **Marketplaces**, or update by hand:

```
/plugin marketplace update zwood16-tools
```

## Plugin Notes

### l5x-tools

`l5x-tools` contains the [l5x-mcp](https://github.com/zwood16/l5x-mcp) server which uses [py_l5x](https://github.com/zwood16/py_l5x) to parse `.L5X` files exported by Studio 5000 Logix Designer. This helps your coding agent navigate your project, read logic, tags, and then edit either the entire project or export individual components.

Start `claude` in the folder that holds your `.L5X` exports. The server cannot read `.ACD` files directly, so export them to `.L5X` from Studio 5000 first, or use [ACD Auto Export](#optional-windows-tools). See the [l5x-tools-plugin README](https://github.com/zwood16/l5x-tools-plugin) for the configuration options.

`l5x-tools` can render ladder logic in the Claude Code window if prompted. Use the optional [Logix Clipboard](#optional-windows-tools) script to allow directly pasting into the Logix Designer ladder editor.

Otherwise to paste ladder logic into Studio 5000 Logix Designer:
1. Copy a rung from Claude Code. This will give you a plain text version of Rockwell's neutral text format
2. In Studio 5000's ladder editor, double click a rung number. A small text editor will appear at the top of the ladder editor.
3. Use the dropdown to select `neutral text` - this is the format used by the L5X files.
4. Now paste the rung. You should see your rung update.

### logix-tag

> [!NOTE]
> This project is still early in development

The server needs network access to the controller on EtherNet/IP port TCP 44818. Claude asks you for the controller address when it does not know it.

The plugin has three settings, which you set when you install it or later with `claude plugin configure logix-tag@zwood16-tools`:

| Setting | Default | Meaning |
|---|---|---|
| Allowed controller hosts | Any host | Comma-separated hosts the server may connect to. |
| Enable tag writes | Off | Registers the `write_tag` tool. Writes change values in a running machine. **Use with extreme caution** when working with live machinery. Machinery can be dangerous and AI can make mistakes. |
| Write allowlist | None | Comma-separated glob patterns. When set, only matching tags can be written. |

Read [Writing tags](https://github.com/zwood16/logix-tag-mcp#writing-tags) before you turn on writes.

### logix-help

Build the help index once before first use. See the [logix-help-mcp README](https://github.com/zwood16/logix-help-mcp#quick-start).

```bash
uvx logix-help-mcp --build --all
```

If Studio 5000 is not in the default Windows location, set **Studio 5000 folder** when you install the plugin, or later with `claude plugin configure logix-help@zwood16-tools`.


### logix-designer-sdk

The Logix Designer SDK only runs on Windows, alongside an installed Studio 5000 Logix Designer. By default the skill expects Claude Code to run on that same Windows machine. It needs:

- Studio 5000 Logix Designer v31 or later and the Logix Designer SDK (Python) installed. `build()` needs v37 or later; source protection needs SDK 2.0.2 or later.
- [uv](https://docs.astral.sh/uv/getting-started/installation/).

On first use the skill runs `scripts/ldsdk.sh setup`, which creates a uv workspace in `%USERPROFILE%\ldsdk` pinned to Python 3.12 and installs the SDK wheel from `C:\Users\Public\Documents\Studio 5000\Logix Designer SDK\python`. Run setup again after upgrading the SDK. Set `LDSDK_WORKSPACE` or `LDSDK_SDK_DIR` if you want a different workspace or the SDK is installed elsewhere.

> [!IMPORTANT]
> **SDK on another machine or VM?** If you run Claude Code on Linux or macOS and the SDK lives on a Windows machine or VM you can reach over SSH, update the skill before you use it:
>
> 1. On the Windows machine, enable the OpenSSH server with `cmd.exe` as the default shell, set up key authentication, install uv, and run `ldsdk.sh setup` there once.
> 2. Set `LDSDK_HOST` (for example `user@192.168.1.50`) in your environment or in the `env` block of your Claude Code `settings.json`. Set `LDSDK_REMOTE_WORKSPACE` if the remote workspace is not `ldsdk` in that user's home folder.
> 3. Edit the skill's `SKILL.md` to describe your setup: the host, where projects live, and anything Claude should check first, such as whether the VM is running. Copy the skill to `~/.claude/skills/` first (see [Without the Plugin System](#without-the-plugin-system)) so plugin updates do not overwrite your changes.

The skill treats offline operations as safe. It asks before anything that talks to a controller or emulator (going online, download, upload, online tag writes) and before license-based source protection.

## Without the Plugin System

Each skill is a plain [Agent Skill](https://code.claude.com/docs/en/skills) folder. To use one without plugins, copy `plugins/<plugin>/skills/<skill>/` into `~/.claude/skills/` for all projects, or `.claude/skills/` for one project. Copy it again to update.

Each MCP server README shows how to register the server with `claude mcp add` or another MCP client.

## Adding a Plugin

These steps are for maintainers.

1. Create `plugins/<name>/` with `.claude-plugin/plugin.json`. Set `name`, `version` and `description`.
2. Add components in the standard layout:
   - Skills go in `skills/<skill-name>/SKILL.md`, plus any `scripts/`. Refer to bundled files relative to the skill's base directory, not `~/.claude/skills/...`.
   - MCP servers go in `mcpServers` in `plugin.json`, or in `.mcp.json`. Prefer a pinned PyPI release, such as `uvx package@1.2.3`.
   - Commands, agents and hooks go in `commands/`, `agents/` and `hooks/hooks.json`.
3. Add an entry to `.claude-plugin/marketplace.json` with `"source": "./plugins/<name>"`. A plugin in its own repository uses `"source": {"source": "url", "url": "https://github.com/owner/repo.git"}` instead, as `l5x-tools` does. Do not use `"source": "github"`: Claude Code clones those over SSH, which fails on machines without a GitHub SSH key or known host entry.
4. Bump `version` in `plugin.json` on every release. Users only get updates when it changes.
5. Validate and test locally:

   ```bash
   claude plugin validate .
   claude plugin marketplace add ./
   claude plugin install <name>@zwood16-tools
   ```
