"""Tests for docs_impact_notes.py. Run with: python -m pytest scripts"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import docs_impact_notes as din  # noqa: E402

TEMPLATE_BODY = """## What and why
Fix.

## Docs impact
<!-- Answer every line -->
- **This repo's docs** (`docs/`, `README.md`, `AGENTS.md`): `docs/X.md` gains a section on the new command.
- **Product manuals / website** (`product-docs`): ShimmerResearch/product-docs#12
  (draft until the release ships)
- **Support FAQ** (`product-docs/faq/`): none
- **Outside git** (SharePoint design or QMS documents, manuals not yet migrated; give the Jira follow-up): None.

## Testing
- **Not docs**: ignored
"""


def test_reads_the_section_like_the_check():
    assert din.docs_impact(TEMPLATE_BODY) == [
        ("This repo's docs", "`docs/X.md` gains a section on the new command."),
        ("Product manuals / website", "ShimmerResearch/product-docs#12 (draft until the release ships)"),
        ("Support FAQ", "none"),
        ("Outside git", "None."),
    ]


def test_no_section_is_none_and_crlf_is_fine():
    assert din.docs_impact("## Summary\r\nthings\r\n") is None
    assert din.docs_impact(None) is None
    assert din.docs_impact("### Docs impact\r\n- **A**: yes\r\n") == [("A", "yes")]


def test_is_none():
    for a in ["none", "None.", "**none**", "none - nothing user-facing", "N/A", ""]:
        assert din.is_none(a), a
    for a in ["nonexistent file renamed", "docs/X.md updated", "see none.md"]:
        assert not din.is_none(a), a


def pr(n, body):
    p = din.PullRequest(n, f"PR {n}", f"https://github.com/o/r/pull/{n}", body)
    p.answers = din.docs_impact(body)
    return p


def test_render_lists_answers_and_names_the_missing():
    text = din.render([pr(1, TEMPLATE_BODY), pr(2, "no section"), pr(3, "## Docs impact\n- **A**: none\n")], "v1.0.0")
    assert "- **#1** PR 1" in text
    assert "  - This repo's docs: `docs/X.md` gains a section on the new command." in text
    assert "Support FAQ" not in text and "PR 3" not in text
    assert "No Docs impact section in 1 of 3 pull requests: #2." in text


def test_render_all_none_and_empty():
    assert 'answered Docs impact with "none"' in din.render([pr(3, "## Docs impact\n- **A**: none\n")], "v1")
    assert "No pull requests were merged since v1." in din.render([], "v1")


def test_no_base_writes_a_note(tmp_path, capsys):
    out = tmp_path / "notes.md"
    out.write_text("Intro\n", encoding="utf-8")
    assert din.main(["--repo", "o/r", "--base", "", "--output", str(out)]) == 0
    assert out.read_text(encoding="utf-8").startswith("Intro\n\n## Documentation\n\nNo previous release")
