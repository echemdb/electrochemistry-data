r"""
Check where the labels of the axis points and scale bars of the SVGs sit
relative to their marker lines.

svgdigitizer takes the end of a marker line that is farther from its label as
the point on the axis (``LabeledPath.far``). Since svgdigitizer 0.14.3 it
measures the perpendicular distance to the baseline of the label. A nearly
horizontal line that leaves a label at about the height of its baseline then
has both ends almost equally far from the baseline, and the end at the text can
win (see echemdb/svgdigitizer#287).

This module estimates the text box of each label from its font size and the
number of characters, takes the end of the line farther from that box as the
intended axis point and reports the labels for which svgdigitizer picks the
other end. :func:`fix_label_placement` moves such labels so that their baseline
lies at the height of the end next to the text and their box no longer covers
that end.

EXAMPLES::

    >>> validate_label_placement()  # doctest: +SKIP
    Validation of label placement: checked 341 files, found 0 errors.
    []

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

import glob
import math
import re
from dataclasses import dataclass

import numpy
from svgdigitizer.svg import SVG
from svgpathtools.parser import parse_transform

#: Width of an average character in units of the font size (sans-serif).
CHARACTER_WIDTH = 0.55

#: Font size assumed when neither the text nor its tspan sets one.
DEFAULT_FONT_SIZE = 85.0


@dataclass
class TextBox:
    r"""
    The estimated box of a label: its anchor ``(x, y)`` on the baseline, the
    rotation of the text, its font size and the position of the anchor along
    the baseline as a fraction of the text length (``text-anchor`` start 0,
    middle 0.5, end 1).

    EXAMPLES::

        >>> box = TextBox("j2: 15 uA", 0.0, 10.0, font_size=10.0)
        >>> box.width
        49.5

    """

    text: str
    x: float
    y: float
    rotation: float = 0.0
    font_size: float = DEFAULT_FONT_SIZE
    anchor: float = 0.0

    @property
    def width(self):
        r"""
        Return the estimated length of the text.

        EXAMPLES::

            >>> TextBox("ab", 0, 0, font_size=10).width
            11.0

        """
        return CHARACTER_WIDTH * self.font_size * len(self.text)

    def distance(self, point):
        r"""
        Return how far ``point`` lies from the box. The second value, the
        distance from the middle of the box along the baseline, decides between
        points that both lie inside the box.

        EXAMPLES:

        A point inside the box, one to the right of it, and one left of a
        centered text::

            >>> box = TextBox("ab", 0, 0, font_size=4)
            >>> box.width
            4.4
            >>> box.distance((2.2, -2))
            (0.0, 0.0)
            >>> box.distance((7.4, 0))
            (3.0, 5.2)
            >>> TextBox("ab", 0, 0, font_size=4, anchor=0.5).distance((-5.2, 0))
            (3.0, 5.2)

        """
        angle = math.radians(self.rotation)
        dx, dy = point[0] - self.x, point[1] - self.y
        # coordinates in the frame of the text: u along the baseline, v downwards
        u = dx * math.cos(angle) + dy * math.sin(angle) + self.anchor * self.width
        v = -dx * math.sin(angle) + dy * math.cos(angle)
        outside_u = max(-u, 0, u - self.width)
        outside_v = max(-0.75 * self.font_size - v, 0, v - 0.25 * self.font_size)
        return (
            round(math.hypot(outside_u, outside_v), 10),
            round(abs(u - self.width / 2), 10),
        )


@dataclass
class Placement:
    r"""
    A labeled marker line: the end svgdigitizer picks as the axis point
    (``picked``), and the ends next to and away from the text box of the label
    (``near`` and ``far``).

    EXAMPLES::

        >>> box = TextBox("j2: 1 uA", 0.0, 0.0, font_size=10.0)
        >>> Placement(box, (100.0, 5.0), (10.0, 0.0), (100.0, 5.0), "text1").wrong
        False

    """

    box: TextBox
    picked: tuple
    near: tuple
    far: tuple
    text_id: str

    @property
    def label(self):
        r"""
        Return the text of the label.

        EXAMPLES::

            >>> Placement(TextBox("x1: 0", 0, 0), (1, 0), (0, 0), (1, 0), "t").label
            'x1: 0'

        """
        return self.box.text

    @property
    def wrong(self):
        r"""
        Return whether svgdigitizer picks the end at the text.

        EXAMPLES::

            >>> Placement(TextBox("x1: 0", 0, 0), (0, 0), (0, 0), (1, 0), "t").wrong
            True

        """
        return self.picked != self.far

    def shift(self):
        r"""
        Return the offset (in the coordinates of the SVG) that moves the label
        so that its baseline lies at the height of the end of the line next to
        the text and its estimated box ends just before that end.

        EXAMPLES:

        The line starts inside the text and runs to the right::

            >>> box = TextBox("j2: 15 uA", 0.0, 10.0, font_size=10.0)
            >>> Placement(box, (20.0, 9.0), (20.0, 9.0), (100.0, 12.0), "t").shift()
            (-31.5, -1.0)

        """
        gap = 0.2 * self.box.font_size
        near_x, near_y = self.near
        dx = 0.0
        if self.box.x - gap < near_x < self.box.x + self.box.width + gap:
            if self.far[0] >= near_x:
                dx = near_x - gap - self.box.width - self.box.x
            else:
                dx = near_x + gap - self.box.x
        return dx, near_y - self.box.y


def _font_size(node):
    r"""
    Return the font size of a ``<text>`` node, or of its first ``<tspan>``.

    EXAMPLES::

        >>> from xml.dom.minidom import parseString
        >>> svg = '<text style="font-size:80px"><tspan>a</tspan></text>'
        >>> node = parseString(svg).documentElement
        >>> _font_size(node)
        80.0
        >>> svg = '<text><tspan style="font-size:12.5px">a</tspan></text>'
        >>> node = parseString(svg).documentElement
        >>> _font_size(node)
        12.5
        >>> node = parseString('<text>a</text>').documentElement
        >>> _font_size(node)
        85.0

    """
    for element in [node] + list(node.getElementsByTagName("tspan")):
        if match := re.search(
            r"font-size:\s*([\d.]+)", element.getAttribute("style") or ""
        ):
            return float(match.group(1))
        if size := element.getAttribute("font-size"):
            return float(re.sub(r"[a-z]+$", "", size))
    return DEFAULT_FONT_SIZE


def _text_anchor(node):
    r"""
    Return where the anchor of a ``<text>`` node lies on its baseline, as a
    fraction of the text length (``text-anchor`` start 0, middle 0.5, end 1).

    EXAMPLES::

        >>> from xml.dom.minidom import parseString
        >>> _text_anchor(parseString('<text text-anchor="middle">a</text>').documentElement)
        0.5
        >>> _text_anchor(parseString('<text style="text-anchor:end">a</text>').documentElement)
        1.0
        >>> _text_anchor(parseString('<text>a</text>').documentElement)
        0.0

    """
    value = node.getAttribute("text-anchor")
    if match := re.search(r"text-anchor:\s*(\w+)", node.getAttribute("style") or ""):
        value = match.group(1)
    return {"middle": 0.5, "end": 1.0}.get(value, 0.0)


def _text_nodes(document):
    r"""
    Return the ``<text>`` nodes of an SVG document by their text content
    (text nodes stripped and joined as in svgdigitizer). Texts that occur more
    than once map to ``None``.

    EXAMPLES::

        >>> from xml.dom.minidom import parseString
        >>> svg = '<svg><text><tspan>x1: 0</tspan></text><text>a</text><text>a</text></svg>'
        >>> document = parseString(svg)
        >>> nodes = _text_nodes(document)
        >>> nodes["x1: 0"].tagName, nodes["a"]
        ('text', None)

    """

    def content(node):
        if node.nodeType == node.TEXT_NODE:
            return node.data.strip()
        return "".join(content(child) for child in node.childNodes)

    nodes = {}
    for node in document.getElementsByTagName("text"):
        value = content(node)
        nodes[value] = None if value in nodes else node
    return nodes


def _placement(path, node):
    r"""
    Return the :class:`Placement` of a labeled path of svgdigitizer whose
    label is the ``<text>`` ``node`` (or ``None`` if it cannot be found).

    A closed path (``z``) ends where it starts and svgdigitizer always takes
    its first point, so all of its points are compared. When the whole line
    lies inside the estimated text box, the estimate cannot tell which end is
    meant and the end svgdigitizer picks is taken as correct.

    EXAMPLES::

        >>> from io import StringIO
        >>> svg = SVG(StringIO(r'''
        ... <svg>
        ...   <g>
        ...     <path d="M 0 0 L 100 0 z" />
        ...     <text x="-50" y="0" style="font-size:10px">x1: 0</text>
        ...   </g>
        ... </svg>'''))
        >>> path = svg.get_labeled_paths()[0][0]
        >>> placement = _placement(path, _text_nodes(svg.svg)["x1: 0"])
        >>> placement.picked, placement.far, placement.wrong
        ((0.0, 0.0), (100.0, 0.0), True)

    """
    label = path.label
    box = TextBox(
        str(label),
        label.x,
        label.y,
        rotation=label.rotation,
        font_size=_font_size(node) if node else DEFAULT_FONT_SIZE,
        anchor=_text_anchor(node) if node else 0.0,
    )
    picked = tuple(path.far)
    points = [tuple(point) for point in path.points]
    candidates = points if points[0] == points[-1] else [points[0], points[-1]]
    candidates = sorted(set(candidates), key=box.distance)
    near, far = candidates[0], candidates[-1]
    if box.distance(far)[0] == 0:
        far = picked
        near = next(point for point in candidates if point != picked)
    return Placement(
        box=box,
        picked=picked,
        near=near,
        far=far,
        text_id=node.getAttribute("id") if node else "",
    )


def label_placements(svg_path):
    r"""
    Return a :class:`Placement` for every labeled marker line of the SVG
    (axis points and scale bars, not curves).

    EXAMPLES:

    The label ``j2`` sits left of its line, which starts inside the text at
    about the height of its baseline::

        >>> from io import StringIO
        >>> svg = StringIO(r'''
        ... <svg>
        ...   <g>
        ...     <path d="M 1439.1 729.6 L 1169.7 686.5" />
        ...     <text x="568.4" y="708.5" style="font-size:85px" id="text1">j2: 15 uA / cm2</text>
        ...   </g>
        ...   <g>
        ...     <path d="M 1437.3 1211.0 L 1054.7 1227.2" />
        ...     <text x="406.8" y="1243.7" style="font-size:85px" id="text2">j1: -15 uA / cm2</text>
        ...   </g>
        ... </svg>''')
        >>> sorted((p.label, p.wrong) for p in label_placements(svg))
        [('j1: -15 uA / cm2', False), ('j2: 15 uA / cm2', True)]

    """
    if hasattr(svg_path, "read"):
        svg = SVG(svg_path)
    else:
        with open(svg_path, encoding="utf-8") as svg_file:
            svg = SVG(svg_file)

    nodes = _text_nodes(svg.svg)
    return [
        _placement(path, nodes.get(str(path.label)))
        for labeled_paths in svg.get_labeled_paths()
        for path in labeled_paths
        if not str(path.label).lower().startswith("curve")
    ]


def _linear_transform(node):
    r"""
    Return the linear part of all ``transform`` attributes that apply to the
    coordinates of ``node``, i.e., the 2x2 matrix that maps a shift in the
    coordinates of the node to a shift in the coordinates of the SVG.

    EXAMPLES::

        >>> from xml.dom.minidom import parseString
        >>> svg = '<svg><g transform="scale(2)"><text transform="translate(5,1)">a</text></g></svg>'
        >>> _linear_transform(parseString(svg).getElementsByTagName("text")[0]).tolist()
        [[2.0, 0.0], [0.0, 2.0]]

    """
    matrix = numpy.identity(3)
    while node is not None and node.nodeType == node.ELEMENT_NODE:
        matrix = parse_transform(node.getAttribute("transform")).dot(matrix)
        node = node.parentNode
    return matrix[:2, :2]


def _point(point):
    r"""
    Return a point rounded for messages.

    EXAMPLES::

        >>> _point((1.234, 5.678))
        '(1.2, 5.7)'

    """
    return f"({point[0]:.1f}, {point[1]:.1f})"


def validate_label_placement(literature_dir="literature/svgdigitizer"):
    r"""
    Report the labeled marker lines for which svgdigitizer takes the end at the
    text as the axis point. Returns a list of error messages.

    EXAMPLES::

        >>> validate_label_placement()  # doctest: +SKIP
        Validation of label placement: checked 341 files, found 0 errors.
        []

    """
    checked = 0
    errors = []
    for svg_path in sorted(glob.glob(f"{literature_dir}/**/*.svg", recursive=True)):
        checked += 1
        for placement in label_placements(svg_path):
            if placement.wrong:
                errors.append(
                    f"LABEL: svgdigitizer takes the end {_point(placement.picked)} at the "
                    f"text of {placement.label!r} instead of {_point(placement.far)}; move "
                    f"the label so that its baseline lies at the height of the end at the "
                    f"text ({svg_path})"
                )
    print(
        f"Validation of label placement: checked {checked} files, found {len(errors)} errors."
    )
    for error in errors:
        print(error)
    return errors


def _move_text(content, text_id, dx, dy):
    r"""
    Return ``content`` with the ``<text>`` of the given id and its ``<tspan>``
    elements moved by ``(dx, dy)``.

    EXAMPLES::

        >>> svg = '<text\n x="1" y="2" id="t"><tspan x="1" y="2">a</tspan></text>'
        >>> _move_text(svg, "t", 1.5, -2)
        '<text\n x="2.5" y="0" id="t"><tspan x="2.5" y="0">a</tspan></text>'

    """
    pattern = re.compile(
        rf'<text\b[^>]*\bid="{re.escape(text_id)}"[^>]*>.*?</text>', re.DOTALL
    )
    matches = pattern.findall(content)
    if len(matches) != 1:
        raise ValueError(f"Expected one <text> with id {text_id!r}.")
    old = matches[0]

    def move(match):
        value = float(match.group(3)) + (dx if match.group(2) == "x" else dy)
        return f'{match.group(1)}{match.group(2)}="{value:.10g}"'

    new = re.sub(r'(\s)([xy])="(-?[\d.]+(?:e-?\d+)?)"', move, old)
    return content.replace(old, new)


def fix_label_placement(literature_dir="literature/svgdigitizer", dry_run=False):
    r"""
    Move the labels reported by :func:`validate_label_placement`, see
    :meth:`Placement.shift`. Labels that are rotated, not anchored at the
    start of the text or cannot be found by their text are only reported.
    Returns the list of labels that still need a manual fix.

    EXAMPLES::

        >>> fix_label_placement(dry_run=True)  # doctest: +SKIP
        []

    """
    manual = []
    for svg_path in sorted(glob.glob(f"{literature_dir}/**/*.svg", recursive=True)):
        wrong = [p for p in label_placements(svg_path) if p.wrong]
        if not wrong:
            continue
        with open(svg_path, encoding="utf-8", newline="") as svg_file:
            content = svg_file.read()
        with open(svg_path, encoding="utf-8") as svg_file:
            nodes = _text_nodes(SVG(svg_file).svg)
        changed = content
        for placement in wrong:
            node = nodes.get(placement.label)
            if placement.box.anchor or placement.box.rotation or not placement.text_id:
                manual.append(f"{svg_path}: {placement.label!r}")
                print(f"Fix by hand: {placement.label!r} ({svg_path})")
                continue
            dx, dy = placement.shift()
            print(
                f"{'Would move' if dry_run else 'Moved'} {placement.label!r} by "
                f"({dx:.1f}, {dy:.1f}) ({svg_path})"
            )
            local = numpy.linalg.solve(_linear_transform(node), [dx, dy])
            changed = _move_text(
                changed, placement.text_id, float(local[0]), float(local[1])
            )
        if changed != content and not dry_run:
            with open(svg_path, "w", encoding="utf-8", newline="") as svg_file:
                svg_file.write(changed)
    return manual
