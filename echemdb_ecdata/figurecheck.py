r"""
Compare the axes of the curated curves with the axis labels in the PDF.

For figures whose axis labels are real text in the PDF (see
:mod:`echemdb_ecdata.pdfaxes`), units, reference electrodes and values of the
curated data can be checked without an image and without an agent:

* SVG entries (``literature/svgdigitizer``): the unit and reference of every
  axis point of the SVG (``E1: 0.0 V vs RHE``) are compared with the axis title
  of the figure, and the values must lie within the tick values (``-7.0 mA / cm2``
  on an axis from -0.70 to 0.40 mA cm^-2 is an error).
* Source data entries (``literature/source_data``): the units of the CSV column
  headers are compared with ``fieldUnits``; a current and a current density
  column must give the electrode area of the YAML; and every CSV column is
  compared with the figure axis of the same physical quantity (unit, reference,
  and whether its values fill the axis).

The panel of a curve is found by its letter (``f1a``), its position (``f1tl``),
or a text in the figure that matches the panel or curve name (``f1_cu100`` and
``Cu(100)``). Otherwise all panels are candidates and the best one is reported.

EXAMPLES::

    >>> from echemdb_ecdata.figurecheck import check_figure_labels
    >>> check_figure_labels()  # doctest: +SKIP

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
import math
import re
from pathlib import Path

import astropy.units as u
import pandas
import yaml
from svgdigitizer.svg import SVG
from svgdigitizer.svgplot import SVGPlot

from echemdb_ecdata.pdfaxes import read_axis_labels
from echemdb_ecdata.pdftext import (
    LITERATURE_DIR,
    figure_from_stem,
    find_figure_captions,
    load_entry_pages,
)

#: Where the report is written.
REPORT = Path("build") / "figure-check" / "report.md"

#: Values must lie within the ticks, extended by this many tick spacings (the frame
#: of a plot often ends one spacing after the last labelled tick).
TICK_MARGIN = 1.25

#: CSV values that fill less than this fraction of the axis are reported.
MIN_FILL = 0.2

#: Largest relative deviation of the area implied by I / j from the YAML area.
AREA_TOLERANCE = 0.02

REFERENCE = re.compile(
    r"\b(?:vs\.?|versus)\s*([A-Za-z](?:[\w|+\-^]|/\s*|\([^()]*\)"
    # "Ag / Ag^+", but not "RHE / V": after a spaced slash only an element and its ion
    r"|\s+/\s*(?=[A-Z][a-z]?[\^+A-Z(]))*"
    r"(?:\s+(?:ref\.|RE\b|reference electrode\b|reference\b))?)"
)

#: Reference electrodes by a characteristic part of their name, most specific first.
REFERENCE_FAMILIES = (
    ("hg2so4", "MSE"),
    ("mse", "MSE"),
    ("hgo", "Hg/HgO"),
    ("agcl", "Ag/AgCl"),
    ("sce", "SCE"),
    ("calomel", "SCE"),
    ("hg2cl2", "SCE"),
    ("rhe", "RHE"),
    ("she", "SHE"),
    ("nhe", "SHE"),
    ("fc", "Fc/Fc+"),
    ("zn", "Zn/Zn2+"),
    ("li", "Li/Li+"),
    ("i3", "I-/I3-"),
    ("pt", "Pt"),
    ("ag", "Ag"),
)

#: Largest ratio between the largest and the smallest step of usable tick values.
TICK_STEP_RATIO = 1.15
SUBSCRIPT_REFERENCE = re.compile(r"\bV_(?:\(([A-Za-z]+)\)|([A-Za-z]+))")
POSITIONS = {"tl", "tr", "bl", "br", "t", "b", "l", "r"}
SEVERITY = {"error": 3, "warning": 2, "unknown": 1, "ok": 0}


def _origin_markup(text):
    r"""
    Replace the text markup of Origin (``\g(m)``, ``\+(-2)``, ``\-(2)``).

    EXAMPLES::

        >>> _origin_markup(r"\g(m)A cm\+(-2)")
        'uA cm^-2'

    """
    text = re.sub(r"\\g\(m\)", "u", text)
    text = re.sub(r"\\\+\(([^)]*)\)", r"^\1", text)
    return re.sub(r"\\-\(([^)]*)\)", r"_\1", text)


def parse_title(title):
    r"""
    Split an axis title into quantity, unit and reference electrode.

    The unit is written for astropy (``mA cm-2``, ``uA``); it is ``None`` if the
    title has none.

    EXAMPLES::

        >>> parse_title("j (mA cm^-2)")
        {'quantity': 'j', 'unit': 'mA cm-2', 'reference': None}
        >>> parse_title("E / V vs. RHE")
        {'quantity': 'E', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("E (V versus RHE)")
        {'quantity': 'E', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("E vs. RHE / V")
        {'quantity': 'E', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("E / V_RHE")
        {'quantity': 'E', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("Potential vs. Ag (V)")
        {'quantity': 'Potential', 'unit': 'V', 'reference': 'Ag'}
        >>> parse_title("E / V vs. Zn/Zn^2+")
        {'quantity': 'E', 'unit': 'V', 'reference': 'Zn/Zn^2+'}
        >>> parse_title("Current, μA")
        {'quantity': 'Current', 'unit': 'uA', 'reference': None}
        >>> parse_title("j / uA/cm^-2")["unit"]
        'uA/ cm2'
        >>> parse_title("Current density")
        {'quantity': 'Current density', 'unit': None, 'reference': None}
        >>> [parse_title(t)["unit"] for t in ("j / µ A cm^-2", "I/µ.A.cm^-2", "j/µAcm^-2")]
        ['uA cm-2', 'uA cm-2', 'uA cm-2']
        >>> parse_title("E / V vs. Ag|AgCl|KCl(sat.)")
        {'quantity': 'E', 'unit': 'V', 'reference': 'Ag|AgCl|KCl(sat.)'}

    Square brackets, a reference in brackets, after a comma or without a
    separator, and a title that is only the unit (scanned and older figures)::

        >>> parse_title("E [mV] vs SCE")
        {'quantity': 'E', 'unit': 'mV', 'reference': 'SCE'}
        >>> parse_title("E [V vs Ag/AgCl]")
        {'quantity': 'E', 'unit': 'V', 'reference': 'Ag/AgCl'}
        >>> [parse_title(t)["reference"] for t in ("E / V (SCE)", "E ( V, RHE)", "E/V RHE")]
        ['SCE', 'RHE', 'RHE']
        >>> [parse_title(t)["unit"] for t in ("E / V (SCE)", "E ( V, RHE)", "E/V RHE")]
        ['V', 'V', 'V']
        >>> parse_title("E [V_RHE]")
        {'quantity': 'E', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("V / RHE")
        {'quantity': '', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("V vs RHE")
        {'quantity': '', 'unit': 'V', 'reference': 'RHE'}
        >>> parse_title("E / V vs. Pt-quasi ref.")
        {'quantity': 'E', 'unit': 'V', 'reference': 'Pt-quasi ref.'}
        >>> parse_title("Current (µ Amps/cm^2)")["unit"]
        'uA/cm2'
        >>> parse_title("I µA")
        {'quantity': 'I', 'unit': 'uA', 'reference': None}
        >>> parse_title("Potential V vs Ag / Ag^+")
        {'quantity': 'Potential', 'unit': 'V', 'reference': 'Ag / Ag^+'}
        >>> parse_title("E vs. Hg / HgO / V")
        {'quantity': 'E', 'unit': 'V', 'reference': 'Hg / HgO'}

    """
    text = _origin_markup(title).replace("", "µ")  # µ of the Symbol font
    text = text.replace("[", "(").replace("]", ")")
    text, reference = _take_reference(text)
    quantity, unit = _split_unit(text)
    if unit and as_unit(_clean_unit(unit)) is None:
        # "E/V RHE": the reference follows the unit without a separator
        head, _, last = unit.strip().rpartition(" ")
        if head and _is_reference(last):
            unit, reference = head, reference or last
    if unit and _is_reference(unit) and _electrical(quantity):
        quantity, unit, reference = "", quantity, reference or unit.strip()
    if not unit and _electrical(quantity):
        quantity, unit = "", quantity
    if not unit:
        # "I µA": the unit follows the quantity without a separator
        head, _, last = quantity.strip().rpartition(" ")
        if head and _electrical(last):
            quantity, unit = head, last
    return {
        "quantity": quantity.strip(" ,/"),
        "unit": _clean_unit(unit) if unit else None,
        "reference": reference,
    }


def _is_reference(text):
    """Whether a short text names a known reference electrode (and is no unit)."""
    known = set(dict(REFERENCE_FAMILIES).values())
    text = text.strip()
    return (
        0 < len(text) <= 25
        and reference_family(text) in known
        and as_unit(_clean_unit(text)) is None
    )


def _electrical(text):
    """Whether a text is a unit of potential, current or current density."""
    unit = as_unit(_clean_unit(text)) if text.strip() else None
    return unit is not None and str(unit.physical_type) in (
        "electrical potential",
        "electrical current",
        "electrical current density",
    )


def _take_reference(text):
    """Remove the reference electrode from an axis title: ``(text, reference)``."""
    match = SUBSCRIPT_REFERENCE.search(text)
    if match:
        reference = match.group(1) or match.group(2)
        return text[: match.start()] + "V" + text[match.end() :], reference
    match = REFERENCE.search(text)
    if match:
        text = text[: match.start()] + text[match.end() :]
        return re.sub(r"\(\s*\)", "", text), match.group(1)
    for match in re.finditer(r"\(([^()]*)\)", text):
        inner = match.group(1)
        unit, _, last = inner.rpartition(",")
        if unit and _is_reference(last):
            return text.replace(inner, unit), last.strip()
        if _is_reference(inner):
            return text[: match.start()] + text[match.end() :], inner.strip()
    return text, None


def _split_unit(text):
    """Split an axis title without reference into ``(quantity, unit)``."""
    parentheses = [
        inner for inner in re.findall(r"\(([^()]*)\)", text) if inner.strip()
    ]
    if parentheses:
        return text[: text.rfind("(")], parentheses[-1]
    if "/" in text:
        quantity, unit = text.split("/", 1)
        return quantity, unit
    if "," in text:
        quantity, unit = text.rsplit(",", 1)
        return quantity, unit
    return text, None


def _clean_unit(unit):
    """A unit of an axis title written for astropy (``µA cm^-2`` -> ``uA cm-2``)."""
    # "µ A", "µ.A.cm", "µAcm", "Amps" (spacing and dots of scanned or old figures)
    unit = re.sub(r"([µμ])[\s.·•]+(?=[A-Za-z])", r"\1", unit)
    unit = re.sub(r"(?<=[A-Za-z])[.·•]\s*(?=[A-Za-z])", " ", unit)
    unit = re.sub(r"(?<=[AFCVW])(?=cm)", " ", unit)
    unit = re.sub(r"(?<=[µμ])Amps?\b|\bAmps?\b", "A", unit)
    unit = unit.replace("^", "").replace("µ", "u").replace("μ", "u")
    # "uA/cm-2" means uA per cm2 (a common sloppy notation)
    return " ".join(re.sub(r"/\s*([A-Za-z]+)-(\d+)", r"/ \1\2", unit).split())


def as_unit(text):
    """An astropy unit, or ``None`` if ``text`` is not a unit (``uA cm-2``, ``mV``)."""
    if not text:
        return None
    try:
        return u.Unit(text)
    except ValueError:
        return None


def compare_units(curated, other, where=("data", "figure")):
    r"""
    Compare a curated unit with the unit of a figure axis (or a CSV header).

    Returns ``(status, message, factor)``, where ``factor`` converts curated
    values into the other unit (``None`` if they cannot be compared).

    EXAMPLES::

        >>> compare_units("mA / cm2", "mA cm-2")
        ('ok', 'mA / cm2', 1.0)
        >>> compare_units("mA / cm2", "uA cm-2")[:2]
        ('error', 'mA / cm2 in the data, uA cm-2 in the figure (factor 1000)')
        >>> compare_units("V", "a.u.")[0]
        'unknown'

    """
    one, two = as_unit(curated), as_unit(other)
    both = f"{curated} in the {where[0]}, {other} in the {where[1]}"
    if one is None or two is None:
        return "unknown", f"{both} (not comparable)", None
    try:
        factor = float(one.to(two))
    except u.UnitConversionError:
        return "error", f"{both} (different quantities)", None
    if abs(factor - 1) < 1e-9:
        return "ok", curated, 1.0
    return "error", f"{both} (factor {factor:g})", factor


def _norm(text):
    """Letters and digits of a label in lower case (``Cu(100)`` -> ``cu100``)."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def reference_family(text):
    r"""
    The reference electrode a name stands for, ignoring the spelling and the
    electrolyte of the electrode.

    EXAMPLES::

        >>> [reference_family(t) for t in ("Hg|Hg_2SO_4", "MSE-sat", "Ag/AgCl-3M",
        ...     "Ag|AgCl|KCl(sat.)", "Pt-quasi ref.", "E_1/2(Fc^0/Fc^+)")]
        ['MSE', 'MSE', 'Ag/AgCl', 'Ag/AgCl', 'Pt', 'Fc/Fc+']

    """
    compact = re.sub(r"[\s_^]", "", text.lower()).replace("|", "/")
    for key, family in REFERENCE_FAMILIES:
        if key in compact:
            return family
    return _norm(text)


def same_reference(one, other):
    """Whether two names stand for the same reference electrode."""
    return reference_family(one or "") == reference_family(other or "")


def reliable_ticks(axis):
    r"""
    Whether the tick values of an axis can be used to check values: at least
    three numbers, monotonic and evenly spaced, and not marked as uncertain.

    EXAMPLES::

        >>> reliable_ticks({"ticks": ["-0.4", "0.0", "0.4"]})
        True
        >>> reliable_ticks({"ticks": ["100", "20", "20", "100"]})  # minus signs lost
        False
        >>> reliable_ticks({"ticks": ["0", "20", "60"]})  # a label is missing
        False
        >>> reliable_ticks({"ticks": ["0", "100"]})
        False

    """
    if axis.get("uncertain"):
        return False
    try:
        ticks = _ticks(axis)
    except ValueError:
        return False
    steps = [b - a for a, b in zip(ticks, ticks[1:])]
    if len(ticks) < 3 or not (all(s > 0 for s in steps) or all(s < 0 for s in steps)):
        return False
    sizes = [abs(s) for s in steps]
    return max(sizes) <= TICK_STEP_RATIO * min(sizes)


def _ticks(axis):
    """The tick values of a figure axis as floats."""
    return [float(tick.replace(",", ".")) for tick in axis["ticks"]]


def tick_range(axis):
    """The range of a figure axis, extended by :data:`TICK_MARGIN` tick spacings."""
    ticks = sorted(_ticks(axis))
    step = min(b - a for a, b in zip(ticks, ticks[1:])) if len(ticks) > 1 else 0
    return ticks[0] - TICK_MARGIN * step, ticks[-1] + TICK_MARGIN * step


def _check_reference(name, curated, title):
    """Compare the reference electrode of a curated axis with the figure title."""
    figure = title["reference"]
    if not figure and not curated:
        return []
    if not curated:
        return [
            ("warning", f"{name}: no reference in the data, {figure} in the figure")
        ]
    if not figure:
        return [("unknown", f"{name}: reference {curated}, none in the figure title")]
    if same_reference(curated, figure):
        return [("ok", f"{name}: reference {curated}")]
    return [
        ("error", f"{name}: reference {curated} in the data, {figure} in the figure")
    ]


def check_axis(curated, axis, values=None):
    r"""
    Compare a curated axis with an axis of the figure.

    ``curated`` is a dict with ``name``, ``unit`` and ``reference`` (may be
    ``None``), ``axis`` an axis of :func:`echemdb_ecdata.pdfaxes.axis_labels`
    and ``values`` the values of the curated axis (the axis points of an SVG).
    Returns a list of ``(status, message)``.

    EXAMPLES::

        >>> axis = {"title": "j (mA cm^-2)", "ticks": ["-0.70", "-0.20", "0.30"]}
        >>> curated = {"name": "j", "unit": "mA / cm2", "reference": None}
        >>> for finding in check_axis(curated, axis, [-7.0, 4.0]):
        ...     print(finding)
        ('ok', 'j: unit mA / cm2')
        ('error', 'j: values -7, 4 mA / cm2 outside the axis -0.7 to 0.3 (mA cm-2)')

    """
    name = curated["name"]
    title = parse_title(axis["title"] or "")
    status, message, factor = compare_units(curated["unit"], title["unit"])
    findings = [(status, f"{name}: unit {message}")]
    findings += _check_reference(name, curated.get("reference"), title)
    if values and reliable_ticks(axis):
        findings.append(
            _check_values(curated, values, 1.0 if factor is None else factor, axis)
        )
    return findings


def _check_values(curated, values, factor, axis):
    """Whether values (converted with ``factor``) lie within the ticks of an axis."""
    low, high = tick_range(axis)
    ticks = _ticks(axis)
    shown = ", ".join(f"{value:g}" for value in values)
    unit = parse_title(axis["title"] or "")["unit"] or "no unit"
    where = f"the axis {min(ticks):g} to {max(ticks):g} ({unit})"
    if all(low <= value * factor <= high for value in values):
        return (
            "ok",
            f"{curated['name']}: values {shown} {curated['unit']} within {where}",
        )
    return (
        "error",
        f"{curated['name']}: values {shown} {curated['unit']} outside {where}",
    )


def _check_fill(curated, values, factor, axis):
    """Whether a CSV column lies within an axis and fills a good part of it."""
    findings = [_check_values(curated, [min(values), max(values)], factor, axis)]
    ticks = _ticks(axis)
    span = max(ticks) - min(ticks)
    fill = (max(values) - min(values)) * abs(factor) / span if span else 1.0
    if fill < MIN_FILL:
        findings.append(
            (
                "warning",
                f"{curated['name']}: the values fill only {fill:.0%} of the axis",
            )
        )
    return findings


def _centre(box):
    """Centre of a box ``(x0, y0, x1, y1)``."""
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _distance(point, box):
    """Distance of a point from a box (0 inside)."""
    dx = max(box[0] - point[0], point[0] - box[2], 0)
    dy = max(box[1] - point[1], point[1] - box[3], 0)
    return (dx * dx + dy * dy) ** 0.5


def _by_position(panels, code):
    """The panels at a position (``tl``, ``br``, ``t``, ...)."""
    centres = [_centre(panel["box"]) for panel in panels]
    middle_x = (min(x for x, _ in centres) + max(x for x, _ in centres)) / 2
    middle_y = (min(y for _, y in centres) + max(y for _, y in centres)) / 2
    wanted = []
    for panel, (x, y) in zip(panels, centres):
        place = {"t" if y <= middle_y else "b", "l" if x <= middle_x else "r"}
        if set(code) <= place:
            wanted.append(panel)
    return wanted


def find_panels(labels, panel, curve):
    r"""
    Return the candidate panels of a curve and how they were found.

    EXAMPLES::

        >>> labels = {"panels": [{"panel": "a", "box": (0, 0, 10, 10)},
        ...     {"panel": "b", "box": (20, 0, 30, 10)}],
        ...     "other": [{"text": "Cu(100)", "box": (21, 1, 25, 3)}]}
        >>> [p["panel"] for p in find_panels(labels, "b", "solid")[0]]
        ['b']
        >>> find_panels(labels, "tr", "solid")[1]
        'position tr'
        >>> find_panels(labels, "", "cu100")[1]
        'label `Cu(100)`'
        >>> find_panels(labels, "", "solid")[1]
        'all panels'

    """
    panels = labels["panels"]
    code = panel.lower()
    by_letter = [p for p in panels if code and (p["panel"] or "").lower() == code]
    if by_letter:
        return by_letter, f"panel {by_letter[0]['panel']}"
    if code in POSITIONS and len(panels) > 1:
        by_position = _by_position(panels, code)
        if len(by_position) == 1:
            return by_position, f"position {code}"
    for key in (code, _norm(curve)):
        if len(key) < 2:
            continue
        for other in labels["other"]:
            if _norm(other["text"]).startswith(key):
                point = _centre(other["box"])
                nearest = min(panels, key=lambda p, q=point: _distance(q, p["box"]))
                return [nearest], f"label `{other['text']}`"
    return panels, "all panels"


def split_unit(text):
    r"""
    Split the unit of an SVG axis point into unit and reference.

    EXAMPLES::

        >>> split_unit("V vs. Zn/Zn2+")
        ('V', 'Zn/Zn2+')
        >>> split_unit("mA / cm2")
        ('mA / cm2', None)

    """
    match = re.fullmatch(r"(.*?)\s+vs\.?\s+(.*)", text)
    if not match:
        return text.strip(), None
    return match.group(1).strip(), match.group(2).strip() or None


def svg_axes(svg_path):
    r"""
    Return the x and y axis of an SVG as dicts with ``name``, ``unit``,
    ``reference``, ``values`` (the values of its axis points) and ``points``
    (``(label, value, unit)`` of every axis point, such as ``("E1", 0.0, "V vs RHE")``).
    """
    with open(svg_path, encoding="utf-8") as svg:
        plot = SVGPlot(SVG(svg))
    axes = {}
    for kind, name in (("x", plot.xlabel), ("y", plot.ylabel)):
        points = [
            (label, value, unit)
            for label, (_, value, unit) in plot.marked_points.items()
            if re.fullmatch(re.escape(name) + r"\d*", label)
        ]
        unit, reference = split_unit(points[0][2] if points else "")
        axes[kind] = {
            "name": name,
            "unit": unit,
            "reference": reference,
            "values": [value for _, value, _ in points],
            "points": points,
        }
    return axes


def _check_svg(svg_path, panel):
    """Findings of an SVG curve against one panel."""
    axes = svg_axes(svg_path)
    findings = []
    for kind in ("x", "y"):
        if panel.get(kind):
            findings += check_axis(axes[kind], panel[kind], axes[kind]["values"])
        else:
            findings.append(
                ("unknown", f"{axes[kind]['name']}: no {kind} axis with tick values")
            )
    return findings


def csv_columns(yaml_path):
    r"""
    Return the columns of the CSV of a source data YAML as dicts with ``header``
    (lines joined by `` / ``), ``name``, ``unit``, ``reference`` and ``values``.
    """
    with open(yaml_path, encoding="utf-8") as file:
        description = (yaml.safe_load(file) or {}).get("dataDescription") or {}
    dialect = description.get("dialect") or {}
    lines = dialect.get("columnHeaderLines", 1) or 1
    frame = pandas.read_csv(
        Path(yaml_path).with_suffix(".csv"),
        sep=dialect.get("delimiter") or ",",
        decimal=dialect.get("decimal") or ".",
        skiprows=dialect.get("headerLines") or 0,
        header=list(range(lines)) if lines > 1 else 0,
        encoding=dialect.get("encoding") or "utf-8",
    )
    mapping = description.get("fieldMapping") or {}
    units = {field["name"]: field for field in description.get("fieldUnits") or []}
    columns = []
    for column in frame.columns:
        header = " / ".join(column) if isinstance(column, tuple) else str(column)
        name = mapping.get(header, header)
        field = units.get(name, {})
        columns.append(
            {
                "header": header,
                "name": name,
                "unit": field.get("unit"),
                "reference": field.get("reference"),
                "values": pandas.to_numeric(frame[column], errors="coerce")
                .dropna()
                .tolist(),
            }
        )
    return columns


def electrode_area(yaml_path):
    """
    The geometric area of the working electrode as astropy quantity and where it
    comes from (``geometricElectrolyteContactArea`` or the disk of ``shape.diameter``),
    or ``(None, None)``.
    """
    with open(yaml_path, encoding="utf-8") as file:
        data = yaml.safe_load(file) or {}
    for electrode in (data.get("system") or {}).get("electrodes") or []:
        if electrode.get("function") != "working electrode":
            continue
        area = electrode.get("geometricElectrolyteContactArea") or {}
        if "value" in area and as_unit(area.get("unit")):
            return area["value"] * u.Unit(area["unit"]), "the YAML area"
        diameter = (electrode.get("shape") or {}).get("diameter") or {}
        if "value" in diameter and as_unit(diameter.get("unit")):
            radius = diameter["value"] * u.Unit(diameter["unit"]) / 2
            return (math.pi * radius**2).to(
                u.Unit("cm2")
            ), "the disk of the YAML diameter"
    return None, None


def check_headers(columns):
    r"""
    Compare the unit and reference in every CSV column header with ``fieldUnits``.

    EXAMPLES::

        >>> for status, message in check_headers([{"header": "j / uA cm-2", "name": "j",
        ...         "unit": "mA / cm2", "reference": None, "values": []}]):
        ...     print(status, message)
        error j: header `j / uA cm-2`: mA / cm2 in the YAML, uA cm-2 in the header (factor 1000)

    """
    findings = []
    for column in columns:
        if not column["unit"]:
            continue
        title = parse_title(column["header"])
        if not title["unit"]:
            continue
        status, message, _ = compare_units(
            column["unit"], title["unit"], ("YAML", "header")
        )
        prefix = f"{column['name']}: header `{column['header']}`"
        findings.append((status, f"{prefix}: {message}"))
        if title["reference"] and _norm(title["reference"]) != _norm(
            column["reference"] or ""
        ):
            findings.append(
                (
                    "error",
                    f"{prefix}: reference {column['reference']} in the YAML",
                )
            )
    return findings


def implied_area(columns):
    r"""
    The electrode area implied by a current and a current density column (median
    of I / j, in cm2), or ``None`` if the CSV lacks one of them.

    EXAMPLES::

        >>> columns = [{"name": "I", "unit": "mA", "values": [0.1, 0.2]},
        ...     {"name": "j", "unit": "mA / cm2", "values": [1.0, 2.0]}]
        >>> implied_area(columns)
        <Quantity 0.1 cm2>

    """
    kinds = {}
    for column in columns:
        unit = as_unit(column["unit"])
        if unit is not None and column["values"]:
            kinds.setdefault(str(unit.physical_type), column)
    current = kinds.get("electrical current")
    density = kinds.get("electrical current density")
    if not current or not density:
        return None
    ratios = sorted(
        i / j
        for i, j in zip(current["values"], density["values"])
        if abs(j) > 1e-3 * max(abs(v) for v in density["values"])
    )
    if not ratios:
        return None
    median = ratios[len(ratios) // 2]
    return (median * u.Unit(current["unit"]) / u.Unit(density["unit"])).to(
        u.Unit("cm2")
    )


def check_area(columns, area, source="the YAML area"):
    r"""
    Compare the area implied by a current and a current density column with the YAML.

    EXAMPLES::

        >>> columns = [{"name": "I", "unit": "mA", "values": [0.1, 0.2]},
        ...     {"name": "j", "unit": "mA / cm2", "values": [1.0, 2.0]}]
        >>> check_area(columns, 0.1 * u.cm**2)
        [('ok', 'I / j gives 0.1 cm2 (a disk of 3.57 mm), the YAML area 0.1 cm2')]
        >>> check_area(columns, 0.2 * u.cm**2)[0][0]
        'error'

    """
    implied = implied_area(columns)
    if implied is None or area is None:
        return []
    implied = implied.to(area.unit)
    diameter = (2 * (implied / math.pi) ** 0.5).to(u.Unit("mm"))
    message = (
        f"I / j gives {implied.value:.4g} {area.unit} (a disk of {diameter.value:.3g} mm), "
        f"{source} {area.value:.4g} {area.unit}"
    )
    if abs(implied / area - 1) <= AREA_TOLERANCE:
        return [("ok", message)]
    if source != "the YAML area":
        # the diameter of the electrode need not be the one in contact with the electrolyte
        return [("warning", f"{message}; add geometricElectrolyteContactArea")]
    return [("error", message)]


def _check_source(columns, panel):
    """Findings of the CSV columns of a source data curve against one panel."""
    findings = []
    for column in columns:
        unit = as_unit(column["unit"])
        if unit is None or not column["values"]:
            continue
        for kind in ("x", "y"):
            axis = panel.get(kind)
            other = as_unit(parse_title(axis["title"] or "")["unit"]) if axis else None
            if other is not None and other.physical_type == unit.physical_type:
                curated = {**column, "values": None}
                findings += check_axis(curated, axis)
                if reliable_ticks(axis):
                    factor = float(unit.to(other))
                    findings += _check_fill(column, column["values"], factor, axis)
                break
    return findings


def _score(findings):
    """Rank findings: fewer errors and warnings first."""
    return sorted((SEVERITY[status] for status, _ in findings), reverse=True)


def _best_panel(candidates, check):
    """The candidate panel with the fewest errors, and its findings."""
    results = [(_score(check(panel)), index) for index, panel in enumerate(candidates)]
    panel = candidates[min(results)[1]]
    return panel, check(panel)


def check_curve(yaml_path, labels, panel_code, curve):
    r"""
    Check one curve against the axis labels of its figure (``labels`` may be
    ``None`` for a source data curve, then only the CSV checks run).

    Returns a dict with ``how`` (how the panel was found), ``panel`` (its
    letter), ``axes`` (its ``x`` and ``y`` axis, ``None`` without labels) and
    ``findings`` (a list of ``(status, message)``).
    """
    yaml_path = Path(yaml_path)
    svg = yaml_path.with_suffix(".svg")
    if svg.exists():
        candidates, how = find_panels(labels, panel_code, curve)
        panel, findings = _best_panel(candidates, lambda p: _check_svg(svg, p))
    else:
        columns = csv_columns(yaml_path)
        findings = check_headers(columns) + check_area(
            columns, *electrode_area(yaml_path)
        )
        if labels is None:
            return {
                "how": "no axis labels in the PDF",
                "panel": None,
                "axes": None,
                "findings": findings,
            }
        candidates, how = find_panels(labels, panel_code, curve)
        panel, more = _best_panel(candidates, lambda p: _check_source(columns, p))
        findings += more
    if len(candidates) > 1:
        how += f" ({len(candidates)} candidates, best: panel {panel['panel'] or '?'})"
    return {
        "how": how,
        "panel": panel["panel"],
        "axes": {"x": panel.get("x"), "y": panel.get("y")},
        "findings": findings,
    }


def figure_labels(entry_dir, sources, figure):
    """Axis labels of a figure from the first likely caption that gives panels."""
    for caption in find_figure_captions(sources, figure):
        pdf = Path(entry_dir) / f"{caption['source']}.pdf"
        if caption["score"] < 2 or not pdf.exists():
            continue
        labels = read_axis_labels(pdf, caption["page"], figure)
        if labels and labels["panels"]:
            return labels
    return None


def check_entry(entry_dir):
    r"""
    Check the curves of a literature entry: SVG curves whose figure has text-layer
    axis labels, and all source data curves.

    Returns a list of dicts with ``curve`` (the file stem) and the result of
    :func:`check_curve`.
    """
    entry_dir = Path(entry_dir)
    sources = load_entry_pages(entry_dir)
    labels = {}
    results = []
    for yaml_path in sorted(entry_dir.glob("*.yaml")):
        parsed = figure_from_stem(yaml_path.stem)
        if not parsed:
            continue
        figure, panel, curve = parsed
        if figure not in labels:
            labels[figure] = figure_labels(entry_dir, sources, figure)
        if labels[figure] is None and yaml_path.with_suffix(".svg").exists():
            continue
        result = check_curve(yaml_path, labels[figure], panel, curve)
        results.append({"curve": yaml_path.stem, **result})
    return results


def _all_entries():
    """All entry directories of the literature."""
    return sorted(
        path
        for kind in ("svgdigitizer", "source_data")
        for path in (LITERATURE_DIR / kind).iterdir()
        if path.is_dir()
    )


def format_report(results):
    r"""
    Return the markdown report for ``{entry: results of check_entry}``.

    EXAMPLES::

        >>> print("\n".join(format_report({"a_2000_b_1": [{"curve": "a_2000_b_1_f1_solid",
        ...     "how": "panel a", "panel": "a", "findings": [("ok", "E: unit V"),
        ...     ("error", "j: unit mA / cm2 in the data, uA cm-2 in the figure")]}]})))
        # Figure label check
        <BLANKLINE>
        1 curves in 1 entries checked: 1 with errors, 0 with warnings.
        <BLANKLINE>
        SVG curves are checked if their figure has axis labels in the PDF text layer,
        source data curves always (CSV headers and area without the figure).
        <BLANKLINE>
        ## a_2000_b_1
        <BLANKLINE>
        ### a_2000_b_1_f1_solid (panel a): **error**
        <BLANKLINE>
        - ok: E: unit V
        - **error**: j: unit mA / cm2 in the data, uA cm-2 in the figure
        <BLANKLINE>

    """
    curves = [curve for entry in results.values() for curve in entry]
    worst = [_score(curve["findings"])[:1] or [0] for curve in curves]
    errors = sum(1 for w in worst if w[0] == SEVERITY["error"])
    warnings = sum(1 for w in worst if w[0] == SEVERITY["warning"])
    lines = [
        "# Figure label check",
        "",
        f"{len(curves)} curves in {len(results)} entries checked: {errors} with errors, "
        f"{warnings} with warnings.",
        "",
        "SVG curves are checked if their figure has axis labels in the PDF text layer,",
        "source data curves always (CSV headers and area without the figure).",
        "",
    ]
    names = {value: key for key, value in SEVERITY.items()}
    for entry, entry_results in results.items():
        lines += [f"## {entry}", ""]
        for curve in entry_results:
            status = names[(_score(curve["findings"])[:1] or [0])[0]]
            status = f"**{status}**" if status in ("error", "warning") else status
            lines += [f"### {curve['curve']} ({curve['how']}): {status}", ""]
            for finding, message in curve["findings"]:
                shown = f"**{finding}**" if finding in ("error", "warning") else finding
                lines.append(f"- {shown}: {message}")
            lines.append("")
    return lines


def check_figure_labels(entries=None, report=REPORT):
    r"""
    Check the curves of several entries (all if ``entries`` is ``None``) and write
    the markdown report. Returns ``{entry: results}`` for the entries with labels.
    """
    entries = _all_entries() if entries is None else [Path(e) for e in entries]
    results = {}
    for entry_dir in entries:
        entry_results = check_entry(entry_dir)
        if entry_results:
            results[entry_dir.name] = entry_results
    report = Path(report)
    report.parent.mkdir(parents=True, exist_ok=True)
    lines = format_report(results)
    report.write_text("\n".join(lines), encoding="utf-8")
    print(lines[2])
    print(f"Wrote {report.as_posix()}.")
    return results
