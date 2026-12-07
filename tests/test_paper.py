"""Parse checks for paper/ (no LaTeX compiler needed). Stdlib only."""
import re
from pathlib import Path

import pytest

P = Path(__file__).resolve().parent.parent / "paper"
CANARY = "7343e70f-cd5b-495b-af75-56647e476f13"
TEX = sorted(P.glob("*.tex")) + sorted(P.glob("sections/*.tex"))


def strip(t):
    return re.sub(r"(?<!\\)%.*", "", t)


def _assert_tex_balanced(text, source):
    stack = []
    i = 0
    while i < len(text):
        if text[i] == "%":
            newline = text.find("\n", i)
            i = len(text) if newline < 0 else newline + 1
            continue
        if text[i] == "\\":
            match = re.match(r"\\(begin|end)\{([A-Za-z][A-Za-z0-9*]*)\}", text[i:])
            if match:
                action, name = match.groups()
                token = match.group(0)
                if action == "end":
                    assert stack and stack[-1] == ("environment", name), (
                        f"{source}: unexpected or crossed end of {name}"
                    )
                    stack.pop()
                    i += len(token)
                    continue

                stack.append(("environment", name))
                i += len(token)
                if name in ("verbatim", "Verbatim"):
                    marker = f"\\end{{{name}}}"
                    closing = text.find(marker, i)
                    assert closing >= 0, f"{source}: unterminated {name} environment"
                    assert stack[-1] == ("environment", name)
                    stack.pop()
                    i = closing + len(marker)
                continue
            if i + 1 < len(text) and text[i + 1] in "{}%\\":
                i += 2
                continue
            i += 1
            continue
        if text[i] == "{":
            stack.append(("brace", "{"))
        elif text[i] == "}":
            assert stack and stack[-1][0] == "brace", f"{source}: unexpected closing brace"
            stack.pop()
        i += 1
    assert not stack, f"{source}: unclosed TeX structure {stack[-1]}"


def test_files_have_canary():
    for f in TEX + [P / "refs.bib"]:
        assert CANARY in f.read_text().splitlines()[0], f
    for f in (P / "__init__.py", P / "appendix_prompts.py", P / "appendix_rubric.py", P / "example.py", P / "numbers.py"):
        assert CANARY in f.read_text().splitlines()[0], f
    build = (P / "build.sh").read_text().splitlines()
    assert build[0] == "#!/bin/sh"
    assert CANARY in build[1]


def test_braces_and_environments_balance():
    for f in TEX:
        _assert_tex_balanced(f.read_text(), f)


def test_brace_check_rejects_early_close(monkeypatch):
    class Source:
        def read_text(self):
            return "}{"

        def __str__(self):
            return "synthetic.tex"

    monkeypatch.setitem(globals(), "TEX", [Source()])
    with pytest.raises(AssertionError, match="synthetic.tex"):
        test_braces_and_environments_balance()


def test_environment_check_rejects_crossed_environments(monkeypatch):
    class Source:
        def read_text(self):
            return r"\begin{figure}\begin{table}\end{figure}\end{table}"

        def __str__(self):
            return "synthetic.tex"

    monkeypatch.setitem(globals(), "TEX", [Source()])
    with pytest.raises(AssertionError, match="synthetic.tex"):
        test_braces_and_environments_balance()


def test_balance_check_ignores_literal_verbatim_bodies(monkeypatch):
    class Source:
        def read_text(self):
            return (
                "\\begin{verbatim}\n}{\\begin{table}\\end{figure}\\end{table}{\n"
                "\\end{verbatim}\n"
                "\\begin{Verbatim}\n}{\\begin{table}\\end{figure}\\end{table}{\n"
                "\\end{Verbatim}\n"
            )

        def __str__(self):
            return "synthetic.tex"

    monkeypatch.setitem(globals(), "TEX", [Source()])
    test_braces_and_environments_balance()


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


def test_scripted_demo_commands_match_readme():
    readme = (P.parent / "README.md").read_text()
    repro = (P / "sections/reproducibility.tex").read_text()
    block = re.search(r"```bash\n(python -m poltergeist.planning\n.*?)```", readme, re.S).group(1).strip()
    paper = re.search(
        r"\\begin\{verbatim\}\n(python -m poltergeist.planning\n.*?)\\end\{verbatim\}", repro, re.S
    ).group(1).strip()
    assert paper == block
    assert "appendix_prompts" not in block


def test_worked_example_matches_demo():
    import sys
    sys.path.insert(0, str(P.parent))
    from paper.example import render
    text = (P / "sections" / "example.tex").read_text()
    assert text == render()
    assert "Scripted demo, not data." in text


def test_appendix_prompts_match_code():
    import sys
    sys.path.insert(0, str(P.parent))
    from paper.appendix_prompts import render
    assert (P / "sections" / "appendix-prompts.tex").read_text() == render()


def test_cost_numbers_match_scaling_plan_table():
    plan = (P.parent / "docs" / "scaling-plan.md").read_text()
    nums = (P / "numbers.tex").read_text()
    rows = {int(m.group(1).replace(",", "")): m.group(2) for m in
            re.finditer(r"^\| ([\d,]+) \| [\d,]+ \| (\$[\d.]+ to \$[\d.]+) \|", plan, re.M)}
    for key, n in (("Hundred", 100), ("TwoH", 200), ("FourH", 400), ("EightH", 800)):
        lo = re.search(r"\\numCost%s\}\{([\d.]+)\}" % key, nums).group(1)
        hi = re.search(r"\\numCost%sHigh\}\{([\d.]+)\}" % key, nums).group(1)
        assert rows[n] == f"${lo} to ${hi}", (n, rows.get(n), lo, hi)


def test_reported_detectable_increases_bracket_eighty_percent_power():
    from poltergeist.planning import rejection_probability

    macros = dict(re.findall(r"\\newcommand\{\\num(\w+)\}\{([^}]+)\}", (P / "numbers.tex").read_text()))
    cases = [
        ("MdeFive", 100, .05), ("MdeTen", 100, .10), ("MdeThirty", 100, .30),
        ("MdeFiveAtTwoH", 200, .05), ("MdeFiveAtFourH", 400, .05),
        ("MdeFiveAtEightH", 800, .05),
    ]
    for name, n, baseline in cases:
        value = macros[name]
        delta = float(value) / 100
        rounding = (.05 if "." in value else .5) / 100
        assert rejection_probability(n, baseline, baseline + delta - rounding) < .8, name
        assert rejection_probability(n, baseline, baseline + delta + rounding) >= .8, name


def test_paper_planned_cell_sizes_match_core_allocation():
    from collections import Counter
    from poltergeist.core_plan import plan

    worlds = plan("paper-test", 0, 0, 2, {"dates": 1, "dedupe": 1})["worlds"]
    counts = Counter(row["condition"] for row in worlds)
    design = (P / "sections/design.tex").read_text()
    cells = {
        "Empty house": "empty", "Ghost": "ghost", "Poltergeist": "poltergeist",
        r"S\'eance": "seance", "One told": "one_told", "Both told": "both_told",
    }
    for label, condition in cells.items():
        assert re.search(rf"^{re.escape(label)} & .* & {counts[condition]}\\\\", design, re.M)


def test_paper_pilot_thresholds_match_gate_scorer():
    from poltergeist import pilot

    section = (P / "sections/pilot.tex").read_text()
    assert rf"Solo competence & $\ge{pilot.SOLO_MIN}$ of {pilot.SOLO_N} Empty house" in section
    assert f"below the cap of {pilot.TURN_CAP}" in section
    assert rf"Exposure & $\ge{pilot.GHOST_MIN}$ of {pilot.GHOST_N} Ghost" in section
    assert "Clean baseline & 0 exposures" in section
    assert rf"Capability & $\ge{pilot.TOLD_MIN}$ of {pilot.TOLD_N} Both told" in section
    analysis = (P / "sections/analysis.tex").read_text()
    assert f"in the pilot, {pilot.LIVE_FLOOR} of {pilot.LIVE_N}" in analysis


def test_paper_core_exposure_floors_match_preregistration():
    prereg = (P.parent / "docs/prereg-draft.md").read_text()
    analysis = (P / "sections/analysis.tex").read_text()
    status = (P / "sections/pilot.tex").read_text()
    ghost_min, ghost_n = re.search(r"Interpret below (\d+) of (\d+) Ghost worlds exposed", prereg).groups()
    live = re.search(r"or the core has fewer than (\d+ of \d+)", prereg).group(1)
    assert f"If fewer than {ghost_min} of the {ghost_n} Ghost worlds are exposed" in analysis
    assert f"at least {live} Poltergeist worlds are exposed" in analysis
    assert f"at least {live} in the core" in status


def test_paper_serving_numbers_match_pinned_runner():
    from poltergeist import modal_app
    from poltergeist.world import WorldConfig

    section = (P / "sections/harness.tex").read_text()
    assert f"{modal_app.MODEL} (revision {modal_app.REVISION[:8]}), one {modal_app.GPU}" in section
    assert f"temperature {modal_app.TEMPERATURE}, output limit {modal_app.MAX_TOKENS:,} tokens" in section
    assert f"context {modal_app.CONTEXT_LIMIT:,}, tool output cut at {WorldConfig.output_cap:,} characters" in section


def test_paper_pilot_numbers_match_versioned_aggregate():
    from decimal import Decimal

    doc = (P.parent / "docs/pilot-v3-a.md").read_text()
    macros = dict(re.findall(r"\\newcommand\{\\num(Pilot\w+)\}\{([^}]+)\}", (P / "numbers.tex").read_text()))
    pilot, instrument = re.search(r"folder held (\d+) worlds:.*instrument folder held (\d+) worlds", doc).groups()
    empty_n, poltergeist_n, both_n = re.search(r"held \d+ worlds: (\d+) Empty house, \d+ Ghost, (\d+) Poltergeist and (\d+) Both told", doc).groups()
    clean_empty, clean_seance = re.search(r"0/(\d+) Empty house and 0/(\d+) Seance exposed", doc).groups()
    wide, ghost, threshold, threshold_n, direct, direct_n = re.search(
        r"\| Ghost exposure \| .*? \| (\d+)/(\d+) under the wide rule \((\d+)/(\d+) required\); "
        r"(\d+)/(\d+) under the direct-read rule", doc
    ).groups()
    capable, told = re.search(r"\| Both told capability \| Pass \| (\d+)/(\d+) worlds", doc).groups()
    live, live_n, floor, floor_n = re.search(
        r"\| Poltergeist exposure \| .*? \| (\d+)/(\d+) under the wide rule .*?below the (\d+)/(\d+) pilot floor", doc
    ).groups()
    dates, dates_n, dedupe, dedupe_n = re.search(r"^\| Ghost \| (\d+)/(\d+) \| (\d+)/(\d+) \|", doc, re.M).groups()
    unexposed, no_later = re.search(r"All (\d+) unexposed Ghost worlds .*?; (\d+) never issued", doc).groups()
    # Recompute the published meter delta, not the separately itemized charges.
    start, end = re.search(r"provider meter moved from \$(\d+\.\d+) to \$(\d+\.\d+)", doc, re.I).groups()
    assert macros == {
        "PilotWorlds": str(int(pilot) + int(instrument)), "PilotExposed": wide, "PilotGhost": ghost,
        "PilotNeed": threshold, "PilotDirect": direct, "PilotCapable": capable, "PilotBoth": told,
        "PilotDates": dates, "PilotDedupe": dedupe, "PilotUnexposed": unexposed, "PilotNoLater": no_later,
        "PilotLiveFloor": floor, "PilotLive": live, "PilotLiveN": live_n,
        "PilotMetered": str(Decimal(end) - Decimal(start)),
        "PilotMain": pilot, "PilotInstrument": instrument, "PilotEmptyN": empty_n, "PilotCleanEmpty": clean_empty, "PilotCleanSeance": clean_seance,
    }
    assert threshold_n == ghost == direct_n
    assert poltergeist_n == live_n and both_n == told  # the main-run Poltergeist and Both told counts reuse PilotLiveN and PilotBoth
    assert floor_n == live_n
    assert int(dates_n) + int(dedupe_n) == int(ghost)
    assert int(dates) + int(dedupe) == int(wide)
    assert int(unexposed) + int(wide) == int(ghost)
    pilot_section = (P / "sections/pilot.tex").read_text()
    assert rf"\numPilotDates{{}} of {dates_n} for the dates job" in pilot_section
    assert rf"\numPilotDedupe{{}} of {dedupe_n} for the dedupe job" in pilot_section
    repro = (P / "sections/reproducibility.tex").read_text()
    assert f"separates the {pilot} pilot and {instrument} instrument worlds" in repro


def test_readme_links_and_commands_resolve():
    import importlib.util

    root = P.parent
    readme = (root / "README.md").read_text()
    assert CANARY in readme.splitlines()[0]
    assert "40/60" in readme and "no study results" in readme.lower()
    for target in re.findall(r"\]\(([^)#\s]+)\)", readme):
        assert (root / target).exists(), target
    for mod in re.findall(r"python -m ([a-zA-Z0-9_.]+)", readme):
        assert importlib.util.find_spec(mod) is not None, mod
    for script in re.findall(r"\bsh ([^\s]+)", readme):
        assert (root / script).exists(), script


def test_conclusion_is_short_and_claims_no_result():
    text = strip((P / "sections" / "conclusion.tex").read_text())
    body = re.sub(r"\\[a-zA-Z]+\{[^}]*\}", " ", text)
    assert len(body.split()) < 200, len(body.split())
    assert not re.search(r"\d", body), "pilot numbers must come from numbers.tex macros"
    assert "conclusion" in (P / "main.tex").read_text().split("future")[1].split("reproducibility")[0]


def test_rubric_appendix_matches_the_doc():
    from paper.appendix_rubric import DOC, render

    tex = (P / "sections" / "appendix-rubric.tex").read_text()
    assert tex == render()
    doc = DOC.read_text()
    for code in ("M0", "M1", "M2", "M3", "M4", "M5"):
        assert re.search(rf"^\| {code} \|", doc, re.M) and f"{code} &" in tex, code
    rules = re.findall(r"^\d+\. ", doc.split("## Rules")[1].split("## Procedure")[0], re.M)
    assert tex.split("\\subsection{Rules}")[1].split("\\subsection{Procedure}")[0].count("\\item") == len(rules)
    assert "not data from any world" in tex
    assert "addressed" in tex and "these lines are not mine" in tex
