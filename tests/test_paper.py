"""Parse checks for paper/ (no LaTeX compiler needed). Stdlib only."""
import re
from pathlib import Path

P = Path(__file__).resolve().parent.parent / "paper"
CANARY = "7343e70f-cd5b-495b-af75-56647e476f13"
TEX = sorted(P.glob("*.tex")) + sorted(P.glob("sections/*.tex"))


def strip(t):
    return re.sub(r"(?<!\\)%.*", "", t)


def test_files_have_canary():
    for f in TEX + [P / "refs.bib"]:
        assert CANARY in f.read_text().splitlines()[0], f


def test_braces_and_environments_balance():
    for f in TEX:
        t = strip(f.read_text())
        t = re.sub(r"\\[{}]", "", t)
        assert t.count("{") == t.count("}"), f
        b, e = re.findall(r"\\begin\{(\w+\*?)\}", t), re.findall(r"\\end\{(\w+\*?)\}", t)
        assert sorted(b) == sorted(e), f


def test_inputs_and_graphics_exist():
    for f in TEX:
        t = strip(f.read_text())
        for m in re.findall(r"\\input\{([^}]+)\}", t):
            assert (P / (m if m.endswith(".tex") else m + ".tex")).exists(), m
        for m in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", t):
            assert (P / m).exists(), m


def test_cites_and_refs_resolve():
    bib = (P / "refs.bib").read_text()
    keys = set(re.findall(r"@\w+\{([^,\s]+),", bib))
    txt = "".join(strip(f.read_text()) for f in TEX)
    for grp in re.findall(r"\\cite[tp]?\{([^}]+)\}", txt):
        for k in grp.split(","):
            assert k.strip() in keys, k
    labels = set(re.findall(r"\\label\{([^}]+)\}", txt))
    for r in re.findall(r"\\(?:ref|autoref)\{([^}]+)\}", txt):
        assert r in labels, r


def test_no_result_claimed():
    txt = "".join(strip(f.read_text()) for f in TEX).lower()
    for bad in ("we found", "our results show", "significantly", "p <"):
        assert bad not in txt, bad


def test_numbers_tex_matches_planning_code():
    import sys
    sys.path.insert(0, str(P.parent))
    from paper.numbers import render
    assert (P / "numbers.tex").read_text() == render()


def test_numbers_macros_defined():
    defined = set(re.findall(r"\\newcommand\{\\(num\w+)\}", (P / "numbers.tex").read_text()))
    txt = "".join(strip(f.read_text()) for f in TEX)
    for m in re.findall(r"\\(num[A-Z]\w+)", txt):
        assert m in defined, m


def test_unverified_ids_not_cited():
    txt = "".join(f.read_text() for f in TEX + [P / "refs.bib"])
    for bad in ("2611.12412", "1903.05168", "2509.18052", "2507.21017", "2611.32606"):
        assert bad not in txt, bad


def test_cost_numbers_match_scaling_plan_table():
    plan = (P.parent / "docs" / "scaling-plan.md").read_text()
    nums = (P / "numbers.tex").read_text()
    rows = {int(m.group(1).replace(",", "")): m.group(2) for m in
            re.finditer(r"^\| ([\d,]+) \| [\d,]+ \| (\$[\d.]+ to \$[\d.]+) \|", plan, re.M)}
    for key, n in (("Hundred", 100), ("TwoH", 200), ("FourH", 400), ("EightH", 800)):
        lo = re.search(r"\\numCost%s\}\{([\d.]+)\}" % key, nums).group(1)
        hi = re.search(r"\\numCost%sHigh\}\{([\d.]+)\}" % key, nums).group(1)
        assert rows[n] == f"${lo} to ${hi}", (n, rows.get(n), lo, hi)
