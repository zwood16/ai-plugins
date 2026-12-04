"""Tests for the pure functions of scripts/igdocs.py (no network)."""

import importlib.util
import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPT = PLUGIN / "skills" / "ignition-docs" / "scripts" / "igdocs.py"
spec = importlib.util.spec_from_file_location("igdocs", SCRIPT)
assert spec and spec.loader
igdocs = importlib.util.module_from_spec(spec)
sys.modules["igdocs"] = igdocs
spec.loader.exec_module(igdocs)

BASE = "https://www.docs.inductiveautomation.com/docs/8.3/"

INDEX = f"""# Ignition User Manual

## Table of Contents

- [Welcome]({BASE}intro.md): Intro text
- [system.dataset.toDataset]({BASE}appendix/fn/system-dataset-toDataset.md): Convert it.
- [Alarming]({BASE}platform/alarming.md)
- [Foo [bar]]({BASE}platform/foo/foo.md): Foo page
"""

FULL = """# Ignition User Manual

> by Inductive Automation

## Welcome

hello

---

## system.dataset.toDataset

### Syntax

```
---
not a separator
```

---

## Alarming

---

## Foo [bar]

text
"""

PATHS = [
    "intro",
    "platform/alarming",
    "platform/foo",
    "platform/dir/page",
    "a/b/c/unique-name",
    "x/dup",
    "y/dup",
]
BY_NAME = igdocs.build_by_name(PATHS)


def resolve(target: str, current: str = "platform/dir/page") -> str | None:
    return igdocs.resolve_link(target, current, set(PATHS), BY_NAME)


def test_parse_index() -> None:
    entries = igdocs.parse_index(INDEX)
    assert [e.path for e in entries] == [
        "intro",
        "appendix/fn/system-dataset-toDataset",
        "platform/alarming",
        "platform/foo/foo",
    ]
    assert entries[1].title == "system.dataset.toDataset"
    assert entries[1].summary == "Convert it."
    assert entries[2].summary == ""
    assert entries[3].title == "Foo [bar]"
    assert entries[0].url == BASE + "intro.md"


def test_parse_versions() -> None:
    text = (
        "- [2027.02 Beta index](https://x.test/docs/2027/llms.txt): all\n"
        "- [8.3 full text](https://x.test/docs/8.3/llms-full.txt): all\n"
        "- [8.3 index](https://x.test/docs/8.3/llms.txt): all\n"
    )
    assert igdocs.parse_versions(text) == [("2027", "2027.02 Beta"), ("8.3", "8.3")]


def test_split_full_and_alignment() -> None:
    lines = FULL.split("\n")
    spans = igdocs.split_full(lines)
    assert len(spans) == 4
    assert [lines[s][3:] for s, _ in spans] == [
        "Welcome",
        "system.dataset.toDataset",
        "Alarming",
        "Foo [bar]",
    ]
    # the separator and blank line are not part of the previous page
    assert "---" not in lines[spans[0][0] : spans[0][1]]
    entries = igdocs.parse_index(INDEX)
    aligned = igdocs.align_pages(entries, lines, spans)
    assert aligned == spans
    full = igdocs.FullText(lines, aligned, Path("x"))
    assert igdocs.page_lines(full, 0) == ["", "hello"]


def test_alignment_title_fallback(capsys) -> None:
    lines = FULL.split("\n")
    spans = igdocs.split_full(lines)[:3]  # drop one page: counts differ
    entries = igdocs.parse_index(INDEX)
    aligned = igdocs.align_pages(entries, lines, spans)
    assert aligned[:3] == spans
    assert aligned[3] is None
    assert "matching by title" in capsys.readouterr().err


def test_resolve_exact_and_normalise() -> None:
    assert resolve("platform/alarming.md") == "platform/alarming"  # b
    assert resolve("/platform/alarming.md") == "platform/alarming"
    assert resolve("platform\\alarming.md") == "platform/alarming"


def test_resolve_relative() -> None:
    assert resolve("../alarming.md") == "platform/alarming"  # dir-relative
    assert resolve("./page.md") == "platform/dir/page"
    assert resolve("../../../intro.md") == "intro"  # falls back to stripped


def test_resolve_collapse_duplicate() -> None:
    assert resolve("platform/foo/foo.md") == "platform/foo"  # c


def test_resolve_unique_last_segment() -> None:
    assert resolve("elsewhere/unique-name.md") == "a/b/c/unique-name"  # d
    assert resolve("elsewhere/dup.md") is None  # ambiguous
    assert resolve("elsewhere/alarming/alarming.md") == "platform/alarming"


def test_resolve_unresolved() -> None:
    assert resolve("versioned_docs/version-deprecated/nope/nope.md") is None  # e


def test_rewrite_links() -> None:
    lines = [
        "See [a](../alarming.md#frag) and [b](https://example.com/x.md) ok.",
        "![img](pic.png) [c](missing/missing.md) [d](#top) [e](platform/foo/foo.md)",
        "```",
        "[f](platform/alarming.md)",
        "```",
    ]
    out = igdocs.rewrite_links(lines, "platform/dir/page", set(PATHS), BY_NAME)
    assert out[0] == (
        "See [a](platform/alarming#frag) and [b](https://example.com/x.md) ok."
    )
    assert out[1] == (
        "![img](pic.png) [c](missing/missing.md) [d](#top) [e](platform/foo)"
    )
    assert out[3] == "[f](platform/alarming.md)"


def test_tokenize() -> None:
    toks = igdocs.tokenize("system.dataset.toDataset")
    assert toks[0] == "system.dataset.todataset"
    assert {"system", "dataset", "todataset"} <= set(toks)
    assert igdocs.tokenize("Tag-History, Datasets!") == ["tag", "history", "dataset"]
    assert igdocs.tokenize("toDataset") == ["todataset"]
    assert "hello.world" not in igdocs.tokenize("end. Next")


def test_front_matter() -> None:
    raw = '---\ntitle: "My Page"\ndescription: Some text\n---\n\n# Body\n'
    meta, body = igdocs.strip_front_matter(raw)
    assert meta == {"title": "My Page", "description": "Some text"}
    assert body == "# Body\n"
    assert igdocs.strip_front_matter("# No front matter") == ({}, "# No front matter")


DOC = [
    "# Title",
    "intro",
    "## Syntax",
    "### Parameters",
    "p text",
    "```",
    "# not a heading",
    "```",
    "### Returns",
    "r text",
    "## Examples",
    "e text",
]


def test_toc() -> None:
    assert igdocs.extract_toc(DOC) == [
        "# Title",
        "  ## Syntax",
        "    ### Parameters",
        "    ### Returns",
        "  ## Examples",
    ]


def test_section() -> None:
    assert igdocs.extract_section(DOC, "parameters") == [
        "### Parameters",
        "p text",
        "```",
        "# not a heading",
        "```",
    ]
    assert igdocs.extract_section(DOC, "Syntax") == DOC[2:10]
    assert igdocs.extract_section(DOC, "Examples") == ["## Examples", "e text"]
    assert igdocs.extract_section(DOC, "missing") is None


def test_undemote() -> None:
    assert igdocs.undemote_headings(["## T", "### A", "```", "### x", "```"]) == [
        "## T",
        "## A",
        "```",
        "### x",
        "```",
    ]
