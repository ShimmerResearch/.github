# .github

Default community health files and shared workflows for the ShimmerResearch organization.
GitHub uses each default file here in any repository of the organization, private or public, that
has no file of the same type of its own. This repository has to be public for that to work.

| File | What it does |
|---|---|
| `.github/PULL_REQUEST_TEMPLATE.md` | The default pull request description: what and why, how it was tested, and **Docs impact**. Docs impact has a line for each kind of documentation, answered with the change, a link to the PR that makes it, or "none". |
| `.github/workflows/docs-impact.yml` | A reusable workflow that fails a pull request when its description has no Docs impact section, or leaves a line in it unanswered. |
| `workflow-templates/docs-impact.yml` | The caller a repository adds to run that check: *Actions → New workflow → Docs impact*. |
| `.github/workflows/pr.yml` | Runs the check on this repository's own pull requests, from the branch under review. |
| `.github/workflows/doc-links.yml` | A reusable workflow that fails when a Markdown doc links to a file, folder or heading in the repository that no longer exists. `scripts/check_doc_links.py` does the work. |
| `workflow-templates/doc-links.yml` | The caller a repository adds to run that check: *Actions → New workflow → Doc links*. |
| `actions/docs-impact-notes` | An action for release workflows: appends a **Documentation** section to the release notes, built from the Docs impact answers of the pull requests the release contains. `scripts/docs_impact_notes.py` does the work. |
| `.github/workflows/self-test.yml` | Tests `scripts/`, and runs the Doc links check and the release notes action on this repository, from the branch under review. |

A repository that adds its own pull request template stops getting this one, so only add one
when a repository needs more than this, and keep its Docs impact section.

## The Docs impact check

It reads the pull request description, never the changed files. It passes when there is a
**Docs impact** heading with at least one line under it, and every line has an answer after its
label's colon. "none" is an answer, so the check asks for a decision and never for a token doc
edit. HTML comments don't count as answers. An answer may continue on the indented lines below.

It runs again when the description is edited, so fixing the description turns it green. Draft pull
requests are skipped and checked once they are marked ready. Pull requests opened by bots, such as
Dependabot, are skipped too, because their descriptions are generated.

Callers use `@main`, so a change merged here reaches every repository at once. Make the change
through a pull request: `pr.yml` tests it on that pull request first.

To make it a merge requirement in a repository, add the status check
`docs-impact / Docs impact answered` to that branch's protection or ruleset.

## The Doc links check

It reads every tracked Markdown file in the repository, not just the changed ones, because a doc
breaks when the file it links to is renamed or moved by a change that never touches the doc. It
fails when:

- a relative link points at a file or folder that doesn't exist (names are case-sensitive, as on
  GitHub);
- a `#heading` link, in the same file or another Markdown file, matches no heading by GitHub's
  rules and no `<a name>` or `id` anchor.

It leaves alone:

- external URLs, which break and recover on their own and would make the check flaky;
- `file:line` and `#L10` line references. Docs cite lines at the commit named in their
  "Verified against" block, often in another repository, so the head of a pull request is the
  wrong place to read them;
- links into a submodule, whose contents aren't checked out;
- code spans and fenced code blocks.

Pass `exclude` with globs of Markdown files to skip, such as vendored third-party folders. To make
it a merge requirement, add the status check `doc-links / Doc links resolve`.

Run it locally from a repository's root with `python <path to this repo>/scripts/check_doc_links.py`.

## Docs impact in release notes

A release workflow adds a step after it writes its notes, and before it creates the release:

```yaml
- uses: ShimmerResearch/.github/actions/docs-impact-notes@main
  with:
    previous-tag: ${{ steps.prev.outputs.tag }}   # the release this one follows
    output: release-notes.md
```

The job needs `pull-requests: read`. The action lists the pull requests merged between the
previous tag and the commit being released, and appends:

- each pull request's Docs impact answers, leaving out lines answered "none" (an answer whose
  first word is "none" counts as none);
- the pull requests with no Docs impact section, such as those merged before the template had
  one, so the notes show what they couldn't account for.

With no previous tag it writes a note instead of a list, rather than listing all of history. If
GitHub refuses a request it warns and leaves the section out; it never fails the release. It reads
the section the way the Docs impact check does, and the two must stay in step.

Everything here is public, so keep it to process: no customer names, ticket details or internal
paths.
