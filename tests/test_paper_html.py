"""paper/build.sh renders a readable HTML copy; no LaTeX engine needed."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (shutil.which("pandoc") and shutil.which("uv")),
                                reason="needs pandoc and uv")


def test_build_makes_html_with_every_section_and_no_raw_macro():
    subprocess.run(["sh", str(ROOT / "paper" / "build.sh")], check=True, capture_output=True, cwd=ROOT)
    html = (ROOT / "paper" / "build" / "paper.html").read_text()
    titles = []
    for f in sorted((ROOT / "paper" / "sections").glob("*.tex")):
        titles += re.findall(r"\\section\{([^}]+)\}", f.read_text())
    assert len(titles) >= 10
    for title in titles:
        plain = title.replace("\\'", "").replace("\\\"", "")
        assert plain.split(":")[0] in html, title
    text = re.sub(r"data:image/png;base64,[A-Za-z0-9+/=]+", "", html)
    for raw in ("\\num", "\\placeholder", "\\cite", "\\ref{", "\\texttt", "\\begin{", "??"):
        assert raw not in text, raw
    assert html.count("data:image/png") == 6
    assert "scripted data, not results" in html.lower()
