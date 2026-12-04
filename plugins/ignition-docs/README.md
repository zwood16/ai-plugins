# Ignition Docs

`ignition-docs` is a Claude Code skill that searches and reads the official [Inductive Automation Ignition user manual](https://www.docs.inductiveautomation.com/). Claude uses it to look up documented syntax, parameters and scope instead of recalling them from memory.

The manual is published in [llms.txt](https://llmstxt.org/) form. Each version has an index of every page in `llms.txt`, the complete text in one file, `llms-full.txt`, and the source Markdown of every page at `<page-url>.md`. The skill caches the index and the full text locally, searches them, and fetches pages live. It runs no server.

The skill supports the versions that the site's root `llms.txt` lists. Today these are 8.3, which is the default, 8.1, the 2027 beta and `deprecated`.

## Install

Install the plugin from this marketplace. See the [marketplace README](../../README.md#installation).

```
/plugin install ignition-docs@zwood16-tools
```

To use the skill without the plugin system, copy `skills/ignition-docs/` into `~/.claude/skills/`.

The skill needs [uv](https://docs.astral.sh/uv/getting-started/installation/). The script declares its Python version in inline metadata, so `uv run` uses or downloads Python 3.11 or later. The script uses only the standard library.

## Usage

Claude runs these commands itself, but they also work by hand. Set `IG` to the script in the skill folder:

```bash
IG=skills/ignition-docs/scripts/igdocs.py
uv run $IG search toDataset                      # ranked search, BM25 with title and path boosts
uv run $IG grep 'getColumnAsList' -n 5           # regex over the full text, grouped by page
uv run $IG get system.dataset.toDataset          # read a page by path, URL or exact title
uv run $IG get <path> --toc                      # headings only
uv run $IG get <path> --section Parameters       # one section
uv run $IG ls appendix/scripting-functions/system-dataset   # browse a section
uv run $IG -v 8.1 search "tag history"           # another version
uv run $IG versions                              # available and cached versions
uv run $IG update --all                          # force a new download
```

`-v VER` works before or after the subcommand. The default version comes from `$IGDOCS_VERSION`, otherwise 8.3.

Pages are identified by their path relative to the version, for example `platform/scripting/python-scripting/variables-datatypes-and-objects/datasets`. `get` rewrites links in its output to this form, so they can be passed straight back to `get`.

If a page isn't found, `get` suggests the closest matches. If the site is unreachable, or with `--offline`, `get` uses the cached full text.

| Exit code | Meaning |
|---|---|
| `0` | OK |
| `1` | Not found |
| `2` | Ambiguous, or a usage error |
| `3` | Network down and no cache |

## Cache

`${XDG_CACHE_HOME:-~/.cache}/ignition-docs/<version>/` holds `llms.txt`, `llms-full.txt` and a search index built from them. `llms-full.txt` is about 8 MB per version. Each version is downloaded on first use and refreshed when it is older than 7 days. Set `IGDOCS_MAX_AGE_DAYS` to change the age. If a refresh fails, the skill uses the old copy.

## Development

Run these from this folder. The unit tests need no network.

```bash
uv run --no-project --with pytest pytest -q tests
uvx ruff check tests skills
uvx ruff format tests skills
```

## License

MIT. The Ignition documentation belongs to Inductive Automation. The skill fetches it from their site at runtime and does not redistribute it.
