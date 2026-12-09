r"""
Text extraction from publication PDFs and context packs for metadata review.

The PDFs in ``literature/`` are not part of the repository (see ``util/pull.sh``).
Reading a whole PDF for every check is slow and, for agents, expensive. Instead, the
text of every PDF is extracted once into a ``.txt`` file next to it, with one
``=== page N ===`` marker per page. Checks then search these text files.

A *context pack* collects, for one literature entry, the passages needed to
extract or verify the metadata of its curves: the figure captions, the experimental
section, a crop of every figure (rendered at a resolution that keeps axis labels
legible), the axis labels of vector figures read from the text layer, and images
of the pages that show the figures. It is written to
``build/context/<entry>/``. It deliberately contains no metadata from the entry's
YAML or SVG files, so that values extracted from it can be compared with the
existing metadata without being influenced by it.

EXAMPLES:

Extract the text of all PDFs (skips PDFs whose ``.txt`` is up to date)::

    >>> from echemdb_ecdata.pdftext import extract_pdf_texts
    >>> extract_pdf_texts()  # doctest: +SKIP

Build the context pack of one entry::

    >>> from echemdb_ecdata.pdftext import build_context_pack
    >>> build_context_pack("literature/svgdigitizer/le_2017_role_13099")  # doctest: +SKIP

"""

# ********************************************************************
#  This file is part of electrochemistry-data.
#
#        Copyright (C) 2026 Albert Engstfeld
#
#  electrochemistry-data is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  electrochemistry-data is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with electrochemistry-data. If not, see <https://www.gnu.org/licenses/>.
# ********************************************************************

import logging
import re
from pathlib import Path

import pymupdf
import yaml

from echemdb_ecdata.pdfaxes import format_axis_labels, read_axis_labels
from echemdb_ecdata.pdffigures import (
    ANY_CAPTION,
    NUMBER_END,
    OCR_DIGITS,
    render_figure,
)

logger = logging.getLogger("echemdb_ecdata.pdftext")

LITERATURE_DIR = Path("literature")
CONTEXT_DIR = Path("build/context")

#: Pages with fewer characters than this are considered to have no text layer.
MIN_PAGE_CHARS = 200

_PAGE_MARKER = re.compile(r"^=== page (\d+) ===$", re.MULTILINE)

_EXPERIMENTAL_HEADING = re.compile(
    # A heading on a line of its own ("2. Experimental Section", "II. EXPERIMENTS")
    # or a run-in heading ending with a period ("Materials and Chemicals. Electrolytes ...")
    r"^[ \t]*(?:[0-9IVX]+\.?[ \t]*)?(?:"
    r"(?:(?-i:E)xperiment(?:s|al)?(?:[ \t]+\w+){0,2}|(?-i:M)aterials and methods|"
    r"(?-i:M)ethods)[ \t]*$|"
    r"(?:(?-i:E)xperimental(?:[ \t]+\w+)?|(?-i:M)aterials and (?:methods|chemicals))"
    r"[ \t]*\.)",
    re.IGNORECASE | re.MULTILINE,
)
_RESULTS_HEADING = re.compile(
    r"^\s*(?:[0-9IVX]+\.?\s*)?(?:results(?: and discussion)?|discussion)\s*$",
    re.IGNORECASE | re.MULTILINE,
)

#: Characters of the experimental section kept when no results heading follows it.
MAX_SECTION_CHARS = 8000

#: Characters kept per caption candidate.
MAX_CAPTION_CHARS = 1200


# ── Text extraction ──────────────────────────────────────────────────


def extract_pdf_text(pdf_path):
    r"""
    Extract the text of a PDF file.

    Returns a dictionary mapping page numbers, counted from 1, to text.

    EXAMPLES::

        >>> import tempfile, pymupdf
        >>> from pathlib import Path
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     pdf = Path(tmp) / "paper.pdf"
        ...     doc = pymupdf.open()
        ...     _ = doc.new_page().insert_text((72, 72), "Fig. 1. A voltammogram.")
        ...     doc.save(pdf)
        ...     doc.close()
        ...     extract_pdf_text(pdf)
        {1: 'Fig. 1. A voltammogram.\n'}

    """
    with pymupdf.open(str(pdf_path)) as doc:
        return {i + 1: page.get_text() for i, page in enumerate(doc)}


def pages_to_text(pages):
    r"""
    Join pages into the text-file format with one ``=== page N ===`` marker per page.

    EXAMPLES::

        >>> print(pages_to_text({1: "first\n", 2: "second\n"}))
        === page 1 ===
        first
        === page 2 ===
        second
        <BLANKLINE>

    """
    return "".join(
        f"=== page {number} ===\n{text}"
        + ("\n" if text and not text.endswith("\n") else "")
        for number, text in pages.items()
    )


def text_to_pages(text):
    r"""
    Split the text-file format back into pages (inverse of :func:`pages_to_text`).

    EXAMPLES::

        >>> pages = {1: "first\n", 2: "second\n"}
        >>> text_to_pages(pages_to_text(pages)) == pages
        True

    """
    markers = list(_PAGE_MARKER.finditer(text))
    pages = {}
    for marker, following in zip(markers, markers[1:] + [None]):
        end = following.start() if following else len(text)
        pages[int(marker.group(1))] = text[marker.end() + 1 : end]
    return pages


def has_text_layer(pages, min_chars=MIN_PAGE_CHARS):
    r"""
    Return whether the pages contain text, i.e., the PDF is not a scan without OCR.

    Only the first two pages are checked, since the last pages of a paper are often
    short or contain only figures.

    EXAMPLES::

        >>> has_text_layer({1: "x" * 500, 2: ""})
        True
        >>> has_text_layer({1: "\n", 2: "  "})
        False

    """
    first = [pages[number] for number in sorted(pages)[:2]]
    return any(len(text.strip()) >= min_chars for text in first)


def text_file(pdf_path):
    r"""
    Return the path of the text file belonging to a PDF.

    EXAMPLES::

        >>> text_file("literature/svgdigitizer/a/a_si.pdf").as_posix()
        'literature/svgdigitizer/a/a_si.txt'

    """
    return Path(pdf_path).with_suffix(".txt")


def _is_up_to_date(pdf_path):
    """Return whether the text file of the PDF exists and is newer than the PDF."""
    txt = text_file(pdf_path)
    return txt.exists() and txt.stat().st_mtime >= Path(pdf_path).stat().st_mtime


def write_text_file(pdf_path, force=False):
    r"""
    Write the text of a PDF to the ``.txt`` file next to it.

    Returns the extracted pages, or ``None`` if the text file was up to date and
    ``force`` is not set.

    EXAMPLES::

        >>> import tempfile, pymupdf
        >>> from pathlib import Path
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     pdf = Path(tmp) / "paper.pdf"
        ...     doc = pymupdf.open()
        ...     _ = doc.new_page().insert_text((72, 72), "Some text.")
        ...     doc.save(pdf)
        ...     doc.close()
        ...     first = write_text_file(pdf)
        ...     second = write_text_file(pdf)
        ...     print(text_file(pdf).read_text(encoding="utf-8").strip())
        ...     print(first, second)
        === page 1 ===
        Some text.
        {1: 'Some text.\n'} None

    """
    if not force and _is_up_to_date(pdf_path):
        return None
    pages = extract_pdf_text(pdf_path)
    text_file(pdf_path).write_text(pages_to_text(pages), encoding="utf-8")
    return pages


def extract_pdf_texts(root=LITERATURE_DIR, force=False):
    r"""
    Write a ``.txt`` file next to every PDF below ``root``.

    PDFs whose text file is newer than the PDF are skipped unless ``force`` is set.
    Returns the PDFs without a text layer (scans that need OCR).

    EXAMPLES::

        >>> import tempfile
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     extract_pdf_texts(tmp)
        Extracted 0 PDFs, 0 up to date.
        []

    """
    written, skipped, scans = 0, 0, []
    for pdf in sorted(Path(root).rglob("*.pdf")):
        pages = write_text_file(pdf, force=force)
        if pages is None:
            skipped += 1
            pages = text_to_pages(text_file(pdf).read_text(encoding="utf-8"))
        else:
            written += 1
        if not has_text_layer(pages):
            scans.append(pdf)

    print(f"Extracted {written} PDFs, {skipped} up to date.")
    for pdf in scans:
        print(f"No text layer (needs OCR): {pdf.as_posix()}")
    return scans


def load_entry_pages(entry_dir):
    r"""
    Return the text of all publications of an entry (main text and SI).

    Returns a dictionary mapping the file stem to its pages. Existing ``.txt``
    files are used when they are newer than the PDF, otherwise the PDF is read.
    A ``.txt`` file without PDF is used as well.

    EXAMPLES::

        >>> import tempfile
        >>> from pathlib import Path
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     _ = (Path(tmp) / "a.txt").write_text(pages_to_text({1: "x\n"}), encoding="utf-8")
        ...     load_entry_pages(tmp)
        {'a': {1: 'x\n'}}

    """
    entry_dir = Path(entry_dir)
    sources = {}
    stems = {p.stem for p in entry_dir.glob("*.pdf")} | {
        p.stem for p in entry_dir.glob("*.txt")
    }
    for stem in sorted(stems):
        pdf = entry_dir / f"{stem}.pdf"
        if not pdf.exists() or _is_up_to_date(pdf):
            text = text_file(pdf).read_text(encoding="utf-8")
            sources[stem] = text_to_pages(text)
        else:
            sources[stem] = extract_pdf_text(pdf)
    return sources


# ── Locating passages ────────────────────────────────────────────────


def parse_figure_label(label):
    r"""
    Split the figure label of a filename into figure number and panel.

    Supplementary figures keep their ``S`` prefix.

    EXAMPLES::

        >>> parse_figure_label("2b")
        ('2', 'b')
        >>> parse_figure_label("s5a")
        ('S5', 'a')
        >>> parse_figure_label("2tl")
        ('2', 'tl')
        >>> parse_figure_label("11")
        ('11', '')
        >>> parse_figure_label("x") is None
        True

    """
    match = re.fullmatch(r"(s?)(\d+)(.*)", label.lower())
    if not match:
        return None
    return match.group(1).upper() + match.group(2), match.group(3)


def figure_from_stem(stem):
    r"""
    Return figure number, panel and curve of a filename stem.

    EXAMPLES::

        >>> figure_from_stem("le_2017_role_13099_fs5a_black")
        ('S5', 'a', 'black')
        >>> figure_from_stem("tiwari_2020_fingerprint_1450_f1_solid")
        ('1', '', 'solid')
        >>> figure_from_stem("no_figure") is None
        True

    """
    match = re.search(r".*_f([^_]+)_(.+)$", stem)
    if not match:
        return None
    parsed = parse_figure_label(match.group(1))
    if parsed is None:
        return None
    return parsed[0], parsed[1], match.group(2)


def ocr_number(number):
    r"""
    Regular expression for a figure number as OCR may have read it.

    EXAMPLES::

        >>> import re
        >>> [bool(re.fullmatch(ocr_number("10"), t)) for t in ("10", "lO", "I0", "1a")]
        [True, True, True, False]

    """
    return "".join(
        f"[{re.escape(OCR_DIGITS[d])}]" if d in OCR_DIGITS else re.escape(d)
        for d in number
    )


def _caption_pattern(figure):
    r"""
    Regular expression for a line starting a caption of ``figure`` (e.g. ``S5``).

    EXAMPLES::

        >>> bool(_caption_pattern("1").search("Fig I Voltammograms of Cu"))
        True
        >>> bool(_caption_pattern("1").search("Figure In this work"))
        False

    """
    prefix = r"S\s*" if figure.startswith("S") else ""
    return re.compile(
        r"^[ \t]*(?:Fig(?:ure)?s?\.?|FIG(?:URE)?S?\.?)\s*"
        + prefix
        + ocr_number(figure.lstrip("S"))
        + NUMBER_END
        + r"[ \t]*(?P<after>.?)",
        re.MULTILINE,
    )


def _cut_caption(text):
    """Shorten a caption candidate at a sentence end before the length limit."""
    text = " ".join(text.split())
    if len(text) <= MAX_CAPTION_CHARS:
        return text
    cut = text.rfind(". ", 0, MAX_CAPTION_CHARS)
    return text[: cut + 1] if cut > 0 else text[:MAX_CAPTION_CHARS]


def _next_caption(text, start):
    r"""
    Return the position of the first line after ``start`` that starts a likely
    caption of any figure (see :func:`find_figure_captions`), else the end of the text.

    EXAMPLES::

        >>> text = "Fig. 1. CVs.\nas in\nFig. 1(a) shown\nFigure 2 Cyclic CVs\n"
        >>> text[_next_caption(text, 7):]
        'Figure 2 Cyclic CVs\n'

    """
    for match in ANY_CAPTION.finditer(text, start):
        after = match.group("after")
        if after in ".:|" or after.isupper():
            return match.start()
    return len(text)


def find_figure_captions(sources, figure):
    r"""
    Return candidate captions of a figure in the publications of an entry.

    Every line that starts with a reference to the figure (``Fig. 2``,
    ``Figure S5``, ...) is a candidate. A candidate is a likely caption (score 2)
    when the figure number (and an optional panel letter) is followed by the end of
    the line (``Fig. 1`` on a line of its own), by punctuation (``Fig. 2.``,
    ``Figure 2:``, ``Figure 1 |``) or by a capitalized word (``Fig. 8 Cyclic
    voltammetry``). References in the running text continue with a lowercase word
    (``Fig. 3 shows``) and get score 1. Candidates are sorted by score, then by
    position. A candidate ends where the caption of another figure starts (a line
    starting with ``Fig. 3.``, ``Figure 3 Cyclic``, ...).

    EXAMPLES::

        >>> sources = {"paper": {
        ...     1: "As shown in\nFig. 2 the peaks shift.\n",
        ...     3: "Fig.\n2. Cyclic voltammograms of Au(111) in 0.1 M HClO4.\n",
        ...     4: "Fig. 2\nCVs of Pt(111).\nFigure 2 | CVs.\nFig. 2b Detail.\n",
        ... }}
        >>> for c in find_figure_captions(sources, "2"):
        ...     print(c["source"], c["page"], c["score"], c["text"][:30].strip())
        paper 3 2 Fig. 2. Cyclic voltammograms o
        paper 4 2 Fig. 2 CVs of Pt(111).
        paper 4 2 Figure 2 | CVs.
        paper 4 2 Fig. 2b Detail.
        paper 1 1 Fig. 2 the peaks shift.
        >>> find_figure_captions(sources, "12")
        []

    The caption of the next figure is not part of the caption::

        >>> sources = {"paper": {1: "Fig. 1. CVs at 50 mV/s.\nFig. 2. CVs at 2 mV/s.\n"}}
        >>> [c["text"] for c in find_figure_captions(sources, "1")]
        ['Fig. 1. CVs at 50 mV/s.']

    """
    pattern = _caption_pattern(figure)
    candidates = []
    for source, pages in sources.items():
        for page, text in pages.items():
            for match in pattern.finditer(text):
                after = match.group("after")
                score = 2 if after in ".:|(" or after.isupper() else 1
                candidates.append(
                    {
                        "source": source,
                        "page": page,
                        "score": score,
                        "text": _cut_caption(
                            text[match.start() : _next_caption(text, match.end())]
                        ),
                    }
                )
    return sorted(candidates, key=lambda c: -c["score"])


def find_experimental_section(sources):
    r"""
    Return the experimental section of the publications of an entry.

    Looks for a heading such as ``Experimental``, ``2. Experimental Section`` or
    ``Materials and Methods`` on a line of its own and returns the text up to the
    next ``Results`` or ``Discussion`` heading (or :data:`MAX_SECTION_CHARS`
    characters). Returns a list of dictionaries with ``source``, ``page`` (where the
    section starts) and ``text``, one per publication in which a section was found.

    EXAMPLES::

        >>> sources = {"paper": {
        ...     1: "Introduction\nText.\n2. Experimental\nAu(111) bead.\n",
        ...     2: "0.1 M HClO4.\n3. Results and Discussion\nPeaks.\n",
        ... }}
        >>> section = find_experimental_section(sources)[0]
        >>> section["page"], section["text"]
        (1, '2. Experimental\nAu(111) bead.\n0.1 M HClO4.\n')

    """
    sections = []
    for source, pages in sources.items():
        joined = pages_to_text(pages)
        start = _EXPERIMENTAL_HEADING.search(joined)
        if not start:
            continue
        end = _RESULTS_HEADING.search(joined, start.end())
        stop = end.start() if end else start.start() + MAX_SECTION_CHARS
        text = _PAGE_MARKER.sub("", joined[start.start() : stop]).replace("\n\n", "\n")
        page_markers = _PAGE_MARKER.findall(joined[: start.start()])
        page = int(page_markers[-1]) if page_markers else 1
        sections.append({"source": source, "page": page, "text": text.lstrip()})
    return sections


# ── Context pack ─────────────────────────────────────────────────────


def render_page(pdf_path, page, outdir, dpi=150):
    r"""
    Render a page of a PDF (counted from 1) as PNG into ``outdir``.

    Returns the path of the image.

    EXAMPLES::

        >>> import tempfile, pymupdf
        >>> from pathlib import Path
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     pdf = Path(tmp) / "paper.pdf"
        ...     doc = pymupdf.open()
        ...     _ = doc.new_page()
        ...     doc.save(pdf)
        ...     doc.close()
        ...     render_page(pdf, 1, tmp).name
        'paper_p1.png'

    """
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    image = outdir / f"{Path(pdf_path).stem}_p{page}.png"
    with pymupdf.open(str(pdf_path)) as doc:
        doc[page - 1].get_pixmap(dpi=dpi).save(str(image))
    return image


def _entry_curves(entry_dir):
    """Return ``(stem, figure, panel, curve)`` for every curve YAML of an entry."""
    curves = []
    for yaml_file in sorted(Path(entry_dir).glob("*.yaml")):
        parsed = figure_from_stem(yaml_file.stem)
        if parsed:
            curves.append((yaml_file.stem, *parsed))
    return curves


def _source_url(entry_dir):
    """Return ``source.url`` of the first YAML of the entry (identifies the paper)."""
    for yaml_file in sorted(Path(entry_dir).glob("*.yaml")):
        with open(yaml_file, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        url = (data.get("source") or {}).get("url")
        if url:
            return url
    return ""


def _sources_section(sources):
    """Markdown table describing the publications of an entry."""
    lines = [
        "## Publications",
        "",
        "| file | pages | text layer |",
        "| --- | --- | --- |",
    ]
    for stem, pages in sources.items():
        layer = "yes" if has_text_layer(pages) else "**no (scan, needs OCR)**"
        lines.append(f"| {stem} | {len(pages)} | {layer} |")
    return lines + [""]


def _curves_section(curves):
    """Markdown table listing the curves of an entry (identity only, no metadata)."""
    lines = [
        "## Curves",
        "",
        "| file | figure | panel | curve |",
        "| --- | --- | --- | --- |",
    ]
    for stem, figure, panel, curve in curves:
        lines.append(f"| {stem} | {figure} | {panel or '-'} | {curve} |")
    return lines + [""]


def _figure_section(entry_dir, sources, figure, outdir):
    """Markdown section with caption candidates and page images of one figure."""
    lines = [f"## Figure {figure}", "", "### Caption candidates", ""]
    captions = find_figure_captions(sources, figure)
    if not captions:
        lines.append("No caption found. Search the full text.")
    for caption in captions:
        lines.append(
            f"- {caption['source']}, page {caption['page']} "
            f"(score {caption['score']}): {caption['text']}"
        )
    lines += ["", "### Figure crop", ""]
    crop, location = _figure_crop(entry_dir, captions, figure, Path(outdir) / "figures")
    lines += crop
    if location:
        lines += ["", "### Axis labels from the text layer", ""]
        lines += _axis_labels(*location, figure)
    lines += ["", "### Page images", ""]
    rendered = set()
    for caption in captions:
        key = (caption["source"], caption["page"])
        pdf = Path(entry_dir) / f"{caption['source']}.pdf"
        if caption["score"] < 2 or key in rendered or not pdf.exists():
            continue
        rendered.add(key)
        image = render_page(pdf, caption["page"], Path(outdir) / "pages")
        lines.append(f"- [{image.name}](pages/{image.name})")
    if not rendered:
        lines.append("None (no PDF or no likely caption).")
    return lines + [""]


def _figure_crop(entry_dir, captions, figure, outdir):
    """
    Markdown lines linking the crop of a figure (first likely caption that works),
    and the ``(pdf, page)`` of the crop or ``None``.
    """
    reasons = []
    for caption in captions:
        pdf = Path(entry_dir) / f"{caption['source']}.pdf"
        if caption["score"] < 2 or not pdf.exists():
            continue
        image, position = render_figure(pdf, caption["page"], figure, outdir)
        if image:
            return [
                f"- [{image.name}](figures/{image.name}) ({caption['source']}, "
                f"page {caption['page']}, relative to the caption: {position})"
            ], (pdf, caption["page"])
        reasons.append(f"page {caption['page']}: {position}")
    if not reasons:
        return ["None (no PDF or no likely caption)."], None
    return [f"Not located ({'; '.join(reasons)}). Use the page images."], None


def _axis_labels(pdf, page, figure):
    """Markdown lines with the axis labels of a figure read from the text layer."""
    labels = read_axis_labels(pdf, page, figure)
    if labels is None:
        return ["None (scanned page)."]
    lines = format_axis_labels(labels)
    if labels["panels"] or labels["other"]:
        lines += [
            "",
            "Read from the PDF text layer: `^` marks superscripts, `_` subscripts, `?` a",
            "glyph without a Unicode mapping. Panels without a letter are marked `?`.",
        ]
    return lines


def _experimental_section(sources):
    """Markdown section with the experimental section of each publication."""
    lines = ["## Experimental section", ""]
    sections = find_experimental_section(sources)
    if not sections:
        lines += ["No experimental section heading found. Search the full text.", ""]
    for section in sections:
        lines += [
            f"### {section['source']}, from page {section['page']}",
            "",
            "```text",
            section["text"].rstrip(),
            "```",
            "",
        ]
    return lines


def build_context_pack(entry, outdir=CONTEXT_DIR):
    r"""
    Write the context pack of a literature entry to ``outdir/<entry>/context.md``.

    ``entry`` is the entry directory or its name (searched in
    ``literature/svgdigitizer`` and ``literature/source_data``). The pack lists the
    publications, the curves (figure, panel and curve name only), the caption
    candidates and page images of every figure, the experimental section, and the
    paths of the full text files. Returns the path of ``context.md``.

    EXAMPLES::

        >>> import tempfile
        >>> from pathlib import Path
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     entry = Path(tmp) / "a_2000_b_1"
        ...     entry.mkdir()
        ...     text = pages_to_text({1: "Fig. 1. CV of Pt(111).\n"})
        ...     _ = (entry / "a_2000_b_1.txt").write_text(text, encoding="utf-8")
        ...     _ = (entry / "a_2000_b_1_f1_solid.yaml").write_text("{}", encoding="utf-8")
        ...     pack = build_context_pack(entry, Path(tmp) / "context")
        ...     print(pack.read_text(encoding="utf-8"))  # doctest: +ELLIPSIS
        # Context pack: a_2000_b_1
        ...
        | a_2000_b_1_f1_solid | 1 | - | solid |
        ...
        - a_2000_b_1, page 1 (score 2): Fig. 1. CV of Pt(111).
        ...

    """
    entry_dir = _resolve_entry(entry)
    target = Path(outdir) / entry_dir.name
    target.mkdir(parents=True, exist_ok=True)

    sources = load_entry_pages(entry_dir)
    curves = _entry_curves(entry_dir)

    lines = [
        f"# Context pack: {entry_dir.name}",
        "",
        f"Source: {_source_url(entry_dir) or 'unknown'}",
        "",
        "Generated by `echemdb_ecdata.pdftext.build_context_pack`. Contains no metadata",
        "from the entry's YAML or SVG files.",
        "",
    ]
    lines += _sources_section(sources)
    lines += _curves_section(curves)
    for figure in sorted({c[1] for c in curves}, key=_figure_sort_key):
        lines += _figure_section(entry_dir, sources, figure, target)
    lines += _experimental_section(sources)
    lines += ["## Full text", ""]
    lines += [f"- {(entry_dir / f'{stem}.txt').as_posix()}" for stem in sources]
    lines.append("")

    context = target / "context.md"
    context.write_text("\n".join(lines), encoding="utf-8")
    return context


def build_context_packs(entries=None, outdir=CONTEXT_DIR):
    r"""
    Write the context packs of several entries (all entries if ``entries`` is ``None``).

    Returns the paths of the written ``context.md`` files.
    """
    if entries is None:
        entries = sorted(
            p
            for kind in ("svgdigitizer", "source_data")
            for p in (LITERATURE_DIR / kind).iterdir()
            if p.is_dir()
        )
    packs = [build_context_pack(entry, outdir) for entry in entries]
    print(f"Wrote {len(packs)} context packs to {Path(outdir).as_posix()}.")
    return packs


def _figure_sort_key(figure):
    """Sort main figures before supplementary figures, numerically."""
    return (figure.startswith("S"), int(figure.lstrip("S")))


def _resolve_entry(entry):
    """Return the directory of an entry given as path or name."""
    path = Path(entry)
    if path.is_dir():
        return path
    for kind in ("svgdigitizer", "source_data"):
        candidate = LITERATURE_DIR / kind / str(entry)
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError(f"No literature entry {entry}")
