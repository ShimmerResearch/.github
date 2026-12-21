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

Everything here is public, so keep it to process: no customer names, ticket details or internal
paths.
