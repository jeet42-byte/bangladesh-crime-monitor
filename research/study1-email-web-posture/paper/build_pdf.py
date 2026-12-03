"""Render manuscript_draft.md as a journal-style preprint PDF.

    python build_pdf.py            -> manuscript_draft.pdf   (needs: markdown, playwright + Chromium)

Layout: title block, author/affiliation block, boxed abstract with keywords,
numbered sections, justified serif body, running header, page numbers,
references with hanging indent. [CHECK] and [R] markers are highlighted so
that open items stay visible in drafts.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import markdown

HERE = Path(__file__).resolve().parent
SRC = HERE / "manuscript_draft.md"
HTML = HERE / "_build.html"
PDF = HERE / "manuscript_draft.pdf"
RUNNING_TITLE = "Email-authentication census of Bangladeshi institutions"

CSS = """
@page { size: A4; margin: 24mm 22mm 22mm 22mm; }
html { font-family: 'Liberation Serif', 'Times New Roman', serif; font-size: 10.8pt; color: #111; }
body { margin: 0; line-height: 1.42; }
p, li { text-align: justify; hyphens: auto; }
.draftnote { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 8pt; color: #7a5a00;
  background: #fff6d6; border: 0.6pt solid #e2c46b; padding: 4pt 7pt; margin-bottom: 10pt; }
.journal { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 8pt; letter-spacing: .08em;
  text-transform: uppercase; color: #555; border-bottom: 1.2pt solid #1f3a5f; padding-bottom: 3pt; margin-bottom: 14pt; }
h1.title { font-family: 'Liberation Serif', serif; font-size: 19pt; line-height: 1.2; font-weight: bold;
  margin: 0 0 10pt 0; text-align: left; color: #0f2440; }
.authors { font-size: 11pt; margin-bottom: 2pt; }
.affil, .prereg { font-size: 8.8pt; color: #333; margin: 1pt 0; }
.prereg a { color: #1f3a5f; }
.abstract { border-top: 1.2pt solid #1f3a5f; border-bottom: 1.2pt solid #1f3a5f; padding: 7pt 0 8pt 0;
  margin: 14pt 0 16pt 0; font-size: 9.8pt; }
.abstract h2 { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 9pt; letter-spacing: .1em;
  text-transform: uppercase; margin: 0 0 4pt 0; border: none; color: #1f3a5f; }
.abstract .kw { margin-top: 6pt; font-size: 9pt; }
h2 { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 12pt; color: #0f2440;
  margin: 16pt 0 6pt 0; break-after: avoid; }
h3 { font-family: 'Liberation Sans', Arial, sans-serif; font-size: 10.5pt; font-style: normal;
  color: #1f3a5f; margin: 11pt 0 4pt 0; break-after: avoid; }
ul, ol { margin: 3pt 0 6pt 0; padding-left: 16pt; }
li { margin: 1.5pt 0; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0 10pt 0; font-size: 9pt; break-inside: avoid; }
thead th { border-top: 1pt solid #111; border-bottom: 0.6pt solid #111; padding: 3pt 5pt; text-align: left;
  font-family: 'Liberation Sans', Arial, sans-serif; font-size: 8.6pt; }
td { padding: 2.5pt 5pt; vertical-align: top; border-bottom: 0.3pt solid #ccc; }
tbody tr:last-child td { border-bottom: 1pt solid #111; }
code { font-family: 'Liberation Mono', monospace; font-size: 8.6pt; background: #f2f2f2; padding: 0 2pt; }
a { color: #1f3a5f; text-decoration: none; }
.mk-check { background: #fff1a8; font-family: 'Liberation Sans', Arial, sans-serif; font-size: 7.6pt;
  font-weight: bold; padding: 0 2pt; border-radius: 2pt; color: #6b4e00; }
.mk-r { background: #d9ecff; font-family: 'Liberation Sans', Arial, sans-serif; font-size: 7.6pt;
  font-weight: bold; padding: 0 2pt; border-radius: 2pt; color: #0b3d75; }
.pending { color: #666; font-style: italic; }
.references li { list-style: none; text-indent: -14pt; padding-left: 14pt; font-size: 9.2pt; margin: 2.5pt 0;
  text-align: left; }
.references ul { padding-left: 0; }
.declarations { font-size: 9.6pt; }
hr { display: none; }
figure { margin: 10pt 0 12pt 0; break-inside: avoid; text-align: center; }
figure img { width: 100%; max-width: 150mm; }
figcaption { font-size: 8.8pt; text-align: left; margin-top: 4pt; color: #222; }
p + table, table { break-inside: avoid; }
p:has(+ table) { break-after: avoid; margin-bottom: 3pt; }
table + p > em:only-child { font-size: 8.8pt; }
"""


def figures(html: str) -> str:
    """<p><img alt="Figure 1. ..." src=...></p>  ->  <figure> with caption under the image."""
    return re.sub(r'<p>\s*<img alt="([^"]*)" src="([^"]+)"\s*/?>\s*</p>',
                  r'<figure><img src="\2"><figcaption>\1</figcaption></figure>', html)


def mark(html: str) -> str:
    html = re.sub(r"\*?\*?\[CHECK([^\]]*)\]\*?\*?",
                  lambda m: f'<span class="mk-check">CHECK{m.group(1)}</span>', html)
    html = re.sub(r"\[R(:[^\]]*)?\]", lambda m: f'<span class="mk-r">DATA{m.group(1) or ""}</span>', html)
    return html


def md(text: str) -> str:
    # python-markdown needs a blank line before lists and 4-space nested indents
    lines, out = text.split("\n"), []
    islist = lambda s: bool(re.match(r"\s*([-*]|\d+\.)\s", s))
    for i, l in enumerate(lines):
        if islist(l) and i and lines[i - 1].strip() and not islist(lines[i - 1]):
            out.append("")
        if re.match(r"^ {2,3}([-*]|\d+\.)\s", l):
            l = "    " + l.lstrip()
        out.append(l)
    return markdown.markdown("\n".join(out), extensions=["tables", "fenced_code", "sane_lists"])


def build() -> str:
    raw = SRC.read_text(encoding="utf-8")
    title = re.search(r"^# (.+)$", raw, re.M).group(1).strip()
    head, _, body = raw.partition("\n---\n")
    head_lines = [l for l in head.splitlines()[1:] if l.strip()]
    draftnote = next((l for l in head_lines if l.startswith("**Draft")), "")
    authors = next((l for l in head_lines if "Affiliation" in l or "ORCID" in l), "")
    prereg = next((l for l in head_lines if l.lower().startswith("pre-registration")), "")

    # split abstract from the rest
    parts = re.split(r"\n(?=## )", body.strip())
    abstract_md = next((p for p in parts if p.startswith("## Abstract")), "")
    rest = [p for p in parts if not p.startswith("## Abstract")]
    abs_text = re.sub(r"^## Abstract[^\n]*\n", "", abstract_md).split("\n---")[0]
    kw = ""
    if "**Keywords:**" in abs_text:
        abs_text, kw = abs_text.split("**Keywords:**", 1)

    sections = []
    for p in rest:
        p = p.split("\n---")[0] if p.startswith("## Abstract") else p.replace("\n---\n", "\n")
        cls = ""
        if p.startswith("## References"):
            cls = "references"
        elif p.startswith("## Declarations"):
            cls = "declarations"
        h = md(p)
        h = re.sub(r"<h2>(\d\. [^<]*?)\s*<em>\(pending[^<]*\)</em></h2>",
                   r'<h2>\1 <span class="pending">(pending)</span></h2>', h)
        sections.append(f'<section class="{cls}">{h}</section>' if cls else h)

    auth_html = md(authors.replace("·", "<br>")) if authors else ""
    page = f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="journal">Preprint · working draft · not peer reviewed</div>
{f'<div class="draftnote">{md(draftnote)[3:-4]}</div>' if draftnote else ''}
<h1 class="title">{title}</h1>
<div class="authors">{auth_html}</div>
<div class="prereg">{md(prereg)[3:-4] if prereg else ''}</div>
<div class="abstract"><h2>Abstract</h2>{md(abs_text.strip())}
{f'<div class="kw"><b>Keywords:</b> {kw.strip()}</div>' if kw else ''}</div>
{''.join(sections)}
</body></html>"""
    return mark(figures(page))


NODE = r"""
const { chromium } = require('playwright');
(async () => {
  const [html, pdf, title] = process.argv.slice(1);
  const b = await chromium.launch(); const pg = await b.newPage();
  await pg.goto('file://' + html);
  await pg.pdf({ path: pdf, format: 'A4', preferCSSPageSize: true, displayHeaderFooter: true,
    headerTemplate: '<div style="font-family:Liberation Sans,Arial;font-size:7.5px;color:#666;width:100%;padding:0 22mm;text-align:right">' + title + '</div>',
    footerTemplate: '<div style="font-family:Liberation Sans,Arial;font-size:7.5px;color:#666;width:100%;text-align:center"><span class="pageNumber"></span> / <span class="totalPages"></span></div>',
    margin: { top: '24mm', bottom: '22mm', left: '22mm', right: '22mm' } });
  await b.close();
})();
"""


def main() -> None:
    import subprocess
    HTML.write_text(build(), encoding="utf-8")
    try:
        # Node's Playwright (preinstalled in the cloud session); on Windows use
        # Python's Playwright instead, or open _build.html in a browser and print to PDF.
        subprocess.run(["node", "-e", NODE, str(HTML), str(PDF), RUNNING_TITLE], check=True)
    finally:
        HTML.unlink(missing_ok=True)
    print("wrote", PDF)


if __name__ == "__main__":
    sys.exit(main())
