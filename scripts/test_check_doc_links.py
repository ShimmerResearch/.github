"""Tests for check_doc_links.py. Run with: python -m pytest scripts"""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import check_doc_links as cdl  # noqa: E402


def make_repo(tmp_path: Path, files: dict[str, str], submodules: tuple[str, ...] = ()) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    for sub in submodules:
        subprocess.run(
            ["git", "-C", str(tmp_path), "update-index", "--add", "--cacheinfo",
             f"160000,{'a' * 40},{sub}"],
            check=True,
        )
    return tmp_path


def problems(tmp_path: Path, files: dict[str, str], **kw) -> list[str]:
    repo = cdl.Repo(str(make_repo(tmp_path, files, **kw)))
    out = []
    for f in sorted(x for x in repo.files if x.endswith(".md")):
        out += [f"{x.path}:{x.line} {x.target}" for x in cdl.check_file(repo, f)]
    return out


@pytest.mark.parametrize("heading, slug", [
    ("5.3 The status bytes", "53-the-status-bytes"),
    ("Appendix A: firmware version gates", "appendix-a-firmware-version-gates"),
    ("Again with the rate from PPG_SR and SMP_AVE", "again-with-the-rate-from-ppg_sr-and-smp_ave"),
    ("The `SET_INFOMEM` command", "the-set_infomem-command"),
    ("**Bold** and _emphasis_", "bold-and-emphasis"),
    ("A [linked](x.md) word", "a-linked-word"),
    ("Café — résumé", "café--résumé"),
    ("C++ & C#", "c--c"),
])
def test_slug(heading, slug):
    assert cdl.github_slug(heading) == slug


def test_duplicate_headings_get_numbered():
    anchors = cdl.anchors_of("# Notes\n\n## Notes\n\n### Notes\n")
    assert {"notes", "notes-1", "notes-2"} <= anchors


def test_setext_and_html_anchors():
    anchors = cdl.anchors_of("Title here\n==========\n\n<a name=\"pinned\"></a>\n\nSub\n---\n")
    assert {"title-here", "pinned", "sub"} <= anchors


def test_headings_inside_fences_are_not_anchors():
    assert "not-a-heading" not in cdl.anchors_of("```\n# Not a heading\n```\n")


def test_good_links_pass(tmp_path):
    files = {
        "README.md": "[doc](docs/A.md) [sec](docs/A.md#second-part) [dir](docs/) [self](#top)\n\n# Top\n",
        "docs/A.md": "# First\n\n## Second part\n\n[up](../README.md#top) [code](../src/main.c#L10-L20)\n",
        "src/main.c": "int main;\n",
    }
    assert problems(tmp_path, files) == []


def test_broken_links_are_reported(tmp_path):
    files = {
        "README.md": "[a](docs/NOPE.md)\n[b](docs/A.md#missing)\n[c](#nowhere)\n[d](../../outside.md)\n",
        "docs/A.md": "# A\n",
    }
    assert problems(tmp_path, files) == [
        "README.md:1 docs/NOPE.md",
        "README.md:2 docs/A.md#missing",
        "README.md:3 #nowhere",
        "README.md:4 ../../outside.md",
    ]


def test_case_matters_for_files(tmp_path):
    assert problems(tmp_path, {"README.md": "[a](docs/a.md)\n", "docs/A.md": "# A\n"}) == ["README.md:1 docs/a.md"]


def test_skipped_targets(tmp_path):
    files = {
        "README.md": (
            "[web](https://example.com/nope) [mail](mailto:x@y.z) `[code](nope.md)`\n"
            "[sub](common/docs/X.md)\n"
            "[^1]: Note that this is a footnote.\n"
            "```\n[fenced](nope.md)\n```\n"
            "[line](src/x.c#L5)\n"
        ),
        "src/x.c": "",
    }
    assert problems(tmp_path, files, submodules=("common",)) == []


def test_reference_definitions_and_html(tmp_path):
    files = {
        "README.md": '[ref]: docs/NOPE.md\n<img src="img/missing.png">\n<a href="docs/A.md">ok</a>\n',
        "docs/A.md": "# A\n",
    }
    assert problems(tmp_path, files) == ["README.md:1 docs/NOPE.md", "README.md:2 img/missing.png"]


def test_percent_encoded_and_angle_targets(tmp_path):
    files = {"README.md": "[a](my%20doc.md) [b](<my doc.md>)\n", "my doc.md": "# x\n"}
    assert problems(tmp_path, files) == []


def test_main_exit_status_and_exclude(tmp_path, capsys):
    make_repo(tmp_path, {"README.md": "ok\n", "vendor/X.md": "[a](nope.md)\n"})
    assert cdl.main(["--root", str(tmp_path)]) == 1
    assert cdl.main(["--root", str(tmp_path), "--exclude", "vendor/*"]) == 0
    assert "All 0 repository links resolve" in capsys.readouterr().out
