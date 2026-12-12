r"""
Read the axis labels of a figure from the text layer of a PDF.

Figures in recent publisher PDFs are often vector graphics with their axis titles,
tick values and legends as real text. This module joins the characters inside a
figure (located with :func:`echemdb_ecdata.pdffigures.locate_figure`) into labels,
with ``^`` for superscripts and ``_`` for subscripts (``j (mA cm^-2)``,
``E / V_RHE``), and groups them into axes: a row of at least three numbers is
an x axis, a column a y axis, and the nearest title and panel letter are
assigned to them. Figures without a text layer (raster images, scans) give
nothing.

EXAMPLES::

    >>> import tempfile
    >>> from pathlib import Path
    >>> with tempfile.TemporaryDirectory() as tmp:
    ...     pdf = Path(tmp) / "paper.pdf"
    ...     doc = pymupdf.open()
    ...     page = doc.new_page(width=300, height=400)
    ...     _ = page.draw_rect(pymupdf.Rect(60, 60, 250, 200), color=(0, 0, 0))
    ...     for i, tick in enumerate(["0.0", "0.5", "1.0"]):
    ...         _ = page.insert_text((60 + 90 * i, 210), tick, fontsize=6)
    ...     for i, tick in enumerate(["-1", "0", "1"]):
    ...         _ = page.insert_text((48, 200 - 65 * i), tick, fontsize=6)
    ...     _ = page.insert_text((120, 222), "E / V vs. RHE", fontsize=6)
    ...     _ = page.insert_text((40, 160), "j / mA cm", fontsize=6, rotate=90)
    ...     _ = page.insert_text((38, 132), "-2", fontsize=4, rotate=90)
    ...     _ = page.insert_text((50, 245), "Fig. 1. A voltammogram of Pt(111).", fontsize=8)
    ...     doc.save(pdf)
    ...     doc.close()
    ...     labels = read_axis_labels(pdf, 1, "1")
    >>> for line in format_axis_labels(labels):
    ...     print(line)
    - panel ?: x `E / V vs. RHE`, ticks 0.0, 0.5, 1.0; y `j / mA cm^-2`, ticks -1, 0, 1
    >>> labels["panels"][0]["y"]["ticks"], labels["panels"][0]["y"]["positions"]
    (['-1', '0', '1'], [197.67, 132.67, 67.67])

"""

# ********************************************************************
#  This file is part of echemdb-ecdata.
#
#        Copyright (C) 2026 Albert Engstfeld
#
#  echemdb-ecdata is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  echemdb-ecdata is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with echemdb-ecdata. If not, see <https://www.gnu.org/licenses/>.
# ********************************************************************
import re

import pymupdf

from echemdb_ecdata.pdffigures import (
    find_caption_rects,
    header_limit,
    is_scanned_page,
    locate_figure,
    running_heads,
    running_text_rects,
)

#: Text directions of labels (horizontal, rotated by 90 degrees either way, upside down).
DIRECTIONS = ((1, 0), (0, -1), (0, 1), (-1, 0))

#: Gap (in font sizes) that splits the characters of a span into separate labels.
CHAR_GAP = 0.5

#: Largest gap (in font sizes) between two pieces of the same label, and between
#: two numbers (tick values close together must not merge).
WORD_GAP = 0.6
NUMBER_GAP = 0.2

#: Largest baseline shift (in font sizes) of a super- or subscript.
SCRIPT_BASE = 0.8

#: A smaller span shifted by this fraction of the font size is a super- or subscript.
SCRIPT_SHIFT = 0.15

#: Tick values of one axis are aligned within this fraction of the font size.
TICK_ALIGNMENT = 0.5

#: More numbers in a row or column are not tick values (line numbers of a preprint).
MAX_TICKS = 15

#: Largest distance (in font sizes) of an axis title from its tick values.
TITLE_DISTANCE = 4

#: Largest distance (in points) of a panel letter from its axes.
PANEL_DISTANCE = 40

UNMAPPED = "�"
NUMBER = re.compile(r"^[-+]?(\d+([.,]\d*)?|[.,]\d+)$")
PANEL = re.compile(r"^\(?([a-hA-H])(\)\s*|\)?$)")


def _dot(a, b):
    """Scalar product of two 2-vectors."""
    return a[0] * b[0] + a[1] * b[1]


def _runs(span, direction, up):
    """Split a span of ``page.get_text("rawdict")`` into runs of characters at gaps."""
    runs, run = [], []
    for char in span["chars"]:
        box = pymupdf.Rect(char["bbox"])
        start, end = sorted(_dot(p, direction) for p in (box.tl, box.br))
        if run and start - run[-1]["end"] > CHAR_GAP * span["size"]:
            runs.append(run)
            run = []
        run.append({"c": char["c"], "start": start, "end": end, "bbox": box})
    if run:
        runs.append(run)
    for run in runs:
        bbox = pymupdf.Rect(run[0]["bbox"])
        for char in run[1:]:
            bbox |= char["bbox"]
        yield {
            "dir": direction,
            "base": _dot(span["origin"], up),
            "start": run[0]["start"],
            "end": run[-1]["end"],
            "size": span["size"],
            "text": "".join(char["c"] for char in run),
            "bbox": bbox,
        }


def _pieces(page, rect):
    """Runs of characters inside ``rect`` that are not captions, running text or heads."""
    excluded = [caption for _, caption in find_caption_rects(page)]
    excluded += running_text_rects(page) + running_heads(page)
    header = header_limit(page)
    for block in page.get_text("rawdict", clip=rect)["blocks"]:
        for line in block.get("lines", []):
            direction = tuple(round(d) for d in line["dir"])
            if direction not in DIRECTIONS:
                continue
            up = (direction[1], -direction[0])
            for span in line["spans"]:
                for piece in _runs(span, direction, up):
                    if (
                        piece["text"].strip()
                        and piece["bbox"].y1 > header
                        and not any(
                            piece["bbox"].intersects(other) for other in excluded
                        )
                    ):
                        yield piece


def _continues(group, piece):
    """Whether ``piece`` continues the label ``group`` (same baseline, small gap)."""
    main = max(group, key=lambda p: p["size"])
    last = group[-1]
    if last["dir"] != piece["dir"]:
        return False
    script = piece["size"] < 0.85 * main["size"] or last["size"] < 0.85 * main["size"]
    shift = SCRIPT_BASE if script else WORD_GAP
    if abs(piece["base"] - main["base"]) > shift * max(main["size"], piece["size"]):
        return False
    gap = piece["start"] - last["end"]
    numbers = NUMBER.match(last["text"].strip()) and NUMBER.match(piece["text"].strip())
    limit = NUMBER_GAP if numbers else WORD_GAP
    return -0.5 * main["size"] <= gap <= limit * main["size"]


def _label(group):
    """Text, direction, size and box of a group of pieces."""
    main = max(group, key=lambda p: p["size"])
    text, script = "", ""
    for piece in group:
        shift = piece["base"] - main["base"]
        mark = ""
        if (
            piece["size"] < 0.85 * main["size"]
            and abs(shift) > SCRIPT_SHIFT * main["size"]
        ):
            mark = "^" if shift > 0 else "_"
        if mark and mark != script:
            text += mark
        script = mark
        text += piece["text"]
    text = re.sub(f"[{UNMAPPED}−–](?=\\d)", "-", text)
    text = " ".join(text.replace(UNMAPPED, "?").split())
    bbox = pymupdf.Rect(group[0]["bbox"])
    for piece in group[1:]:
        bbox |= piece["bbox"]
    return {"text": text, "dir": main["dir"], "size": main["size"], "bbox": bbox}


def text_labels(page, rect):
    r"""
    Return the labels inside ``rect`` as dicts with ``text``, ``dir``, ``size`` and ``bbox``.

    Super- and subscripts are joined with ``^`` and ``_``; a minus sign without a
    Unicode mapping becomes ``-``, other unmapped glyphs ``?``.

    EXAMPLES::

        >>> page = pymupdf.open().new_page(width=200, height=100)
        >>> _ = page.insert_text((20, 50), "0.1 M H", fontsize=8)
        >>> _ = page.insert_text((47, 52), "2", fontsize=5)
        >>> _ = page.insert_text((50, 50), "SO", fontsize=8)
        >>> _ = page.insert_text((61, 52), "4", fontsize=5)
        >>> _ = page.insert_text((120, 50), "0.2", fontsize=8)
        >>> [label["text"] for label in text_labels(page, page.rect)]
        ['0.1 M H_2SO_4', '0.2']

    """
    groups = []
    for piece in sorted(_pieces(page, rect), key=lambda p: (p["dir"], p["start"])):
        for group in groups:
            if _continues(group, piece):
                group.append(piece)
                break
        else:
            groups.append([piece])
    return [_label(group) for group in groups]


def _centre(label, axis):
    """Centre of a label along ``axis`` (0 for x, 1 for y)."""
    box = label["bbox"]
    return (box.x0 + box.x1) / 2 if axis == 0 else (box.y0 + box.y1) / 2


def _split(labels, axis):
    """Split a row or column of numbers where the values turn or the spacing jumps."""
    labels = sorted(labels, key=lambda label: _centre(label, axis))
    parts, trend = [[labels[0]]], 0
    for previous, label in zip(labels, labels[1:]):
        step = _value(label) - _value(previous)
        if step == 0 or (trend and (step > 0) != (trend > 0)):
            parts.append([])
            step = 0
        trend = step
        parts[-1].append(label)
    return [piece for part in parts for piece in _split_gaps(part, axis)]


def _split_gaps(labels, axis):
    """Split a monotonic run of numbers where the spacing jumps (neighbouring panels)."""
    if len(labels) < 3:
        return [labels]
    gaps = [_centre(b, axis) - _centre(a, axis) for a, b in zip(labels, labels[1:])]
    typical = sorted(gaps)[len(gaps) // 2]
    parts = [[labels[0]]]
    for gap, label in zip(gaps, labels[1:]):
        if not 0.4 * typical <= gap <= 1.6 * typical:
            parts.append([])
        parts[-1].append(label)
    return parts


def _value(label):
    """Numeric value of a tick label."""
    return float(label["text"].replace(",", "."))


def _aligned(label, column):
    """Whether a number is aligned (left, right or centre) with a column of numbers."""
    tolerance = TICK_ALIGNMENT * label["size"]
    box = label["bbox"]
    return any(
        min(
            abs(box.x0 - other["bbox"].x0),
            abs(box.x1 - other["bbox"].x1),
            abs(_centre(label, 0) - _centre(other, 0)),
        )
        <= tolerance
        for other in column
    )


def _axes(numbers):
    """Group horizontal numbers into x axes (rows) and y axes (columns)."""
    rows = []
    for label in numbers:
        for row in rows:
            if (
                abs(row[0]["bbox"].y1 - label["bbox"].y1)
                <= TICK_ALIGNMENT * label["size"]
            ):
                row.append(label)
                break
        else:
            rows.append([label])
    rows = [part for row in rows for part in _split(row, 0) if len(part) >= 3]
    in_rows = {id(label) for row in rows for label in row}
    columns = []
    for label in numbers:
        if id(label) in in_rows:
            continue
        for column in columns:
            if _aligned(label, column):
                column.append(label)
                break
        else:
            columns.append([label])
    columns = [
        part for column in columns for part in _split(column, 1) if len(part) >= 3
    ]
    rows = [row for row in rows if len(row) <= MAX_TICKS]
    columns = [column for column in columns if len(column) <= MAX_TICKS]
    return [_axis("x", row) for row in rows] + [
        _axis("y", column[::-1]) for column in columns
    ]


def _axis(kind, labels):
    """An axis from its tick labels (y ticks from bottom to top), with the centre of every tick
    label along the axis (``positions``, PDF points on the page)."""
    bbox = pymupdf.Rect(labels[0]["bbox"])
    for label in labels[1:]:
        bbox |= label["bbox"]
    return {
        "kind": kind,
        "ticks": [label["text"] for label in labels],
        "positions": [
            round(_centre(label, 0 if kind == "x" else 1), 2) for label in labels
        ],
        "bbox": bbox,
    }


def _distance(a, b):
    """Shortest distance between two rectangles."""
    dx = max(a.x0 - b.x1, b.x0 - a.x1, 0)
    dy = max(a.y0 - b.y1, b.y0 - a.y1, 0)
    return (dx * dx + dy * dy) ** 0.5


def _match(items, targets, distance, limit):
    """Pair items with targets one to one, closest pairs first."""
    pairs = sorted(
        (distance(item, target), i, j)
        for i, item in enumerate(items)
        for j, target in enumerate(targets)
    )
    matched, used_items, used_targets = {}, set(), set()
    for dist, i, j in pairs:
        if dist <= limit(items[i]) and i not in used_items and j not in used_targets:
            matched[j] = i
            used_items.add(i)
            used_targets.add(j)
    return matched


def _title_distance(title, axis):
    """Distance of a title from an axis: horizontal titles for x, rotated ones for y axes."""
    if (title["dir"] == (1, 0)) == (axis["kind"] == "x"):
        return _distance(title["bbox"], axis["bbox"])
    return float("inf")


def _parallel(a, b):
    """Whether two axes of the same kind are in one row or column, or have the same extent."""
    if a["kind"] != b["kind"]:
        return False
    tolerance = 3
    box, other = a["bbox"], b["bbox"]
    same_x = abs(box.x0 - other.x0) <= tolerance and abs(box.x1 - other.x1) <= tolerance
    same_y = abs(box.y0 - other.y0) <= tolerance and abs(box.y1 - other.y1) <= tolerance
    return same_x or same_y


def _share_titles(axes):
    """Give untitled axes the title of the nearest parallel titled axis (stacked panels)."""
    titled = [axis for axis in axes if axis.get("title")]
    for axis in axes:
        if axis.get("title"):
            continue
        candidates = [
            (_distance(other["bbox"], axis["bbox"]), i)
            for i, other in enumerate(titled)
            if _parallel(axis, other)
        ]
        if candidates:
            axis["title"] = titled[min(candidates)[1]]["title"]
            axis["shared"] = True


def _assign_titles(axes, titles):
    """Set the titles of the axes; return the titles that were not used."""
    matched = _match(
        titles, axes, _title_distance, lambda title: TITLE_DISTANCE * title["size"]
    )
    for j, i in matched.items():
        axes[j]["title"] = titles[i]["text"]
    _share_titles(axes)
    used = set(matched.values())
    return [title for i, title in enumerate(titles) if i not in used]


def _panels(axes):
    """Pair every y axis with the nearest x axis; x axes without a y axis stay alone."""
    xs = [axis for axis in axes if axis["kind"] == "x"]
    panels = []
    for axis in axes:
        if axis["kind"] == "y":
            x = min(
                xs,
                key=lambda row, y=axis: _distance(row["bbox"], y["bbox"]),
                default=None,
            )
            panels.append({"x": x, "y": axis})
    panels += [
        {"x": axis, "y": None}
        for axis in xs
        if not any(panel["x"] is axis for panel in panels)
    ]
    return panels


def _panel_box(panel):
    """The rectangle spanned by the tick values of a panel."""
    return (panel["x"] or panel["y"])["bbox"] | (panel["y"] or panel["x"])["bbox"]


def _name_panels(panels, letters):
    """Set the letter of every panel; return the letters that were not used."""
    boxes = [_panel_box(panel) for panel in panels]
    names = _match(
        letters,
        boxes,
        lambda letter, box: _distance(letter["bbox"], box),
        lambda letter: PANEL_DISTANCE,
    )
    for j, panel in enumerate(panels):
        panel["panel"] = (
            PANEL.match(letters[names[j]]["text"]).group(1) if j in names else None
        )
    used = set(names.values())
    return [letter for i, letter in enumerate(letters) if i not in used]


def _axis_dict(axis):
    """The public form of an axis."""
    if axis is None:
        return None
    return {
        "title": axis.get("title"),
        "shared": axis.get("shared", False),
        "ticks": axis["ticks"],
        "positions": axis["positions"],
    }


def axis_labels(page, rect):
    r"""
    Return the panels and other text of the figure inside ``rect`` of ``page``.

    The result is a dict with ``panels``, a list of dicts with ``panel`` (the
    panel letter or ``None``), ``x`` and ``y`` (each ``None`` or a dict with
    ``title``, ``shared`` and ``ticks``; a ``shared`` title is taken from a
    parallel axis of a stacked panel) and ``box`` (the rectangle spanned by its
    tick values), and ``other``, the remaining text (legends, annotations) as
    dicts with ``text`` and ``box``.
    """
    labels = text_labels(page, rect)
    axes = _axes(
        [
            label
            for label in labels
            if label["dir"] == (1, 0) and NUMBER.match(label["text"])
        ]
    )
    texts = [label for label in labels if not NUMBER.match(label["text"])]
    letters = [label for label in texts if PANEL.match(label["text"])]
    rest = _assign_titles(
        axes,
        [
            label
            for label in texts
            if label not in letters and re.search("[A-Za-z]", label["text"])
        ],
    )
    panels = _panels(axes)
    rest += _name_panels(panels, letters)
    result = [
        {
            "panel": panel["panel"],
            "x": _axis_dict(panel["x"]),
            "y": _axis_dict(panel["y"]),
            "box": tuple(_panel_box(panel)),
        }
        for panel in panels
    ]
    result.sort(
        key=lambda panel: (panel["panel"] is None, (panel["panel"] or "").lower())
    )
    other = [
        {"text": label["text"], "box": tuple(label["bbox"])}
        for label in texts
        if any(label is r for r in rest)
    ]
    return {"panels": result, "other": other}


def read_axis_labels(pdf_path, page, figure):
    r"""
    Return :func:`axis_labels` of figure ``figure`` on page ``page`` (counted from 1).

    Returns ``None`` if the figure is not found or the page is a scan, and a
    result with no panels and no other text if the figure has no text layer.
    """
    with pymupdf.open(str(pdf_path)) as doc:
        pdf_page = doc[page - 1]
        if is_scanned_page(pdf_page):
            return None
        rect, _ = locate_figure(pdf_page, figure)
        if rect is None:
            return None
        return axis_labels(pdf_page, rect)


def _axis_text(kind, axis):
    """Markdown for one axis of a panel."""
    if axis is None:
        return f"{kind} -"
    title = f"`{axis['title']}`" if axis["title"] else "(no title)"
    if axis.get("shared"):
        title += " (shared)"
    return f"{kind} {title}, ticks {', '.join(axis['ticks'])}"


def format_axis_labels(labels):
    r"""
    Return markdown lines for the result of :func:`read_axis_labels`.

    EXAMPLES::

        >>> format_axis_labels({"panels": [{"panel": "a", "x": {"title": "E / V",
        ...     "ticks": ["0", "1"]}, "y": None}], "other": [{"text": "0.1 M HClO_4"}]})
        ['- panel a: x `E / V`, ticks 0, 1; y -', '- other text: `0.1 M HClO_4`']
        >>> format_axis_labels({"panels": [], "other": []})
        ['None (no text in the figure, a raster image or labels drawn as shapes).']

    """
    if not labels["panels"] and not labels["other"]:
        return [
            "None (no text in the figure, a raster image or labels drawn as shapes)."
        ]
    lines = [
        f"- panel {panel['panel'] or '?'}: "
        f"{_axis_text('x', panel['x'])}; {_axis_text('y', panel['y'])}"
        for panel in labels["panels"]
    ]
    if labels["other"]:
        lines.append(
            "- other text: "
            + ", ".join(f"`{other['text']}`" for other in labels["other"])
        )
    return lines
