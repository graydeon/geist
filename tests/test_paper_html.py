"""paper/build.sh renders a readable HTML copy; no LaTeX engine needed."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (shutil.which("pandoc") and shutil.which("uv")),
                                reason="needs pandoc and uv")


def test_build_makes_html_with_every_section_and_no_raw_macro(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    keep = out / "keep.txt"
    keep.write_text("mine")
    before = (ROOT / "paper" / "numbers.tex").read_bytes()
    subprocess.run(["sh", str(ROOT / "paper" / "build.sh"), str(out)], check=True, capture_output=True, cwd=ROOT)
    assert keep.read_text() == "mine" and sorted(p.name for p in out.iterdir()) == ["keep.txt", "paper.html"]
    assert (ROOT / "paper" / "numbers.tex").read_bytes() == before
    html = (out / "paper.html").read_text()
    titles = []
    for f in sorted((ROOT / "paper" / "sections").glob("*.tex")):
        titles += re.findall(r"\\section\{([^}]+)\}", f.read_text())
    assert len(titles) >= 10
    for title in titles:
        plain = title.replace("\\'", "").replace("\\\"", "")
        assert plain.split(":")[0] in html, title
    text = re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "", html)
    for raw in ("\\num", "\\placeholder", "\\cite", "\\ref{", "\\texttt", "\\begin{", "??", "[sec:", "[fig:", "[tab:"):
        assert raw not in text, raw
    import base64
    assert html.count("scripted data, not results\" style") == 6  # the six demo figures, stamped
    assert html.count("data:image/png") == 10  # planning figure, three pilot figures, six scripted
    for png in ("power.png", "figures/pilot-v3-a/turns.png", "figures/pilot-v3-a/exposure-finish.png",
                "figures/pilot-v3-a/pilot-gates.png"):
        assert base64.b64encode((ROOT / "paper" / png).read_bytes()).decode() in html, png
    assert "Minimum detectable increase at 80%" in html
    assert "scripted data, not results" in html.lower()
    flat = re.sub(r"\s+", " ", html)
    assert "A scripted Ghost world" in flat
    assert "Scripted demo, not data." in flat
    assert "Exposure: first direct exposure." in flat
    assert "no first direct exposure on this turn" in flat


def test_build_refuses_a_directory_named_paper_html(tmp_path):
    (tmp_path / "paper.html").mkdir()
    r = subprocess.run(["sh", str(ROOT / "paper" / "build.sh"), str(tmp_path)], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode != 0 and "is a directory" in r.stderr
    assert [p.name for p in tmp_path.iterdir()] == ["paper.html"]
