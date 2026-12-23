r"""
Locate figures on the pages of publication PDFs and render them as images.

A figure is found next to its caption: every image and every cluster of vector
drawings on the page of the caption is assigned to the nearest caption, and the
figure is the union of the graphics of its caption plus the labels next to them
(axis titles, tick values, panel letters, legends), whether they are text or text
set as outlines. The crop shows the whole figure with all panels: a crop that holds
a bit more (running text, a neighbouring figure) is preferred to one that misses a
label. On scanned pages, which consist of images only, the figure is the gap between
the caption and the running text.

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

#: Rounds of adding labels printed beyond the tick values at the sides of a figure
#: (y axis titles, panel letters), see :func:`_add_labels`.
LABEL_ROUNDS = 3

#: Lines with letters in the font of the running text on one baseline that make
#: a row of running text set word by word (see :func:`_word_rows`).
MIN_ROW_WORDS = 4

#: A text line that is a panel letter: ``a``, ``(b)``, ``c)``.
PANEL_LETTER = re.compile(r"^\(?[A-Za-z]\)?$")

#: Drawing clusters smaller than a graphic are labels set as outlines (tick values,
#: titles, panel letters without a text layer), unless they are longer than this
#: (in pt) or thinner than :data:`MIN_GLYPH_SIZE` (rules, tick marks).
MAX_GLYPH_SIZE = 150
MIN_GLYPH_SIZE = 1


#: Text lines longer than this are never labels.
MAX_LABEL_CHARS = 60

#: Labels up to this length may be set in the font size of the running text.
SHORT_LABEL_CHARS = 15

#: Smallest height (in pt) of the figure area next to a caption on a scanned page.
MIN_SCAN_GAP = 80

#: Largest vertical gap (in pt) between two captions of a scanned page that are
#: set as one block below (or above) the figures they describe side by side.
MAX_CAPTION_BLOCK_GAP = 20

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
    rects = [pymupdf.Rect(info["bbox"]) & page.rect for info in page.get_image_info()]
    return [rect for rect in rects + _drawing_clusters(page) if _is_graphic(rect)]


def _is_graphic(rect):
    """Whether a rectangle is large enough to be a graphic (see :data:`MIN_GRAPHIC_SIZE`)."""
    return rect.width >= MIN_GRAPHIC_SIZE and rect.height >= MIN_GRAPHIC_SIZE


def _drawing_clusters(page):
    """Rectangles of the clusters of vector drawings, without backgrounds and frames."""
    drawings = [d for d in page.get_drawings() if not _is_white_box(d)]
    if not drawings:
        return []
    clusters = [
        pymupdf.Rect(rect) & page.rect
        for rect in page.cluster_drawings(drawings=drawings)
    ]
    return [
        rect
        for rect in clusters
        if rect.get_area() < PAGE_FRACTION * page.rect.get_area()
    ]


def glyph_clusters(page):
    r"""
    Return the rectangles of the small drawing clusters on a page that can be labels.

    Some PDFs set the text of a figure as outlines: every tick value, axis title or
    panel letter is then a small cluster of vector drawings without a text layer.
    Clusters that are no graphic (see :func:`find_graphics`) count as such labels
    unless they are long rules or hairlines (see :data:`MAX_GLYPH_SIZE`).

    EXAMPLES::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> _ = page.draw_rect(pymupdf.Rect(50, 60, 250, 200), color=(0, 0, 0))
        >>> _ = page.draw_rect(pymupdf.Rect(30, 100, 38, 140), color=(0, 0, 0))
        >>> _ = page.draw_line((20, 300), (280, 300))
        >>> [[round(v) for v in rect] for rect in glyph_clusters(page)]
        [[30, 100, 38, 140]]

    """
    return [
        rect
        for rect in _drawing_clusters(page)
        if not _is_graphic(rect)
        and MIN_GLYPH_SIZE <= min(rect.width, rect.height)
        and max(rect.width, rect.height) <= MAX_GLYPH_SIZE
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


def _is_outer_label(line, text, body_size):
    """
    Whether a label can be printed beyond the tick values: a y axis title (not
    running horizontally), a panel letter, or text smaller than the running text.

    Words of running text that pdfminer splits into short lines are none of these,
    so that the crop does not creep along them (see :func:`_add_labels`).
    """
    size = max(span["size"] for span in line["spans"])
    return (
        abs(line["dir"][1]) > 0.5
        or PANEL_LETTER.match(text) is not None
        or size < 0.95 * body_size
    )


def _word_rows(lines, body_size):
    """
    Return the indices of the lines that are words of running text split into one
    line per word: all horizontal lines in the font size of the running text on a
    baseline with at least :data:`MIN_ROW_WORDS` words of two letters or more (a row
    of panel letters is no running text).
    """
    rows = {}
    for index, (line, text) in enumerate(lines):
        size = max(span["size"] for span in line["spans"])
        if abs(line["dir"][1]) <= 0.5 and size >= 0.95 * body_size:
            word = re.search("[A-Za-z]{2}", text) is not None
            rows.setdefault(round(line["bbox"][3]), []).append((index, word))
    words = set()
    for baseline, row in rows.items():
        row = row + rows.get(baseline - 1, []) + rows.get(baseline + 1, [])
        if sum(word for _, word in row) >= MIN_ROW_WORDS:
            words.update(index for index, _ in row)
    return words


def _label_lines(page):
    """
    Yield ``(rect, outer)`` of the text lines of a page that can be labels.

    Lines of running text are skipped, also when every word is a line of its own
    (see :func:`_word_rows`). ``outer`` is true for labels that can be printed
    beyond the tick values (see :func:`_is_outer_label`).

    EXAMPLES:

    Words of running text set one by one are no labels, the tick values are::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> for y in (100, 112, 124):
        ...     for x, word in zip((40, 80, 120, 160), "words set one by".split()):
        ...         _ = page.insert_text((x, y), word, fontsize=9)
        >>> for x, tick in zip((40, 80, 120, 160), ("0.0", "0.2", "0.4", "0.6")):
        ...     _ = page.insert_text((x, 300), tick, fontsize=9)
        >>> [round(rect.y1) for rect, _ in _label_lines(page)]
        [303, 303, 303, 303]

    """
    header = header_limit(page)
    heads = running_heads(page)
    body_size = _body_font_size(page)
    lines = []
    for block in page.get_text("dict")["blocks"]:
        block_lines = block.get("lines", [])
        texts = [_line_text(line).strip() for line in block_lines]
        if not _is_running_text(texts):
            lines += zip(block_lines, texts)
    words = _word_rows(lines, body_size)
    for index, (line, text) in enumerate(lines):
        rect = pymupdf.Rect(line["bbox"])
        if (
            index not in words
            and rect.y1 > header
            and not any(rect.intersects(head) for head in heads)
            and _is_label(line, text, body_size)
        ):
            yield rect, _is_outer_label(line, text, body_size)


def _centre(rect):
    """The centre of a rectangle."""
    return pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)


def _labels(page, blocked, others):
    """
    Return ``(rect, outer)`` of the labels on a page: text lines (see
    :func:`_label_lines`) and text set as outlines (see :func:`glyph_clusters`,
    all of them ``outer``).

    Labels that touch a rectangle of ``blocked`` (captions, running text) and labels
    inside a rectangle of ``others`` (the graphics of other figures) are skipped.
    """
    header = header_limit(page)
    heads = running_heads(page)
    glyphs = [
        (rect, True)
        for rect in glyph_clusters(page)
        if rect.y1 > header and not any(rect.intersects(head) for head in heads)
    ]
    return [
        (rect, outer)
        for rect, outer in list(_label_lines(page)) + glyphs
        if not any(rect.intersects(other) for other in blocked)
        and not any(_centre(rect) in other for other in others)
    ]


def _add_labels(region, labels):
    """
    Extend a figure region by the labels next to it.

    The first round adds all labels within :data:`LABEL_MARGIN` of the graphics:
    tick values, axis titles, legends. Further rounds (:data:`LABEL_ROUNDS`) add the
    outer labels printed beyond those at the sides (y axis titles and panel letters
    left of the tick values). They do not extend the region up or down, so that the
    crop does not creep along a column of short lines (line numbers in the margin).
    """
    dx, dy = LABEL_MARGIN
    extended = pymupdf.Rect(region)
    zone = extended + (-dx, -dy, dx, dy)
    for rect, _ in labels:
        if _centre(rect) in zone:
            extended |= rect
    for _ in range(LABEL_ROUNDS):
        zone = extended + (-dx, 0, dx, 0)
        for rect, outer in labels:
            if outer and _centre(rect) in zone:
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


def _beyond_caption(rect, region, caption):
    """
    Whether a label lies on the far side of the caption below (or above) a figure
    region, such as a line of the caption that is a text block of its own.

    EXAMPLES::

        >>> region = pymupdf.Rect(50, 60, 250, 200)
        >>> caption = pymupdf.Rect(50, 240, 250, 250)
        >>> _beyond_caption(pymupdf.Rect(50, 252, 80, 260), region, caption)
        True
        >>> _beyond_caption(pymupdf.Rect(120, 205, 150, 212), region, caption)
        False

    """
    if _overlap(rect.x0, rect.x1, caption.x0, caption.x1) <= 0:
        return False
    if caption.y0 >= region.y1 - 5:
        return rect.y0 >= caption.y0 - 1
    if caption.y1 <= region.y0 + 5:
        return rect.y1 <= caption.y1 + 1
    return False


def _caption_block(caption, others):
    """
    Return the union of a caption and the other captions stacked directly above
    or below it, and the captions that are not part of it.

    Scanned papers often print the plots of several figures side by side and
    their captions one below the other (Fig. 1, Fig. 2, Fig. 3). Each caption of
    such a block describes a plot in the gap next to the block.

    EXAMPLES::

        >>> first = pymupdf.Rect(50, 580, 410, 600)
        >>> second = pymupdf.Rect(50, 610, 320, 620)
        >>> elsewhere = pymupdf.Rect(50, 100, 400, 120)
        >>> block, rest = _caption_block(second, [first, elsewhere])
        >>> [round(v) for v in block], rest == [elsewhere]
        ([50, 580, 410, 620], True)

    """
    block = pymupdf.Rect(caption)
    rest = list(others)
    grown = True
    while grown:
        grown = False
        for other in rest:
            gap = max(other.y0 - block.y1, block.y0 - other.y1)
            if (
                gap <= MAX_CAPTION_BLOCK_GAP
                and _overlap(other.x0, other.x1, block.x0, block.x1) > 0
            ):
                block |= other
                rest.remove(other)
                grown = True
                break
    return block, rest


def _scan_region(page, caption, obstacles):
    """
    Return ``(rect, position)`` of the figure next to a caption on a scanned page.

    The figure is the gap between the caption and the nearest running text or
    other caption above (or below) it, in the column of the caption. Pass the
    whole block of stacked captions (see :func:`_caption_block`) as ``caption``.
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
    labels next to them (axis titles, tick values, panel letters, legends), as text
    or as outlines (see :func:`_add_labels`), up to the caption. On a scanned page,
    the figure is the gap between the caption and the running text. Captions
    stacked one below the other share the gap next to the block.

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

    Labels set as outlines (small drawings) belong to the figure, also the panel
    letter left of the y axis title, which is left of the tick values::

        >>> page = pymupdf.open().new_page(width=300, height=400)
        >>> _ = page.draw_rect(pymupdf.Rect(60, 60, 200, 180), color=(0, 0, 0))
        >>> def glyph(x0, y0, x1, y1):
        ...     _ = page.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=(0, 0, 0), fill=(0, 0, 0))
        >>> for y in (60, 100, 140, 180):
        ...     glyph(48, y - 3, 54, y + 3)  # tick values
        >>> glyph(36, 100, 42, 140)  # y axis title
        >>> glyph(22, 60, 32, 72)  # panel letter
        >>> glyph(110, 195, 150, 203)  # x axis title
        >>> _ = page.insert_text((50, 245), "Fig. 5. A voltammogram of Au(111).", fontsize=8)
        >>> rect, position = locate_figure(page, "5")
        >>> position, [round(v) for v in rect]
        ('above', [18, 53, 204, 207])

    Running text set word by word next to a figure is no label, not even a word
    that looks like a panel letter::

        >>> page = pymupdf.open().new_page(width=400, height=400)
        >>> _ = page.draw_rect(pymupdf.Rect(220, 60, 380, 180), color=(0, 0, 0))
        >>> for y in range(70, 190, 11):
        ...     for x, word in zip((40, 80, 120, 160, 196), "the peaks shift to a".split()):
        ...         _ = page.insert_text((x, y), word, fontsize=9)
        >>> _ = page.insert_text((220, 205), "E / V", fontsize=6)
        >>> _ = page.insert_text((220, 225), "Fig. 1. A voltammogram of Pt(111).", fontsize=8)
        >>> rect, position = locate_figure(page, "1")
        >>> position, [round(v) for v in rect]
        ('above', [216, 56, 384, 211])

    On a scanned page with the plots of three figures side by side and their
    captions one below the other, each figure gets the gap above the captions::

        >>> page = pymupdf.open().new_page(width=468, height=684)
        >>> pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4))
        >>> pixmap.clear_with(255)
        >>> _ = page.insert_image(page.rect, stream=pixmap.tobytes("png"))
        >>> text = "The voltammograms of the three faces differ in the underpotential range."
        >>> for y in range(100, 330, 12):
        ...     _ = page.insert_text((48, y), text, fontsize=10)
        >>> captions = (
        ...     "Fig. 1. Charging curves up to various potentials for Cu(111), 1 M NaOH.",
        ...     "Fig. 2. Charging curves for Cu(110).",
        ...     "Fig. 3. Charging curves for Cu(100).",
        ... )
        >>> for y, caption in zip((595, 622, 639), captions):
        ...     _ = page.insert_text((48, y), caption, fontsize=9)
        >>> for figure in "123":
        ...     rect, position = locate_figure(page, figure)
        ...     print(figure, position, [round(v) for v in rect])
        1 scan, above [0, 331, 468, 585]
        2 scan, above [0, 331, 468, 585]
        3 scan, above [0, 331, 468, 585]

    """
    captions = find_caption_rects(page)
    ours = [i for i, (fig, _) in enumerate(captions) if fig.upper() == figure.upper()]
    if not ours:
        return None, "no caption on this page"
    running_text = running_text_rects(page)

    if is_scanned_page(page):
        others = [rect for i, (_, rect) in enumerate(captions) if i not in ours]
        block, others = _caption_block(captions[ours[0]][1], others)
        return _scan_region(page, block, running_text + others)

    owner = _assign_graphics(page, captions, running_text)
    for index in ours:
        assigned = owner.get(index, [])
        if not assigned or min(gap for gap, _, _ in assigned) > MAX_CAPTION_GAP:
            continue
        region = pymupdf.Rect(assigned[0][2])
        for _, _, rect in assigned[1:]:
            region |= rect
        others = [
            rect
            for other, graphics in owner.items()
            if other not in ours
            for _, _, rect in graphics
        ]
        caption = captions[index][1]
        labels = [
            (rect, outer)
            for rect, outer in _labels(
                page, [rect for _, rect in captions] + running_text, others
            )
            if not _beyond_caption(rect, region, caption)
        ]
        region = _add_labels(region, labels)
        region = _clear_caption(region + (-4, -4, 4, 4), caption)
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
