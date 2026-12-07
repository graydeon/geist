"""paper/arxiv.txt: abstract fits arXiv's limit, is plain text, and quotes only current paper numbers."""
import re
from pathlib import Path

P = Path(__file__).resolve().parent.parent / "paper"


def _section(name):
    text = (P / "arxiv.txt").read_text()
    m = re.search(rf"^{name}\n(.*?)\n\n[A-Z][A-Z -]+\n", text + "\nEND\n", re.S | re.M)
    return m.group(1).strip()


def test_abstract_within_arxiv_limit_and_plain():
    abstract = _section("ABSTRACT")
    assert 0 < len(abstract) <= 1920, len(abstract)
    assert not re.search(r"\\[a-zA-Z]|\{|\}", abstract)
    assert "$" not in abstract  # arXiv renders dollar-enclosed text in abstracts as math
    assert "\n" not in abstract


def test_abstract_numbers_match_numbers_tex():
    nums = dict(re.findall(r"\\newcommand\{\\num(\w+)\}\{([^}]*)\}", (P / "numbers.tex").read_text()))
    abstract = _section("ABSTRACT")
    for want in (f"{nums['PilotWorlds']} worlds", f"{nums['PilotMetered']} dollars of provider-metered",
                 f"{nums['PilotExposed']} of {nums['PilotGhost']} Ghost worlds", f"required {nums['PilotNeed']}"):
        assert want in abstract, want


def test_metadata_has_title_categories_comments_and_license_suggestion():
    text = (P / "arxiv.txt").read_text()
    title = re.search(r"\\title\{(.+)\}", (P / "main.tex").read_text()).group(1)
    assert title in text
    for needed in ("PRIMARY CATEGORY\ncs.", "CROSS-LISTS", "no study results", "suggestion"):
        assert needed in text
    assert "7343e70f-cd5b-495b-af75-56647e476f13" in text


def test_comments_count_figures_and_tables_from_the_source():
    src = "".join(f.read_text() for f in sorted((P / "sections").glob("*.tex")))
    figures = len(re.findall(r"\\begin\{figure\}", src))
    tables = len(re.findall(r"\\begin\{table\}", src))
    comments = _section("COMMENTS")
    assert f"{figures} figure" in comments and f"{tables} table" in comments, (figures, tables)
