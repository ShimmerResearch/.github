#!/usr/bin/env python3
"""Release notes: the Docs impact answers of the pull requests a release contains.

Lists the pull requests merged between a previous release tag and the commit being released,
and writes a "Documentation" section: each pull request's Docs impact answers, leaving out
lines answered "none". Pull requests with no Docs impact section, such as those merged before
the template had one, are named at the end, so a release shows what it couldn't account for.

The section is read the way the Docs impact check reads it (.github/workflows/docs-impact.yml);
keep the two in step.

Usage:
  docs_impact_notes.py --repo OWNER/NAME --base TAG --head SHA [--output FILE]

GH_TOKEN (or GITHUB_TOKEN) is a token that can read the repository's pull requests.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

HEADING = re.compile(r"^\s{0,3}(#{1,6})\s*docs impact\s*#*\s*$", re.I)
ANY_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s")
BULLET = re.compile(r"^[-*+]\s+(.*)$")


@dataclass
class PullRequest:
    number: int
    title: str
    url: str
    body: str
    answers: list[tuple[str, str]] | None = field(default=None)  # None: no Docs impact section


def docs_impact(body: str | None) -> list[tuple[str, str]] | None:
    """The (label, answer) lines of a description's Docs impact section; None if it has none."""
    body = re.sub(r"<!--.*?-->", "", (body or "").replace("\r\n", "\n"), flags=re.S)
    lines = body.split("\n")
    start = level = None
    for i, line in enumerate(lines):
        m = HEADING.match(line)
        if m:
            start, level = i + 1, len(m.group(1))
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start, len(lines)):
        m = ANY_HEADING.match(lines[j])
        if m and len(m.group(1)) <= level:
            end = j
            break
    items: list[list[str]] = []
    for line in lines[start:end]:
        m = BULLET.match(line)
        if m:
            items.append([m.group(1), ""])
        elif items and line.strip():
            items[-1][1] += " " + line.strip()
    out = []
    for text, more in items:
        m = re.match(r"^(\*\*.+?\*\*[^:]*?):(.*)$", text) or re.match(r"^([^:]+):(.*)$", text)
        label, answer = (m.group(1), m.group(2)) if m else (text, "")
        out.append((short_label(label), (answer + more).strip()))
    return out


def short_label(label: str) -> str:
    """'**This repo's docs** (`docs/`, ...)' -> "This repo's docs"."""
    m = re.match(r"^\s*\*\*(.+?)\*\*", label)
    return (m.group(1) if m else label).strip()


def is_none(answer: str) -> bool:
    """An answer whose first word is "none" (or n/a) adds nothing to the notes."""
    word = re.sub(r"^[\s*_`\"']+", "", answer).lower()
    return not word or re.match(r"^(none|n/a)\b", word) is not None


def render(prs: list[PullRequest], base: str) -> str:
    """The Documentation section, in Markdown."""
    out = ["## Documentation", ""]
    if not prs:
        out.append(f"No pull requests were merged since {base}.")
        return "\n".join(out) + "\n"
    with_docs = [(p, [(l, a) for l, a in p.answers if not is_none(a)]) for p in prs if p.answers is not None]
    changed = [(p, lines) for p, lines in with_docs if lines]
    missing = [p for p in prs if p.answers is None]
    if changed:
        out += [f"Docs impact, as each pull request since {base} answered it. Lines answered \"none\" are left out.", ""]
        for p, lines in changed:
            out.append(f"- **#{p.number}** {p.title}")
            out += [f"  - {label}: {answer}" for label, answer in lines]
        out.append("")
    elif with_docs:
        out += [f"Every pull request since {base} answered Docs impact with \"none\".", ""]
    if missing:
        refs = ", ".join(f"#{p.number}" for p in missing)
        out += [f"No Docs impact section in {len(missing)} of {len(prs)} pull requests: {refs}.", ""]
    return "\n".join(out)


class GitHub:
    def __init__(self, repo: str, token: str | None):
        self.repo = repo
        self.api = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
        self.token = token

    def get(self, path: str, **params) -> object:
        url = f"{self.api}/repos/{self.repo}/{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Authorization": f"Bearer {self.token}"} if self.token else {}),
        })
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)

    def commits_between(self, base: str, head: str) -> list[str]:
        shas, page = [], 1
        while True:
            data = self.get(f"compare/{urllib.parse.quote(base, safe='')}...{urllib.parse.quote(head, safe='')}",
                            per_page=100, page=page)
            batch = [c["sha"] for c in data["commits"]]
            shas += batch
            if len(batch) < 100 or len(shas) >= data.get("total_commits", 0):
                return shas
            page += 1

    def merged_pulls(self, shas: list[str]) -> list[PullRequest]:
        found: dict[int, PullRequest] = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            per_commit = list(pool.map(lambda sha: self.get(f"commits/{sha}/pulls", per_page=100), shas))
        for pulls in per_commit:
            for p in pulls:
                if p.get("merged_at") and p["base"]["repo"]["full_name"].lower() == self.repo.lower():
                    found.setdefault(p["number"], PullRequest(p["number"], p["title"], p["html_url"], p.get("body") or ""))
        prs = sorted(found.values(), key=lambda p: p.number)
        for p in prs:
            p.answers = docs_impact(p.body)
        return prs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"), required=not os.environ.get("GITHUB_REPOSITORY"))
    ap.add_argument("--base", default="", help="the previous release's tag; empty writes a note and no list")
    ap.add_argument("--head", default=os.environ.get("GITHUB_SHA", "HEAD"))
    ap.add_argument("--output", help="append the section to this file as well as printing it")
    args = ap.parse_args(argv)

    if not args.base:
        text = "## Documentation\n\nNo previous release to compare with, so no pull requests are listed.\n"
    else:
        gh = GitHub(args.repo, os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))
        try:
            text = render(gh.merged_pulls(gh.commits_between(args.base, args.head)), args.base)
        except urllib.error.HTTPError as e:
            print(f"::warning title=Docs impact notes::GitHub answered {e.code} for {e.url}; the notes have no Documentation section.")
            return 0
    print(text)
    if args.output:
        with open(args.output, "a", encoding="utf-8") as f:
            f.write("\n" + text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
