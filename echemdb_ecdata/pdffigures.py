r"""
Locate figures on the pages of publication PDFs and render them as images.

A figure is found next to its caption: every image and every cluster of vector
drawings on the page of the caption is assigned to the nearest caption, and the
figure is the union of the graphics of its caption plus the text labels next to them
(axis labels, tick values, panel letters). On scanned pages, which consist of
images only, the figure is the gap between the caption and the running text.

The crops are part of the context packs of :mod:`echemdb_ecdata.pdftext`. They are
rendered at a higher resolution than the page images, so that axis labels stay
legible when an image is downscaled (``03`` vs. ``0.3``).

EXAMPLES:

Render a figure of a PDF::

    >>> from echemdb_ecdata.pdffigures import render_figure
    >>> render_figure("literature/svgdigitizer/le_2017_role_13099/le_2017_role_13099_si.pdf",
    ...     5, "S5", "build/context/le_2017_role_13099/figures")  # doctest: +SKIP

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

import re
from pathlib import Path

import pymupdf

#: Graphics smaller than this (in pt) are ignored (rules, logos, symbols).
MIN_GRAPHIC_SIZE = 40

#: Images covering this fraction of the page make it a scan; drawings that large are frames.
PAGE_FRACTION = 0.7

#: Top fraction of the page holding the running head.
HEADER_FRACTION = 0.07

#: Running heads (repeated on neighbouring pages) are searched in this top fraction.
HEAD_FRACTION = 0.15

#: Largest gap (in pt) between a caption and the nearest graphic of its figure.
MAX_CAPTION_GAP = 200

#: Added to the gap when ranking graphics: captions are mostly below their figure.
POSITION_PENALTY = {"above": 0, "below": 30, "side": 40}

#: Text lines this close (in pt, sides and above/below) to a figure are axis labels.
LABEL_MARGIN = (25, 40)


#: Text lines longer than this are never labels.
MAX_LABEL_CHARS = 60

#: Labels up to this length may be set in the font size of the running text.
SHORT_LABEL_CHARS = 15

#: Smallest height (in pt) of the figure area next to a caption on a scanned page.
MIN_SCAN_GAP = 80

#: Long edge (in pixels) of a rendered figure crop, and the dpi limits.
CROP_PIXELS = 1600
CROP_DPI = (150, 400)

#: Characters that OCR reads instead of a digit (``Fig. I.`` for ``Fig. 1.``).
OCR_DIGITS = {"1": "1Il|", "0": "0Oo"}

#: After a figure number: a panel letter only after a real digit, and no letter
#: after a look-alike of a digit (``Fig. In this`` is no figure 1).
NUMBER_END = r"(?![0-9])(?:(?<=[0-9])[a-z]?|(?<=[Il|Oo])(?![A-Za-z]))"


#: A line starting a caption of any figure (see :func:`find_caption_rects`).
ANY_CAPTION = re.compile(
    r"^[ \t]*(?:Fig(?:ure)?s?\.?|FIG(?:URE)?S?\.?)\s*"
    r"(?P<figure>S?\s*[0-9][0-9Il|Oo]*|S?\s*[Il|][0-9Il|Oo]*)"
    + NUMBER_END
    + r"[ \t]*(?P<after>.?)",
    re.MULTILINE,
)

#: OCR look-alikes of digits in figure numbers (see :data:`OCR_DIGITS`).
_DIGITS = str.maketrans("Il|Oo", "11100")


def _line_text(line):
    """Text of a line of ``page.get_text("dict")``."""
    return "".join(span["text"] for span in line["spans"])


def _text_blocks(page):
    """Text blocks of a page as lists of ``(text, rect)``, one per line."""
    return [
        [(_line_text(line), pymupdf.Rect(line["bbox"])) for line in block["lines"]]
        for block in page.get_text("dict")["blocks"]
        if block["type"] == 0
    ]


def _is_running_text(texts):
    """Whether the lines of a block are running text (several lines, most of them long)."""
    return len(texts) >= 3 and sum(len(text.strip()) > 40 for text in texts) >= 2


def running_text_rects(page):
    """Rectangles of the lines of running text on a page (paragraphs, not labels)."""
    return [
        rect
        for block in _text_blocks(page)
        if _is_running_text([text for text, _ in block])
        for _, rect in block
    ]


def _top_lines(page):
    """Text lines in the top band of a page as ``(text without digits, rect)``."""
    band = pymupdf.Rect(page.rect)
    band.y1 = page.rect.y0 + HEAD_FRACTION * page.rect.height
    lines = []
    for block in page.get_text("dict", clip=band)["blocks"]:
        for line in block.get("lines", []):
            key = re.sub(r"[\d\s]", "", _line_text(line))
            if len(key) >= 4:
                lines.append((key, pymupdf.Rect(line["bbox"])))
    return lines


def running_heads(page):
    r"""
    Rectangles of the running heads of a page: lines in the top band that repeat
    (ignoring page numbers) at the same height on one of the two pages before or after.

    EXAMPLES::

        >>> doc = pymupdf.open()
        >>> for number in range(3):
        ...     page = doc.new_page(width=300, height=400)
        ...     _ = page.insert_text((50, 30), f"J. Electroanal. Chem. {number + 100}", fontsize=8)
        ...     _ = page.insert_text((50, 50), ["E / V", "j / mA", "t / s"][number], fontsize=8)
        >>> [round(rect.y1) for rect in running_heads(doc[1])]
        [32]

    """
    doc = page.parent
    others = []
    for number in range(page.number - 2, page.number + 3):
        if number != page.number and 0 <= number < doc.page_count:
            others += _top_lines(doc[number])
    return [
        rect
        for key, rect in _top_lines(page)
        if any(key == other and abs(rect.y0 - box.y0) <= 3 for other, box in others)
    ]


def header_limit(page):
    """The lower edge of the running head zone at the top of a page."""
    return page.rect.y0 + HEADER_FRACTION * page.rect.height


def find_caption_rects(page):
    r"""
    Return ``(figure, rect)`` of every likely figure caption on a page.

    A caption starts a line with ``Fig. N`` or ``Figure N`` followed by punctuation,
    a capital letter or the end of the line (see :func:`find_figure_captions`). The
    rectangle spans from that line to the end of its text block.

    EXAMPLES::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> _ = page.insert_text((50, 100), "As Fig. 2 shows, the peak shifts.")
        >>> _ = page.insert_text((50, 300), "Figure S1. A voltammogram.")
        >>> [(figure, round(rect.y1)) for figure, rect in find_caption_rects(page)]
        [('S1', 303)]

    """
    found = []
    for block in _text_blocks(page):
        text = "\n".join(line for line, _ in block)
        for match in ANY_CAPTION.finditer(text):
            after = match.group("after")
            if not (after in ".:|(" or after.isupper()):
                continue
            index = text.count("\n", 0, match.start())
            rect = pymupdf.Rect(block[index][1])
            for _, line_rect in block[index + 1 :]:
                rect |= line_rect
            number = re.sub(r"\s", "", match.group("figure"))
            found.append((number.translate(_DIGITS), rect))
    return found


def _is_white_box(drawing):
    """Whether a drawing is a filled white shape without outline (a background)."""
    return drawing.get("color") is None and drawing.get("fill") in (
        (1.0, 1.0, 1.0),
        (1, 1, 1),
    )


def find_graphics(page):
    r"""
    Return the rectangles of the images and of the clusters of vector drawings on a page.

    White background boxes, page frames and graphics smaller than
    :data:`MIN_GRAPHIC_SIZE` are skipped.

    EXAMPLES::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> _ = page.draw_rect(pymupdf.Rect(50, 60, 250, 200), color=(0, 0, 0))
        >>> _ = page.draw_rect(pymupdf.Rect(0, 0, 300, 400), fill=(1, 1, 1), color=None)
        >>> _ = page.draw_line((10, 300), (20, 300))
        >>> [[round(v) for v in rect] for rect in find_graphics(page)]
        [[50, 60, 250, 200]]

    """
    area = page.rect
    rects = [pymupdf.Rect(info["bbox"]) & area for info in page.get_image_info()]
    drawings = [d for d in page.get_drawings() if not _is_white_box(d)]
    if drawings:
        for rect in page.cluster_drawings(drawings=drawings):
            rect = pymupdf.Rect(rect) & area
            if rect.get_area() < PAGE_FRACTION * area.get_area():
                rects.append(rect)
    return [
        rect
        for rect in rects
        if rect.width >= MIN_GRAPHIC_SIZE and rect.height >= MIN_GRAPHIC_SIZE
    ]


def is_scanned_page(page):
    r"""
    Return whether images cover most of a page (one image, or a scan stored in strips).

    EXAMPLES::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> is_scanned_page(page)
        False
        >>> pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4))
        >>> pixmap.clear_with(255)
        >>> _ = page.insert_image(page.rect, stream=pixmap.tobytes("png"))
        >>> is_scanned_page(page)
        True

    """
    covered = sum(
        (pymupdf.Rect(info["bbox"]) & page.rect).get_area()
        for info in page.get_image_info()
    )
    return covered >= PAGE_FRACTION * page.rect.get_area()


def _overlap(a0, a1, b0, b1):
    """Length of the overlap of two intervals (negative if they are apart)."""
    return min(a1, b1) - max(a0, b0)


def _relation(graphic, caption):
    """Return ``(gap, position)`` of a graphic relative to a caption, or ``None``."""
    if graphic.intersects(caption + (1, 1, -1, -1)):
        return None
    if _overlap(graphic.x0, graphic.x1, caption.x0, caption.x1) > 0:
        if graphic.y1 <= caption.y0 + 5:
            return caption.y0 - graphic.y1, "above"
        if graphic.y0 >= caption.y1 - 5:
            return graphic.y0 - caption.y1, "below"
    if _overlap(graphic.y0, graphic.y1, caption.y0, caption.y1) > 0:
        return max(caption.x0 - graphic.x1, graphic.x0 - caption.x1), "side"
    return None


def _is_blocked(graphic, caption, position, running_text):
    """Whether running text lies between a graphic and the caption above or below it."""
    if position == "side":
        return False
    x0, x1 = max(graphic.x0, caption.x0), min(graphic.x1, caption.x1)
    y0, y1 = (
        (graphic.y1, caption.y0) if position == "above" else (caption.y1, graphic.y0)
    )
    return any(
        _overlap(r.x0, r.x1, x0, x1) > 0 and r.y0 >= y0 - 1 and r.y1 <= y1 + 1
        for r in running_text
    )


def _nearest_caption(graphic, captions, running_text):
    """
    Return ``(score, index, gap, position)`` of the caption nearest to a graphic.

    Returns ``None`` if no caption is related to the graphic.
    """
    candidates = []
    for index, (_, caption) in enumerate(captions):
        relation = _relation(graphic, caption)
        if relation is None or _is_blocked(graphic, caption, relation[1], running_text):
            continue
        gap, position = relation
        candidates.append((gap + POSITION_PENALTY[position], index, gap, position))
    return min(candidates, default=None)


def _assign_graphics(page, captions, running_text):
    """
    Assign every graphic to its nearest caption.

    Returns a dictionary mapping the index of a caption to a list of
    ``(gap, position, rect)``. Graphics in the running head, backgrounds behind
    running text and graphics separated from a caption by running text are skipped.
    """
    header = header_limit(page)
    owner = {}
    for graphic in find_graphics(page):
        if graphic.y1 <= header or sum(r in graphic for r in running_text) >= 2:
            continue
        nearest = _nearest_caption(graphic, captions, running_text)
        if nearest:
            _, index, gap, position = nearest
            owner.setdefault(index, []).append((gap, position, graphic))
    return owner


def _body_font_size(page):
    """Return the font size of most characters on a page (the running text)."""
    counts = {}
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                size = round(span["size"], 1)
                counts[size] = counts.get(size, 0) + len(span["text"].strip())
    return max(counts, key=counts.get) if counts else 0


def _is_label(line, text, body_size):
    """Whether a text line can be an axis label, tick value or panel letter."""
    if not text or len(text) > MAX_LABEL_CHARS:
        return False
    size = max(span["size"] for span in line["spans"])
    return len(text) <= SHORT_LABEL_CHARS or size < 0.95 * body_size


def _label_lines(page):
    """
    Yield ``(rect, rotated)`` of the text lines of a page that can be labels.

    ``rotated`` is true for lines that do not run horizontally (y axis titles).
    """
    header = header_limit(page)
    heads = running_heads(page)
    body_size = _body_font_size(page)
    for block in page.get_text("dict")["blocks"]:
        lines = block.get("lines", [])
        texts = [_line_text(line).strip() for line in lines]
        if _is_running_text(texts):
            continue
        for line, text in zip(lines, texts):
            rect = pymupdf.Rect(line["bbox"])
            if (
                rect.y1 > header
                and not any(rect.intersects(head) for head in heads)
                and _is_label(line, text, body_size)
            ):
                yield rect, abs(line["dir"][1]) > 0.5


def _add_labels(page, region, captions):
    """
    Extend a figure region by the text labels next to it.

    A second pass adds rotated labels (y axis titles) that are printed beyond
    the tick labels found in the first pass.
    """
    dx, dy = LABEL_MARGIN
    labels = [
        (rect, rotated)
        for rect, rotated in _label_lines(page)
        if not any(rect.intersects(caption) for caption in captions)
    ]
    extended = pymupdf.Rect(region)
    for only_rotated in (False, True):
        zone = extended + (-dx, -dy, dx, dy)
        for rect, rotated in labels:
            centre = pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)
            if centre in zone and (rotated or not only_rotated):
                extended |= rect
    return extended


def _clear_caption(region, caption):
    """Shrink a region so that it does not reach into the caption above or below it."""
    if _overlap(region.x0, region.x1, caption.x0, caption.x1) <= 0:
        return region
    if region.y0 < caption.y0 < region.y1:
        region.y1 = caption.y0
    if region.y0 < caption.y1 < region.y1:
        region.y0 = caption.y1
    return region


def _scan_region(page, caption, obstacles):
    """
    Return ``(rect, position)`` of the figure next to a caption on a scanned page.

    The figure is the gap between the caption and the nearest running text or
    other caption above (or below) it, in the column of the caption.
    """
    half = page.rect.width / 2
    if caption.width >= 0.6 * page.rect.width:
        x0, x1 = page.rect.x0, page.rect.x1
    elif caption.x1 <= half + 20:
        x0, x1 = page.rect.x0, half
    else:
        x0, x1 = half, page.rect.x1
    column = [
        r
        for r in obstacles
        if _overlap(r.x0, r.x1, x0, x1) > 0 and not r.intersects(caption)
    ]
    top = max([r.y1 for r in column if r.y1 <= caption.y0] + [page.rect.y0])
    if caption.y0 - top >= MIN_SCAN_GAP:
        return pymupdf.Rect(x0, top, x1, caption.y0), "scan, above"
    bottom = min([r.y0 for r in column if r.y0 >= caption.y1] + [page.rect.y1])
    if bottom - caption.y1 >= MIN_SCAN_GAP:
        return pymupdf.Rect(x0, caption.y1, x1, bottom), "scan, below"
    return None, "scan without a gap next to the caption"


def locate_figure(page, figure):
    r"""
    Locate a figure on the page of its caption.

    Returns ``(rect, position)``, where ``position`` says where the figure is
    relative to its caption (``above``, ``below``, ``side`` or combinations, prefixed
    with ``scan,`` for scanned pages), or ``(None, reason)``.

    Every image and cluster of vector drawings is assigned to the nearest caption
    on the page; the figure is the union of the graphics of its caption plus the
    text labels next to them (axis labels, tick values, panel letters). On a scanned
    page, the figure is the gap between the caption and the running text.

    EXAMPLES::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> _ = page.draw_rect(pymupdf.Rect(50, 60, 250, 200), color=(0, 0, 0))
        >>> _ = page.insert_text((135, 215), "E / V", fontsize=6)
        >>> _ = page.insert_text((50, 245), "Fig. 1. A voltammogram of Pt(111).", fontsize=8)
        >>> rect, position = locate_figure(page, "1")
        >>> position, [round(v) for v in rect]
        ('above', [46, 56, 254, 221])
        >>> locate_figure(page, "2")
        (None, 'no caption on this page')

    """
    captions = find_caption_rects(page)
    ours = [i for i, (fig, _) in enumerate(captions) if fig.upper() == figure.upper()]
    if not ours:
        return None, "no caption on this page"
    running_text = running_text_rects(page)

    if is_scanned_page(page):
        others = [rect for i, (_, rect) in enumerate(captions) if i not in ours]
        return _scan_region(page, captions[ours[0]][1], running_text + others)

    owner = _assign_graphics(page, captions, running_text)
    for index in ours:
        assigned = owner.get(index, [])
        if not assigned or min(gap for gap, _, _ in assigned) > MAX_CAPTION_GAP:
            continue
        region = pymupdf.Rect(assigned[0][2])
        for _, _, rect in assigned[1:]:
            region |= rect
        region = _add_labels(page, region, [rect for _, rect in captions])
        region = _clear_caption(region + (-4, -4, 4, 4), captions[index][1])
        positions = "+".join(sorted({position for _, position, _ in assigned}))
        return region & page.rect, positions
    return None, "no graphic next to the caption"


def render_figure(pdf_path, page, figure, outdir):
    r"""
    Render the figure ``figure`` on page ``page`` (counted from 1) of a PDF as PNG.

    The figure is located with :func:`locate_figure` and rendered with a resolution
    that gives :data:`CROP_PIXELS` on its long edge, so that axis labels stay
    legible. Returns ``(path, position)``, or ``(None, reason)`` if the figure was
    not found on the page.

    EXAMPLES::

        >>> import tempfile
        >>> from pathlib import Path
        >>> with tempfile.TemporaryDirectory() as tmp:
        ...     pdf = Path(tmp) / "paper.pdf"
        ...     doc = pymupdf.open()
        ...     page = doc.new_page(width=300, height=400)
        ...     _ = page.draw_rect(pymupdf.Rect(50, 60, 250, 200), color=(0, 0, 0))
        ...     _ = page.insert_text((50, 245), "Fig. 1. A voltammogram.", fontsize=8)
        ...     doc.save(pdf)
        ...     doc.close()
        ...     path, position = render_figure(pdf, 1, "1", tmp)
        ...     path.name, position
        ('paper_f1.png', 'above')

    """
    with pymupdf.open(str(pdf_path)) as doc:
        rect, position = locate_figure(doc[page - 1], figure)
        if rect is None:
            return None, position
        dpi = 72 * CROP_PIXELS / max(rect.width, rect.height)
        dpi = min(max(dpi, CROP_DPI[0]), CROP_DPI[1])
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        image = outdir / f"{Path(pdf_path).stem}_f{figure.lower()}.png"
        doc[page - 1].get_pixmap(dpi=round(dpi), clip=rect).save(str(image))
    return image, position
