---
name: ignition-docs
description: Search and read the official Inductive Automation Ignition user manual (8.1, 8.3, 2027 beta) — scripting functions (system.*), expression functions, Perspective/Vision components and properties, tags, alarming, historian, gateway config, modules, upgrade guides. Use whenever a question or code task involves Ignition SCADA (Jython scripts, expressions, Perspective views, Vision windows, tag/UDT config, gateway settings) and you need the documented syntax, parameters, scope, or behavior instead of recalling it from memory.
---

# Ignition Docs

Inductive Automation publishes the whole manual in LLM-friendly form (llmstxt.org): one index per
version, the full text as a single Markdown file, and each page's source Markdown at `<page-url>.md`.
`scripts/igdocs.py` caches the index and full text locally and searches them. Pages are fetched live.

`scripts/igdocs.py` is relative to this skill's base directory. Run it with `uv run` if available. Fallback to `python3` but notifiy the user that uv is the prefered method of using this SKILL. uv reads the script's inline metadata and supplies Python 3.11 or later. The script uses only the standard library.

```bash
IG=<skill base directory>/scripts/igdocs.py
uv run $IG search toDataset                      # ranked search (BM25 over full text, title-boosted)
uv run $IG grep 'getColumnAsList' -n 5           # regex over the full text, grouped by page
uv run $IG get system.dataset.toDataset          # read a page (path, URL or exact title)
uv run $IG get <path> --toc                      # headings only, for long pages
uv run $IG get <path> --section Parameters       # one section
uv run $IG ls appendix/scripting-functions/system-dataset   # browse a section
uv run $IG ls                                    # top-level sections + page counts
uv run $IG -v 8.1 search "tag history"           # other version (default 8.3, or $IGDOCS_VERSION)
uv run $IG versions | update [--all]             # cache status / force refresh
```

## Workflow
1. **Pick the version.** Use the version the project targets. Look for clues such as the gateway
   version, project files, or what the user said. 8.1 and 8.3 differ in places; when it matters,
   compare the same page in both with `-v`. If the version matters and you can't tell, ask. Otherwise default to 8.3 and say so.
2. **Find the page.** `search` with the function or concept name. For an exact identifier or phrase
   anywhere in the manual, use `grep`. To enumerate a family (all `system.tag.*` or all Perspective
   components), use `ls <prefix>`.
3. **Read it.** `get <path>`. Links in the output are already rewritten to paths you can pass back
   to `get`. On long pages, use `--toc` first and then `--section`.
4. **Cite.** When you answer from the docs, give the human URL (`get` prints it) and the version.

## Useful path prefixes (8.x)
- `appendix/scripting-functions/system-<pkg>/system-<pkg>-<func>`: `system.*` reference
  (syntax, parameters, returns, **scope**: Gateway / Vision Client / Perspective Session)
- `appendix/expression-functions/<category>/<func>`: expression language
- `appendix/components/perspective-components/...`, `appendix/components/vision-components/...`
- `platform/scripting/...`: scripting concepts and Python/Jython guides
- `platform/tags/...`, `platform/alarming/...`, `ignition-modules/...`, `getting-started/...`

## Notes
- Only state documented specs (parameters, types, scope, defaults) after reading the page. If the
  docs don't cover something, say so rather than guessing.
- `get` uses the live page. With `--offline`, or when the network is down, it falls back to the
  cached full text (refreshed weekly).
- The raw Markdown contains some Docusaurus/MDX tags (`<IUCard>` = Inductive University video,
  `<DocCardList />` = child-page list, `:::note`/`:::caution` admonitions). Read past them.
- Prefer this tool over WebFetch: WebFetch summarizes pages and can drop parameter details.
- Exit codes: 1 = not found, 2 = ambiguous title (candidates listed), 3 = network down with no cache.
