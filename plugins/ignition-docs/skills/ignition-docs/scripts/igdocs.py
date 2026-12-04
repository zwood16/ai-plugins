#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Search and read the Inductive Automation Ignition user manual from the CLI.

The tool downloads the manual's ``llms.txt`` (page index) and ``llms-full.txt``
(all page text) for one Ignition version, caches them under
``${XDG_CACHE_HOME:-~/.cache}/ignition-docs/<VER>/``, and offers compact plain
text subcommands meant to be read by an LLM:

* ``search``   BM25 full-text search with title and path boosts.
* ``grep``     regular expression search over the full text.
* ``get``      print one page (live Markdown, or the cached copy offline).
* ``ls``       list pages by path prefix.
* ``update``   force a re-download.
* ``versions`` list the available and cached versions.

Exit codes: 0 ok, 1 not found / no results, 2 ambiguous or usage error,
3 network failure with no cache.

Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import gzip
import math
import os
import pickle
import posixpath
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from array import array
from collections import Counter, defaultdict, deque
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote

ROOT_URL = "https://www.docs.inductiveautomation.com"
USER_AGENT = "ignition-docs-skill/1.0"
HTTP_TIMEOUT = 60
DEFAULT_VERSION = "8.3"
DEFAULT_MAX_AGE_DAYS = 7.0
INDEX_FORMAT = 2

EXIT_OK = 0
EXIT_NOT_FOUND = 1
EXIT_USAGE = 2
EXIT_NETWORK = 3

INDEX_LINE_RE = re.compile(
    r"^- \[(?P<title>.*?)\]\((?P<url>https?://[^\s)]+)\)(?::[ ]?(?P<summary>.*))?$"
)
URL_PREFIX_RE = re.compile(r"^https?://[^/]+/docs/(?P<ver>[^/]+)/")
VERSION_LINE_RE = re.compile(
    r"^- \[(?P<label>.+?) index\]\((?P<url>\S*?/docs/(?P<ver>[^/]+)/llms\.txt)\)"
)
VERSION_OK_RE = re.compile(r"^[A-Za-z0-9._-]+$")
DOTTED_RE = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+")
WORD_RE = re.compile(r"[A-Za-z0-9]+")
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
LINK_RE = re.compile(
    r'(?<!!)\[(?P<text>[^\]]*)\]\((?P<target>[^)\s]+)(?P<title>\s+"[^"]*")?\)'
)
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
FRONT_MATTER_RE = re.compile(r"\A﻿?---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


class FetchError(Exception):
    """Raised when a download fails or no cached copy is available."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Create the error.

        Args:
            message: Human readable description.
            status: HTTP status code, if the failure was an HTTP error.
        """
        super().__init__(message)
        self.status = status


class UsageError(Exception):
    """Raised for invalid user input that should exit with code 2."""


@dataclass
class Entry:
    """One page of the manual as listed in ``llms.txt``.

    Attributes:
        title: Page title.
        path: Version-relative path without ``.md``.
        url: Raw Markdown URL (ends with ``.md``).
        summary: One-line summary from the index.
    """

    title: str
    path: str
    url: str
    summary: str


@dataclass
class Corpus:
    """The page index of one version with lookup tables.

    Attributes:
        version: Version directory name, for example ``8.3``.
        entries: Index entries in index order.
        by_path: Map of path to position in ``entries``.
        by_name: Map of last path segment to all paths that end with it.
    """

    version: str
    entries: list[Entry]
    by_path: dict[str, int]
    by_name: dict[str, list[str]]


@dataclass
class FullText:
    """Lines of ``llms-full.txt`` plus the aligned span of every index entry.

    Attributes:
        lines: All lines of the file.
        spans: For each index entry, ``(start, end)`` line numbers (``start`` is
            the ``## Title`` line, ``end`` is exclusive) or ``None``.
        path: Location of the cached file.
    """

    lines: list[str]
    spans: list[tuple[int, int] | None]
    path: Path


@dataclass
class SearchIndex:
    """Inverted index used for BM25 search.

    Attributes:
        postings: Term to interleaved ``(doc, tf, doc, tf, ...)`` array.
        doc_len: Token count of every page body.
        title_tokens: Token set of every title.
        path_tokens: Token set of every path.
    """

    postings: dict[str, array[int]]
    doc_len: list[int]
    title_tokens: list[frozenset[str]]
    path_tokens: list[frozenset[str]]


# --------------------------------------------------------------------------
# Cache and network
# --------------------------------------------------------------------------


def warn(message: str) -> None:
    """Print a warning to stderr.

    Args:
        message: Text to print.
    """
    print(f"igdocs: {message}", file=sys.stderr)


def cache_root() -> Path:
    """Return the cache root directory.

    Returns:
        ``${XDG_CACHE_HOME:-~/.cache}/ignition-docs``.
    """
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "ignition-docs"


def max_age_seconds() -> float:
    """Return the cache lifetime in seconds.

    Returns:
        Seconds from ``IGDOCS_MAX_AGE_DAYS`` (default 7 days).
    """
    raw = os.environ.get("IGDOCS_MAX_AGE_DAYS")
    try:
        days = float(raw) if raw else DEFAULT_MAX_AGE_DAYS
    except ValueError:
        days = DEFAULT_MAX_AGE_DAYS
    return days * 86400


def http_get(url: str) -> bytes:
    """Download a URL.

    Args:
        url: Absolute http(s) URL.

    Returns:
        The response body (gzip is decoded transparently).

    Raises:
        FetchError: On any HTTP or network failure.
    """
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    )
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            data: bytes = resp.read()
            encoding = resp.headers.get("Content-Encoding", "")
    except urllib.error.HTTPError as exc:
        raise FetchError(f"HTTP {exc.code} for {url}", exc.code) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FetchError(f"network error for {url}: {exc}") from exc
    if encoding.lower() == "gzip":
        data = gzip.decompress(data)
    return data


def write_atomic(path: Path, data: bytes) -> None:
    """Write a file atomically (temporary file plus rename).

    Args:
        path: Destination file.
        data: Bytes to write.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def ensure_file(
    url: str, path: Path, force: bool = False, offline: bool = False
) -> Path:
    """Return a fresh cached copy of ``url``, downloading when needed.

    Args:
        url: Source URL.
        path: Cache file location.
        force: Always re-download; failures are errors.
        offline: Never touch the network; use whatever is cached.

    Returns:
        ``path``, which exists on return.

    Raises:
        FetchError: If no usable copy could be obtained.
    """
    exists = path.exists()
    fresh = exists and time.time() - path.stat().st_mtime <= max_age_seconds()
    if exists and not force and (offline or fresh):
        return path
    if offline:
        raise FetchError(f"no cached copy of {url} (offline)")
    try:
        data = http_get(url)
    except FetchError as exc:
        if exists and not force:
            warn(f"refresh failed ({exc}); using stale cache {path}")
            return path
        raise
    write_atomic(path, data)
    return path


def check_version(version: str) -> str:
    """Validate a version string.

    Args:
        version: Version directory name.

    Returns:
        The same string.

    Raises:
        UsageError: If it contains unexpected characters.
    """
    if not VERSION_OK_RE.match(version) or version in {".", ".."}:
        raise UsageError(f"invalid version: {version!r}")
    return version


def version_dir(version: str) -> Path:
    """Return the cache directory for a version.

    Args:
        version: Version directory name.

    Returns:
        Cache directory path.
    """
    return cache_root() / check_version(version)


def base_url(version: str) -> str:
    """Return the documentation base URL for a version.

    Args:
        version: Version directory name.

    Returns:
        URL ending in a slash.
    """
    return f"{ROOT_URL}/docs/{check_version(version)}/"


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


def path_from_url(url: str) -> str:
    """Convert a page URL to a version-relative path without ``.md``.

    Args:
        url: Page URL as found in ``llms.txt``.

    Returns:
        The version-relative path.
    """
    path = URL_PREFIX_RE.sub("", url, count=1)
    return path[:-3] if path.endswith(".md") else path


def parse_index(text: str) -> list[Entry]:
    """Parse a version's ``llms.txt``.

    Args:
        text: File contents.

    Returns:
        Page entries in file order.
    """
    entries: list[Entry] = []
    for line in text.split("\n"):
        match = INDEX_LINE_RE.match(line.rstrip("\r"))
        if match:
            url = match.group("url")
            entries.append(
                Entry(
                    title=match.group("title"),
                    path=path_from_url(url),
                    url=url,
                    summary=match.group("summary") or "",
                )
            )
    return entries


def parse_versions(text: str) -> list[tuple[str, str]]:
    """Parse the root ``llms.txt`` for available versions.

    Args:
        text: Root file contents.

    Returns:
        ``(version directory, label)`` pairs in file order.
    """
    out: list[tuple[str, str]] = []
    for line in text.split("\n"):
        match = VERSION_LINE_RE.match(line)
        if match:
            out.append((match.group("ver"), match.group("label")))
    return out


def split_full(lines: list[str]) -> list[tuple[int, int]]:
    """Split ``llms-full.txt`` lines into page spans.

    A page starts at a ``## `` line that is either the first one in the file or
    follows a ``---`` line and a blank line.

    Args:
        lines: All lines of the file.

    Returns:
        ``(start, end)`` pairs, ``start`` being the ``## Title`` line and ``end``
        exclusive (the separator line is not included).
    """
    starts: list[int] = []
    for i, line in enumerate(lines):
        if not starts:
            if line.startswith("## "):
                starts.append(i)
        elif (
            line == "---"
            and i + 2 < len(lines)
            and lines[i + 1] == ""
            and lines[i + 2].startswith("## ")
        ):
            starts.append(i + 2)
    spans: list[tuple[int, int]] = []
    for k, start in enumerate(starts):
        end = starts[k + 1] - 2 if k + 1 < len(starts) else len(lines)
        spans.append((start, end))
    return spans


def align_pages(
    entries: list[Entry], lines: list[str], spans: list[tuple[int, int]]
) -> list[tuple[int, int] | None]:
    """Map every index entry to its page span in the full text.

    Uses position when the counts agree, otherwise falls back to matching by
    title (case-insensitive, in order) and warns on stderr.

    Args:
        entries: Index entries.
        lines: Lines of ``llms-full.txt``.
        spans: Output of :func:`split_full`.

    Returns:
        One span (or ``None`` when unmatched) per entry.
    """
    if len(entries) == len(spans):
        return list(spans)
    warn(
        f"index has {len(entries)} pages but full text has {len(spans)}; "
        "matching by title"
    )
    pool: dict[str, deque[tuple[int, int]]] = defaultdict(deque)
    for span in spans:
        pool[lines[span[0]][3:].strip().lower()].append(span)
    result: list[tuple[int, int] | None] = []
    for entry in entries:
        queue = pool.get(entry.title.strip().lower())
        result.append(queue.popleft() if queue else None)
    return result


def page_lines(full: FullText, idx: int) -> list[str] | None:
    """Return the body lines of a page from the full text.

    Args:
        full: Loaded full text.
        idx: Index entry position.

    Returns:
        Lines after the ``## Title`` line without trailing blanks, or ``None``.
    """
    span = full.spans[idx]
    if span is None:
        return None
    body = full.lines[span[0] + 1 : span[1]]
    while body and not body[-1].strip():
        body.pop()
    return body


# --------------------------------------------------------------------------
# Link resolution
# --------------------------------------------------------------------------


def collapse_last(path: str) -> str:
    """Collapse a duplicated last segment (``a/b/b`` becomes ``a/b``).

    Args:
        path: Version-relative path.

    Returns:
        The collapsed path, or ``path`` when the last two segments differ.
    """
    parts = path.split("/")
    if len(parts) >= 2 and parts[-1] == parts[-2]:
        return "/".join(parts[:-1])
    return path


def build_by_name(paths: Iterable[str]) -> dict[str, list[str]]:
    """Group paths by their last segment.

    Args:
        paths: Version-relative paths.

    Returns:
        Map of last segment to the list of paths ending with it.
    """
    out: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        out[path.rsplit("/", 1)[-1]].append(path)
    return dict(out)


def resolve_link(
    target: str,
    current: str,
    paths: Collection[str],
    by_name: dict[str, list[str]],
) -> str | None:
    """Resolve a documentation link to an index path.

    Order: normalise (backslashes, leading slash, ``./`` and ``../`` against the
    current page directory then stripped), exact match, collapse of a duplicated
    last segment, then a unique match on the last segment.

    Args:
        target: Link path part, without ``#anchor`` (``.md`` is optional).
        current: Version-relative path of the page containing the link.
        paths: All index paths (membership test).
        by_name: Output of :func:`build_by_name`.

    Returns:
        The index path, or ``None`` if the link cannot be resolved.
    """
    text = target.replace("\\", "/").strip()
    if "%" in text:
        text = unquote(text)
    if text.lower().endswith(".md"):
        text = text[:-3]
    if not text:
        return None
    cands: list[str] = []
    if text.startswith(("./", "../")) or text in {".", ".."}:
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(current), text))
        if not joined.startswith(".."):
            cands.append(joined)
        cands.append(re.sub(r"^(?:\.{1,2}/)+", "", text))
    else:
        cands.append(text.lstrip("/"))
    cands = [c for c in dict.fromkeys(cands) if c and c != "."]
    for cand in cands:
        if cand in paths:
            return cand
        collapsed = collapse_last(cand)
        if collapsed in paths:
            return collapsed
    for cand in cands:
        names = dict.fromkeys(
            [cand.rsplit("/", 1)[-1], collapse_last(cand).rsplit("/", 1)[-1]]
        )
        for name in names:
            hits = by_name.get(name)
            if hits and len(hits) == 1:
                return hits[0]
    return None


def rewrite_links(
    lines: list[str],
    current: str,
    paths: Collection[str],
    by_name: dict[str, list[str]],
) -> list[str]:
    """Rewrite relative ``.md`` links to version-relative paths.

    Absolute links, anchors-only links, images, fenced code and unresolved links
    are left unchanged.

    Args:
        lines: Markdown lines.
        current: Version-relative path of the page.
        paths: All index paths.
        by_name: Output of :func:`build_by_name`.

    Returns:
        New list of lines.
    """

    def repl(match: re.Match[str]) -> str:
        target = match.group("target")
        if target.startswith("#") or SCHEME_RE.match(target):
            return match.group(0)
        path, sep, frag = target.partition("#")
        if not path.lower().endswith(".md"):
            return match.group(0)
        resolved = resolve_link(path, current, paths, by_name)
        if resolved is None:
            return match.group(0)
        title = match.group("title") or ""
        return f"[{match.group('text')}]({resolved}{sep}{frag}{title})"

    out: list[str] = []
    in_fence = False
    for line in lines:
        if FENCE_RE.match(line):
            in_fence = not in_fence
            out.append(line)
        elif in_fence:
            out.append(line)
        else:
            out.append(LINK_RE.sub(repl, line))
    return out


# --------------------------------------------------------------------------
# Markdown helpers
# --------------------------------------------------------------------------


def strip_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Split YAML front matter from Markdown.

    Args:
        text: Raw Markdown.

    Returns:
        ``(metadata, body)``; metadata holds simple ``key: value`` pairs.
    """
    match = FRONT_MATTER_RE.match(text)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).split("\n"):
        key, sep, value = line.partition(":")
        if sep and key.strip() and not key.startswith((" ", "\t")):
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            meta[key.strip()] = value
    return meta, text[match.end() :].lstrip("\n")


def find_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """Find Markdown headings outside fenced code blocks.

    Args:
        lines: Markdown lines.

    Returns:
        ``(line number, level, text)`` for each heading.
    """
    out: list[tuple[int, int, str]] = []
    in_fence = False
    for i, line in enumerate(lines):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING_RE.match(line)
        if match:
            out.append((i, len(match.group(1)), match.group(2)))
    return out


def extract_toc(lines: list[str]) -> list[str]:
    """Build a table of contents from the headings.

    Args:
        lines: Markdown lines.

    Returns:
        Heading lines indented by two spaces per level below the top level.
    """
    heads = find_headings(lines)
    if not heads:
        return []
    top = min(level for _, level, _ in heads)
    return ["  " * (level - top) + lines[i].strip() for i, level, _ in heads]


def extract_section(lines: list[str], text: str) -> list[str] | None:
    """Extract the first section whose heading contains ``text``.

    Args:
        lines: Markdown lines.
        text: Case-insensitive substring of the heading text.

    Returns:
        The heading and its content up to the next heading of the same or higher
        level, or ``None`` if no heading matches.
    """
    heads = find_headings(lines)
    needle = text.lower()
    for k, (start, level, title) in enumerate(heads):
        if needle in title.lower():
            end = len(lines)
            for nxt, nlevel, _ in heads[k + 1 :]:
                if nlevel <= level:
                    end = nxt
                    break
            section = lines[start:end]
            while section and not section[-1].strip():
                section.pop()
            return section
    return None


def undemote_headings(lines: list[str]) -> list[str]:
    """Undo the one-level heading demotion used in ``llms-full.txt``.

    Args:
        lines: Page body lines from the full text.

    Returns:
        Lines where ``###`` and deeper headings (outside code) lose one ``#``.
    """
    out: list[str] = []
    in_fence = False
    for line in lines:
        if FENCE_RE.match(line):
            in_fence = not in_fence
        elif not in_fence and line.startswith("###"):
            line = line[1:]
        out.append(line)
    return out


# --------------------------------------------------------------------------
# Tokenizing and search
# --------------------------------------------------------------------------


def stem(word: str) -> str:
    """Apply a very light plural stemmer.

    Args:
        word: Lowercase word.

    Returns:
        The word without a trailing plural ``s`` (for words over 3 letters).
    """
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    """Tokenize text for indexing and queries.

    Lowercases, splits on non-alphanumerics, lightly stems plurals, and also
    emits each whole dotted identifier (``system.dataset.todataset``).

    Args:
        text: Input text.

    Returns:
        Tokens (with repeats); dotted identifiers come first.
    """
    low = text.lower()
    out = [m.group(0) for m in DOTTED_RE.finditer(low)]
    out.extend(stem(w) for w in WORD_RE.findall(low))
    return out


def build_search_index(entries: list[Entry], full: FullText) -> SearchIndex:
    """Build the inverted index over all page bodies.

    Args:
        entries: Index entries.
        full: Loaded full text with aligned spans.

    Returns:
        The search index.
    """
    postings: dict[str, array[int]] = {}
    doc_len: list[int] = []
    for i in range(len(entries)):
        body = page_lines(full, i)
        tokens = tokenize("\n".join(body)) if body else []
        doc_len.append(len(tokens))
        for term, count in Counter(tokens).items():
            arr = postings.get(term)
            if arr is None:
                arr = postings[term] = array("I")
            arr.append(i)
            arr.append(count)
    return SearchIndex(
        postings=postings,
        doc_len=doc_len,
        title_tokens=[frozenset(tokenize(e.title)) for e in entries],
        path_tokens=[frozenset(tokenize(e.path)) for e in entries],
    )


def _stat_key(path: Path) -> tuple[int, int]:
    """Return ``(mtime_ns, size)`` of a file.

    Args:
        path: File to stat.

    Returns:
        Modification time in nanoseconds and size in bytes.
    """
    st = path.stat()
    return st.st_mtime_ns, st.st_size


def load_search_index(corpus: Corpus, full: FullText) -> SearchIndex:
    """Load the derived search index from cache, rebuilding it when stale.

    The cache is keyed by the mtime and size of ``llms.txt`` and ``llms-full.txt``.

    Args:
        corpus: Page index.
        full: Loaded full text.

    Returns:
        The search index.
    """
    vdir = version_dir(corpus.version)
    cache = vdir / "search-index.pickle"
    key = (INDEX_FORMAT, _stat_key(vdir / "llms.txt"), _stat_key(full.path))
    try:
        with cache.open("rb") as handle:
            payload = pickle.load(handle)
        if payload[0] == key:
            return SearchIndex(*payload[1:])
    except (OSError, pickle.PickleError, EOFError, IndexError, TypeError, ValueError):
        pass
    idx = build_search_index(corpus.entries, full)
    data = pickle.dumps(
        (key, idx.postings, idx.doc_len, idx.title_tokens, idx.path_tokens),
        protocol=pickle.HIGHEST_PROTOCOL,
    )
    try:
        write_atomic(cache, data)
    except OSError as exc:
        warn(f"could not write search cache: {exc}")
    return idx


def rank(idx: SearchIndex, query: str, limit: int) -> list[tuple[float, int]]:
    """Rank pages for a query with BM25 plus title and path boosts.

    Args:
        idx: Search index.
        query: Free-text query.
        limit: Maximum number of hits.

    Returns:
        ``(score, entry position)`` pairs, best first.
    """
    k1, b = 1.2, 0.75
    title_w, path_w, api_w = 4.0, 1.5, 1.5
    terms = list(dict.fromkeys(tokenize(query)))
    n_docs = len(idx.doc_len)
    avg = (sum(idx.doc_len) / n_docs) if n_docs else 1.0
    scores: dict[int, float] = defaultdict(float)
    for term in terms:
        arr = idx.postings.get(term)
        df = len(arr) // 2 if arr is not None else 0
        idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
        if arr is not None:
            for j in range(0, len(arr), 2):
                doc, tf = arr[j], arr[j + 1]
                norm = tf + k1 * (1 - b + b * idx.doc_len[doc] / avg)
                scores[doc] += idf * tf * (k1 + 1) / norm
        for doc in range(n_docs):
            if term in idx.title_tokens[doc]:
                scores[doc] += title_w * idf
                # Pages titled with a qualified name (system.x.fn) document that
                # function; favor them over look-alikes such as expression functions.
                if any(t.endswith("." + term) for t in idx.title_tokens[doc]):
                    scores[doc] += api_w * idf
            if term in idx.path_tokens[doc]:
                scores[doc] += path_w * idf
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(score, doc) for doc, score in ranked[:limit]]


def clip(text: str, pos: int, width: int) -> str:
    """Clip a line to about ``width`` characters around a position.

    Args:
        text: Line text (whitespace already collapsed).
        pos: Character position to keep in view.
        width: Maximum length of the returned text, excluding ellipses.

    Returns:
        The clipped text with ``...`` markers where it was cut.
    """
    if len(text) <= width:
        return text
    start = max(0, min(pos - width // 4, len(text) - width))
    piece = text[start : start + width]
    return (
        ("..." if start > 0 else "")
        + piece
        + ("..." if start + width < len(text) else "")
    )


def make_snippet(body: list[str], query: str, width: int = 200) -> str:
    """Pick a short snippet around the best query match in a page body.

    Args:
        body: Page body lines.
        query: The search query.
        width: Maximum snippet length.

    Returns:
        A single-line snippet (empty if the page has no text).
    """
    terms = set(tokenize(query))
    best_line = ""
    best_score = 0
    for line in body:
        if not line.strip():
            continue
        score = len(terms & set(tokenize(line)))
        if score > best_score:
            best_line, best_score = line, score
    if not best_line:
        best_line = next((ln for ln in body if ln.strip() and ln[0] != "#"), "")
    text = " ".join(best_line.split())
    low = text.lower()
    positions = [p for p in (low.find(t) for t in terms) if p >= 0]
    return clip(text, min(positions) if positions else 0, width)


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def load_corpus(version: str, offline: bool = False) -> Corpus:
    """Load (downloading if needed) the page index of a version.

    Args:
        version: Version directory name.
        offline: Use the cache without refreshing.

    Returns:
        The corpus.

    Raises:
        FetchError: If the index is unavailable.
    """
    path = ensure_file(
        base_url(version) + "llms.txt",
        version_dir(version) / "llms.txt",
        offline=offline,
    )
    entries = parse_index(path.read_text(encoding="utf-8"))
    if not entries:
        raise FetchError(f"index for version {version} contains no pages")
    by_path: dict[str, int] = {}
    for i, entry in enumerate(entries):
        by_path.setdefault(entry.path, i)
    return Corpus(version, entries, by_path, build_by_name(by_path))


def load_fulltext(corpus: Corpus, offline: bool = False) -> FullText:
    """Load (downloading if needed) the full text and align it to the index.

    Args:
        corpus: Page index.
        offline: Use the cache without refreshing.

    Returns:
        The full text.

    Raises:
        FetchError: If the full text is unavailable.
    """
    path = ensure_file(
        base_url(corpus.version) + "llms-full.txt",
        version_dir(corpus.version) / "llms-full.txt",
        offline=offline,
    )
    lines = path.read_text(encoding="utf-8").split("\n")
    spans = align_pages(corpus.entries, lines, split_full(lines))
    return FullText(lines, spans, path)


def find_pages(query: str, corpus: Corpus) -> list[Entry]:
    """Resolve user input (URL, path or title) to index entries.

    Args:
        query: URL, version-relative path (``.md`` optional) or exact title.
        corpus: Page index.

    Returns:
        Matching entries: one for a path, possibly several for a title.
    """
    text = query.strip()
    path = URL_PREFIX_RE.sub("", text, count=1)
    path = path.split("#", 1)[0].split("?", 1)[0].replace("\\", "/")
    path = path.strip().strip("/")
    if path.endswith(".md"):
        path = path[:-3]
    if path in corpus.by_path:
        return [corpus.entries[corpus.by_path[path]]]
    low = text.lower()
    titled = [e for e in corpus.entries if e.title.strip().lower() == low]
    if titled:
        return titled
    resolved = resolve_link(path, "", corpus.by_path, corpus.by_name)
    if resolved is not None:
        return [corpus.entries[corpus.by_path[resolved]]]
    return []


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


def cmd_search(args: argparse.Namespace) -> int:
    """Run the ``search`` subcommand.

    Args:
        args: Parsed arguments.

    Returns:
        Exit code.
    """
    query = " ".join(args.query)
    if not tokenize(query):
        raise UsageError("empty query")
    corpus = load_corpus(args.version)
    full = load_fulltext(corpus)
    idx = load_search_index(corpus, full)
    hits = rank(idx, query, args.n)
    if not hits:
        print(f"no results for: {query}")
        return EXIT_NOT_FOUND
    print(f"base: {base_url(corpus.version)} (page URL = base + path)")
    for pos, (score, doc) in enumerate(hits, 1):
        entry = corpus.entries[doc]
        summary = " ".join(entry.summary.split())
        if len(summary) > 160:
            summary = summary[:157] + "..."
        print(f"{pos}. {entry.title}  [score {score:.1f}]")
        print(f"   path: {entry.path}")
        if summary:
            print(f"   summary: {summary}")
        snippet = make_snippet(page_lines(full, doc) or [], query)
        if snippet:
            print(f"   snippet: {snippet}")
    return EXIT_OK


def cmd_grep(args: argparse.Namespace) -> int:
    """Run the ``grep`` subcommand.

    Args:
        args: Parsed arguments.

    Returns:
        Exit code.
    """
    try:
        pattern = re.compile(args.pattern, 0 if args.case_sensitive else re.I)
    except re.error as exc:
        raise UsageError(f"invalid regex: {exc}") from exc
    corpus = load_corpus(args.version)
    full = load_fulltext(corpus)
    found: list[tuple[int, list[str]]] = []
    total = 0
    for i, span in enumerate(full.spans):
        if span is None:
            continue
        matched: list[str] = []
        count = 0
        for line in full.lines[span[0] : span[1]]:
            match = pattern.search(line)
            if match:
                count += 1
                if len(matched) < args.m:
                    stripped = line.strip()
                    off = len(line) - len(line.lstrip())
                    text = " ".join(stripped.split())
                    pos = max(0, match.start() - off)
                    matched.append(clip(text, pos, 200))
        if count:
            total += count
            found.append((count, [str(i), *matched]))
    if not found:
        print("0 matches in 0 pages")
        return EXIT_NOT_FOUND
    found.sort(key=lambda item: -item[0])
    shown = found[: args.n]
    print(f"base: {base_url(corpus.version)} (page URL = base + path)")
    shown_lines = 0
    for count, payload in shown:
        entry = corpus.entries[int(payload[0])]
        print(f"{entry.title}  [{count} matching lines]")
        print(f"  path: {entry.path}")
        for text in payload[1:]:
            print(f"  | {text}")
            shown_lines += 1
    print(
        f"{total} matches in {len(found)} pages, "
        f"showing {shown_lines} lines in {len(shown)} pages"
    )
    return EXIT_OK


def cmd_get(args: argparse.Namespace) -> int:
    """Run the ``get`` subcommand.

    Args:
        args: Parsed arguments.

    Returns:
        Exit code.
    """
    version = args.version
    url_match = URL_PREFIX_RE.match(args.page.strip())
    if url_match and url_match.group("ver") != version:
        version = url_match.group("ver")
    corpus = load_corpus(version, offline=args.offline)
    matches = find_pages(args.page, corpus)
    if not matches:
        print(f"not found: {args.page}")
        try:
            full = load_fulltext(corpus, offline=args.offline)
            idx = load_search_index(corpus, full)
            hits = rank(idx, args.page, 5)
        except (FetchError, OSError):
            hits = []
        if hits:
            print("closest search hits:")
            for _, doc in hits:
                entry = corpus.entries[doc]
                print(f"  {entry.path}  ({entry.title})")
        else:
            print("no similar pages; try `search`, `grep`, or `ls` to browse")
        return EXIT_NOT_FOUND
    if len(matches) > 1:
        print(f"ambiguous title, {len(matches)} pages match; use a path:")
        for entry in sorted(matches, key=lambda e: e.path):
            print(f"  {entry.path}  ({entry.title})")
        return EXIT_USAGE
    entry = matches[0]
    meta: dict[str, str] = {}
    body: list[str] | None = None
    if not args.offline:
        try:
            raw = http_get(entry.url).decode("utf-8")
            meta, text = strip_front_matter(raw)
            body = text.rstrip("\n").split("\n")
        except FetchError as exc:
            warn(f"live fetch failed ({exc}); using cached llms-full.txt")
    if body is None:
        if args.offline:
            warn("offline: using cached llms-full.txt copy")
        full = load_fulltext(corpus, offline=args.offline)
        cached = page_lines(full, corpus.by_path[entry.path])
        if cached is None:
            print(f"page text not found in cached full text: {entry.path}")
            return EXIT_NOT_FOUND
        body = undemote_headings(cached)
    title = meta.get("title") or entry.title
    print(f"TITLE: {title}")
    print(f"PATH: {entry.path}")
    print(f"URL: {entry.url[:-3] if entry.url.endswith('.md') else entry.url}")
    if meta.get("description"):
        print(f"DESCRIPTION: {meta['description']}")
    print("---")
    if args.toc:
        print("\n".join(extract_toc(body)))
        return EXIT_OK
    if args.section:
        section = extract_section(body, args.section)
        if section is None:
            print(f"section not found: {args.section}")
            toc = extract_toc(body)
            if toc:
                print("available headings:")
                print("\n".join(toc))
            return EXIT_NOT_FOUND
        body = section
    print("\n".join(rewrite_links(body, entry.path, corpus.by_path, corpus.by_name)))
    return EXIT_OK


def cmd_ls(args: argparse.Namespace) -> int:
    """Run the ``ls`` subcommand.

    Args:
        args: Parsed arguments.

    Returns:
        Exit code.
    """
    corpus = load_corpus(args.version)
    prefix = (args.prefix or "").replace("\\", "/").strip().lstrip("/")
    if prefix.endswith(".md"):
        prefix = prefix[:-3]
    if not prefix:
        depth = args.depth or 1
        counts: Counter[str] = Counter()
        for entry in corpus.entries:
            counts["/".join(entry.path.split("/")[:depth])] += 1
        print(f"base: {base_url(corpus.version)} (page URL = base + path)")
        for name in sorted(counts):
            print(f"{name}  {counts[name]} pages")
        return EXIT_OK
    rows: list[Entry] = []
    for entry in corpus.entries:
        if not entry.path.startswith(prefix):
            continue
        if args.depth is not None:
            rest = entry.path[len(prefix) :].lstrip("/")
            if rest and rest.count("/") + 1 > args.depth:
                continue
        rows.append(entry)
    if not rows:
        print(f"no pages under: {prefix}")
        return EXIT_NOT_FOUND
    rows.sort(key=lambda e: e.path)
    print(f"base: {base_url(corpus.version)} (page URL = base + path)")
    for entry in rows:
        print(f"{entry.path}  |  {entry.title}")
    print(f"{len(rows)} pages")
    return EXIT_OK


def fetch_root_versions(force: bool = False) -> list[tuple[str, str]]:
    """Fetch (or load from cache) the list of available versions.

    Args:
        force: Re-download the root file.

    Returns:
        ``(version, label)`` pairs.

    Raises:
        FetchError: If the root file is unavailable.
    """
    path = ensure_file(ROOT_URL + "/llms.txt", cache_root() / "llms-root.txt", force)
    return parse_versions(path.read_text(encoding="utf-8"))


def cmd_update(args: argparse.Namespace) -> int:
    """Run the ``update`` subcommand.

    Args:
        args: Parsed arguments.

    Returns:
        Exit code.
    """
    versions = (
        [v for v, _ in fetch_root_versions(force=True)] if args.all else [args.version]
    )
    failed = False
    for ver in versions:
        try:
            vdir = version_dir(ver)
            idx_path = ensure_file(base_url(ver) + "llms.txt", vdir / "llms.txt", True)
            full_path = ensure_file(
                base_url(ver) + "llms-full.txt", vdir / "llms-full.txt", True
            )
            (vdir / "search-index.pickle").unlink(missing_ok=True)
            entries = parse_index(idx_path.read_text(encoding="utf-8"))
            spans = split_full(full_path.read_text(encoding="utf-8").split("\n"))
            print(
                f"{ver}: llms.txt {idx_path.stat().st_size} bytes "
                f"({len(entries)} pages), llms-full.txt "
                f"{full_path.stat().st_size} bytes ({len(spans)} sections)"
            )
        except FetchError as exc:
            warn(f"{ver}: update failed: {exc}")
            failed = True
    return EXIT_NETWORK if failed else EXIT_OK


def cmd_versions(args: argparse.Namespace) -> int:
    """Run the ``versions`` subcommand.

    Args:
        args: Parsed arguments.

    Returns:
        Exit code.
    """
    try:
        versions = fetch_root_versions()
    except FetchError as exc:
        warn(f"cannot read root index ({exc}); listing cached versions only")
        root = cache_root()
        names = sorted(p.parent.name for p in root.glob("*/llms.txt"))
        versions = [(n, "") for n in names]
    if not versions:
        print("no versions available")
        return EXIT_NOT_FOUND
    limit = max_age_seconds()
    print(f"default: {args.version}  (env IGDOCS_VERSION, option -v)")
    for ver, label in versions:
        full = cache_root() / ver / "llms-full.txt"
        index = cache_root() / ver / "llms.txt"
        files = [p for p in (index, full) if p.exists()]
        if files:
            age = time.time() - min(p.stat().st_mtime for p in files)
            state = "cached" if full.exists() else "index only"
            stale = ", stale" if age > limit else ""
            status = f"{state}, age {age / 86400:.1f} d{stale}"
        else:
            status = "not cached"
        print(f"{ver}  {label}  {status}")
    return EXIT_OK


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Build the command line parser.

    Returns:
        The configured parser.
    """
    version_help = "Ignition docs version (env IGDOCS_VERSION, default 8.3)"
    # -v is accepted before or after the subcommand; SUPPRESS on the subparser
    # keeps it from overwriting a value given before the subcommand.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--version", default=argparse.SUPPRESS, help=version_help)
    parser = argparse.ArgumentParser(
        prog="igdocs", description="Search and read the Ignition user manual."
    )
    parser.add_argument(
        "-v",
        "--version",
        default=os.environ.get("IGDOCS_VERSION") or DEFAULT_VERSION,
        help=version_help,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("search", parents=[common], help="ranked full-text search")
    p.add_argument("query", nargs="+")
    p.add_argument("-n", type=int, default=10, help="max hits (default 10)")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("grep", parents=[common], help="regex search of full text")
    p.add_argument("pattern")
    p.add_argument("-n", type=int, default=20, help="max pages (default 20)")
    p.add_argument("-m", type=int, default=3, help="lines per page (default 3)")
    p.add_argument("-s", "--case-sensitive", action="store_true")
    p.set_defaults(func=cmd_grep)

    p = sub.add_parser("get", parents=[common], help="print one page")
    p.add_argument("page", help="URL, path, or exact title")
    p.add_argument("--toc", action="store_true", help="headings only")
    p.add_argument("--section", help="only the first heading containing TEXT")
    p.add_argument("--offline", action="store_true", help="use cached full text")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("ls", parents=[common], help="list pages by path prefix")
    p.add_argument("prefix", nargs="?", default="")
    p.add_argument("--depth", type=int, help="max path levels below the prefix")
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("update", parents=[common], help="force re-download")
    p.add_argument("--all", action="store_true", help="every version")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("versions", parents=[common], help="list versions")
    p.set_defaults(func=cmd_versions)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the command line interface.

    Args:
        argv: Arguments (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure: Any = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        check_version(args.version)
        return int(args.func(args))
    except UsageError as exc:
        warn(str(exc))
        return EXIT_USAGE
    except FetchError as exc:
        warn(str(exc))
        return EXIT_NOT_FOUND if exc.status == 404 else EXIT_NETWORK
    except BrokenPipeError:
        return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
