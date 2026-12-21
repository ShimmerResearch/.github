#!/usr/bin/env python3
"""Check that the links in a repository's Markdown still point at something.

Checks, for every tracked ``*.md`` file:

- a relative link to a file or folder resolves in the repository;
- a ``#heading`` anchor, in the same file or another Markdown file, matches a heading
  (by GitHub's rules) or an explicit ``<a name>``/``id`` anchor there.

Deliberately not checked:

- external URLs, which break and recover on their own and would make the check flaky;
- ``file:line`` and ``#L10`` line references. Docs here cite lines at the commit named in
  their "Verified against" block, often in another repository, so they cannot be read
  against the head of the PR;
- links into a git submodule, whose contents are not checked out;
- anything inside code spans and fenced code blocks.

Usage: check_doc_links.py [--root DIR] [--exclude GLOB ...] [--github-summary]
Exit status: 0 when every link resolves, 1 when any does not.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote

FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
INLINE_LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)")
REF_DEF = re.compile(r"^ {0,3}\[(?!\^)[^\]]+\]:\s*(<[^>]*>|[^\s\[]\S*)")
HTML_ATTR = re.compile(r"<(?:a|img|source)\b[^>]*?\b(?:href|src)\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
HTML_ANCHOR = re.compile(r"<[a-z][^>]*?\b(?:name|id)\s*=\s*(\"[^\"]*\"|'[^']*')", re.I)
SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
LINE_FRAGMENT = re.compile(r"^L\d+(?:C\d+)?(?:-L\d+(?:C\d+)?)?$")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    target: str
    problem: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.target}: {self.problem}"


def strip_code_spans(line: str) -> str:
    """Blank out inline code spans, keeping the line's length so columns stay put."""
    out, i = [], 0
    while i < len(line):
        if line[i] == "`":
            n = len(line[i:]) - len(line[i:].lstrip("`"))
            close = line.find("`" * n, i + n)
            while close != -1 and (line[close + n : close + n + 1] == "`" or line[close - 1] == "`"):
                close = line.find("`" * n, close + n)
            if close == -1:
                out.append(line[i : i + n])
                i += n
                continue
            out.append(" " * (close + n - i))
            i = close + n
        else:
            out.append(line[i])
            i += 1
    return "".join(out)


def prose_lines(text: str):
    """Yield (line number, text) for lines outside fenced code blocks, code spans blanked."""
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not line.strip()[len(m.group(1)) :].strip():
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        # Indented code blocks are treated as prose: here they are rare, while indented
        # list continuations (which carry links) are common.
        yield n, strip_code_spans(line)


def heading_text_to_plain(text: str) -> str:
    """Render heading Markdown roughly as GitHub shows it: links to their text, emphasis and code marks dropped."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("`", "")
    text = re.sub(r"(\*\*|\*|~~)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    # Underscores mark emphasis only at word edges: GitHub keeps PPG_SR's.
    text = re.sub(r"(?<!\w)(__|_)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", text)
    return text


def github_slug(text: str) -> str:
    """GitHub's heading anchor: lowercase, punctuation dropped, spaces to hyphens."""
    text = heading_text_to_plain(text).strip().lower()
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in "-_" or cat[0] in "LN" or cat == "Mn":
            out.append(ch)
        elif ch == " ":
            out.append("-")
    return "".join(out)


def anchors_of(text: str) -> set[str]:
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    prev = None
    for n, line in prose_lines_with_code_spans(text):
        heading = None
        m = ATX.match(line)
        if m and m.group(2) is not None:
            heading = m.group(2)
        elif m:
            heading = ""
        elif prev is not None and prev.strip() and SETEXT.match(line) and not prev.lstrip().startswith(("-", "*", "+", ">", "|")):
            heading = prev.strip()
        if heading is not None:
            slug = github_slug(heading)
            if slug in seen:
                seen[slug] += 1
                anchors.add(f"{slug}-{seen[slug]}")
            else:
                seen[slug] = 0
                anchors.add(slug)
        for a in HTML_ANCHOR.findall(line):
            anchors.add(a[1:-1])
        prev = line
    return anchors


def prose_lines_with_code_spans(text: str):
    """Like prose_lines, but keeps code spans: heading anchors include their text."""
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if fence:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        yield n, line


def links_of(text: str):
    """Yield (line number, raw target) for every link in prose."""
    for n, line in prose_lines(text):
        for m in INLINE_LINK.finditer(line):
            yield n, m.group(1)
        m = REF_DEF.match(line)
        if m:
            yield n, m.group(1)
        for m in HTML_ATTR.finditer(line):
            yield n, m.group(1)[1:-1]


class Repo:
    def __init__(self, root: str):
        self.root = root
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-s", "-z"], capture_output=True, check=True
        ).stdout.decode("utf-8", "surrogateescape")
        self.files: set[str] = set()
        self.submodules: set[str] = set()
        for entry in filter(None, out.split("\0")):
            meta, path = entry.split("\t", 1)
            if meta.startswith("160000"):
                self.submodules.add(path)
            else:
                self.files.add(path)
        self.dirs: set[str] = {""}
        for f in self.files | self.submodules:
            p = PurePosixPath(f).parent
            while str(p) not in self.dirs:
                self.dirs.add("" if str(p) == "." else str(p))
                if str(p) == ".":
                    break
                p = p.parent
        self._anchors: dict[str, set[str]] = {}

    def read(self, path: str) -> str:
        with open(os.path.join(self.root, path), encoding="utf-8", errors="replace") as f:
            return f.read()

    def anchors(self, path: str) -> set[str]:
        if path not in self._anchors:
            self._anchors[path] = anchors_of(self.read(path))
        return self._anchors[path]

    def in_submodule(self, path: str) -> bool:
        return any(path == s or path.startswith(s + "/") for s in self.submodules)


def normalise(base_dir: str, target: str) -> str | None:
    """Resolve a link target against the linking file's folder; None if it leaves the repo."""
    if target.startswith("/"):
        parts = []
        target = target[1:]
    else:
        parts = [p for p in base_dir.split("/") if p]
    for part in target.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
        else:
            parts.append(part)
    return "/".join(parts)


def check_file(repo: Repo, path: str, counts: dict | None = None) -> list[Finding]:
    findings = []
    base_dir = str(PurePosixPath(path).parent)
    base_dir = "" if base_dir == "." else base_dir
    for n, raw in links_of(repo.read(path)):
        target = raw[1:-1] if raw.startswith("<") and raw.endswith(">") else raw
        if not target or SCHEME.match(target) or target.startswith("//"):
            continue
        if counts is not None:
            counts["links"] = counts.get("links", 0) + 1
        file_part, _, fragment = target.partition("#")
        file_part = unquote(file_part.split("?", 1)[0])
        fragment = unquote(fragment)
        if file_part:
            resolved = normalise(base_dir, file_part)
            if resolved is None:
                findings.append(Finding(path, n, raw, "points outside the repository"))
                continue
            if repo.in_submodule(resolved):
                continue
            if resolved in repo.files:
                kind = "file"
            elif resolved.rstrip("/") in repo.dirs:
                kind = "dir"
            else:
                findings.append(Finding(path, n, raw, "no such file or folder"))
                continue
        else:
            resolved, kind = path, "file"
        if not fragment or LINE_FRAGMENT.match(fragment):
            continue
        if kind != "file" or not resolved.lower().endswith((".md", ".markdown")):
            continue
        if fragment.lower() not in {a.lower() for a in repo.anchors(resolved)}:
            where = "this file" if resolved == path else resolved
            findings.append(Finding(path, n, raw, f"no heading or anchor '#{fragment}' in {where}"))
    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--exclude", action="append", default=[], help="glob of Markdown files to skip; repeatable")
    ap.add_argument("--github-summary", action="store_true", help="write ::error annotations and a step summary")
    args = ap.parse_args(argv)

    repo = Repo(args.root)
    excludes = [e for x in args.exclude for e in x.split() if e]
    docs = sorted(
        f for f in repo.files
        if f.lower().endswith((".md", ".markdown")) and not any(fnmatch.fnmatch(f, g) for g in excludes)
    )
    findings: list[Finding] = []
    counts: dict = {}
    for d in docs:
        findings.extend(check_file(repo, d, counts))
    checked = counts.get("links", 0)

    for f in findings:
        print(f)
        if args.github_summary:
            msg = f"{f.target}: {f.problem}".replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(f"::error file={f.path},line={f.line},title=Broken doc link::{msg}")
    verdict = (
        f"{len(findings)} of {checked} repository links are broken, in {len({f.path for f in findings})} of {len(docs)} Markdown files."
        if findings else f"All {checked} repository links resolve, in {len(docs)} Markdown files."
    )
    print(verdict)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if args.github_summary and summary:
        with open(summary, "a", encoding="utf-8") as s:
            s.write(f"## Doc links\n\n{verdict}\n\n")
            if findings:
                s.write("| File | Line | Link | Problem |\n|---|---|---|---|\n")
                for f in findings:
                    s.write(f"| `{f.path}` | {f.line} | `{f.target}` | {f.problem} |\n")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
