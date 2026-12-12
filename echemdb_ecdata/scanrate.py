r"""
Find scan rates in the text of a publication.

The scan rate of a curated curve (the ``scan rate`` label of an SVG, or
``dataDescription.scanRate`` of source data) can be compared with the scan rates
printed in the caption of its figure, in the figure, in the sentences of the
running text that cite the figure, and in the experimental section.

EXAMPLES::

    >>> [r["text"] for r in scan_rates("CVs at 50 mV s-1 in 0.1 M HClO4.")]
    ['50 mV s-1']
    >>> rate_values(scan_rates("dE/dt = 10, 20 and 50 mV/s")[0])
    [0.01, 0.02, 0.05]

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

from echemdb_ecdata.pdftext import (
    find_experimental_section,
    find_figure_captions,
    ocr_number,
    pages_to_text,
)

_NUMBER = r"\d+(?:\.\d+)?"
#: A number, also with OCR look-alikes of 1 and 0 ("IO mV s-1" for 10 mV s-1).
_OCR_NUMBER = r"(?:\d|(?<![A-Za-z])[IlO](?=[\dIlO]))[\dIlO]*(?:\.[\dIlO]+)?"
_OCR_DIGITS = str.maketrans("IlO", "110")
#: A list of numbers before the unit: "10, 20, 50 and 100", "from 10 to 100", "10-100".
_NUMBERS = (
    rf"(?:(?:from|between)\s+)?{_OCR_NUMBER}"
    rf"(?:\s*(?:,\s*(?:and\s+|or\s+)?|\s(?:and|or|to)\s|[-–])\s*{_OCR_NUMBER})*"
)
#: The unit of a scan rate: "mV s-1", "mV/s", "mV s^-1", "mV·s−1", "mV sec-1", "V s⁻¹", and
#: the minus of "s-1" lost or misread in scans ("mV s1", "mV sy1", "mV sÿ1", "mV s21", "mV s-l",
#: a control character of the font encoding, "mYs- 1", 'mV s" I', "mV s- ~", "mV s- ]",
#: "mVs@1", "mV s - '"; a control character for the multiplication dot ("mV \x01 s\xff1").
_UNIT = (
    r"(?P<prefix>[mµμu]?)[VY]\s*"
    r"(?:/\s*(?:s|sec)\b"
    r"|[·⋅.\x00-\x08]?\s*(?:[sS]|sec)\s*"
    r"(?:\^?\s*[-−–~yÿ2@\"\x00-\x08]?\s*[1lI~\]'](?![0-9A-Za-z])|⁻¹|\(-1\)))"
)
SCAN_RATE = re.compile(rf"(?P<numbers>{_NUMBERS})\s*{_UNIT}")
_FACTOR = {"": 1.0, "m": 1e-3, "µ": 1e-6, "μ": 1e-6, "u": 1e-6}


def scan_rates(text):
    r"""
    Return the scan rates in a text: dictionaries with the matched ``text``, the
    ``numbers`` as printed, the unit ``prefix`` and whether the numbers give a
    ``range`` (``from 10 to 100 mV/s``, ``10-100 mV/s``).

    EXAMPLES::

        >>> [r["text"] for r in scan_rates("at 50 mV/s and 0.1 V s^-1; 5 mV·s−1; 2 mV sec-1")]
        ['50 mV/s', '0.1 V s^-1', '5 mV·s−1', '2 mV sec-1']
        >>> [r["text"] for r in scan_rates("50 mVs-1, 20 mV s⁻¹, 10 V/s")]
        ['50 mVs-1', '20 mV s⁻¹', '10 V/s']

    Scans lose or misread the minus of ``s-1``::

        >>> [r["text"] for r in scan_rates("10 mV s1; 50 mV sy1; 10 mV sÿ1; 50 mV s21")]
        ['10 mV s1', '50 mV sy1', '10 mV sÿ1', '50 mV s21']
        >>> [r["numbers"] for r in scan_rates("50 mV s-l; 10 mV s\x011)")]
        ['50', '10']
        >>> [rate_values(r) for r in scan_rates('a 10mYs- 1 sweep; rate IOmV s" I. at 2mVS-I.')]
        [[0.01], [0.01], [0.002]]
        >>> scan_rates("PIO mV s-1")
        []
        >>> texts = "50 mVs@1; 100 mV \x01 s\xff1; lO mV s - '; 0.01 Vs\x00 1"
        >>> [rate_values(r) for r in scan_rates(texts)]
        [[0.05], [0.1], [0.01], [0.01]]

    Not every "mV" is a scan rate::

        >>> scan_rates("a 150 mV shift is seen in Fig. 2")
        []

        >>> scan_rates("from 10 to 500 mV s-1")[0]["range"]
        True
        >>> scan_rates("E = 50 mV, s = 3")
        []

    """
    rates = []
    for match in SCAN_RATE.finditer(text):
        numbers = match.group("numbers")
        rates.append(
            {
                "text": match.group(0),
                "start": match.start(),
                "numbers": numbers,
                "prefix": match.group("prefix"),
                "range": bool(re.search(r"\bto\b|\bbetween\b|[-–]", numbers)),
            }
        )
    return rates


def rate_values(rate):
    r"""
    Return the values of a scan rate found by :func:`scan_rates` in V/s.

    EXAMPLES::

        >>> rate_values(scan_rates("0.05 V/s")[0])
        [0.05]
        >>> rate_values(scan_rates("1, 2 or 5 µV s-1")[0])
        [1e-06, 2e-06, 5e-06]

    """
    factor = _FACTOR[rate["prefix"]]
    numbers = rate["numbers"].translate(_OCR_DIGITS)
    return [round(float(n) * factor, 12) for n in re.findall(_NUMBER, numbers)]


def matches(value, rate):
    r"""
    Whether a scan rate in V/s is one of the values of a scan rate found in a text
    (or lies within its range).

    EXAMPLES::

        >>> matches(0.05, scan_rates("50 mV s-1")[0])
        True
        >>> matches(0.02, scan_rates("10 to 100 mV s-1")[0])
        True
        >>> matches(0.02, scan_rates("10 and 100 mV s-1")[0])
        False

    """
    values = rate_values(rate)
    if rate["range"] and len(values) == 2:
        low, high = sorted(values)
        return low * (1 - 1e-9) <= value <= high * (1 + 1e-9)
    return any(abs(value - v) <= 1e-9 * max(abs(v), 1e-12) for v in values)


def citing_sentences(sources, figure):
    r"""
    Return the sentences of the running text that cite a figure (``Fig. 3``,
    ``Figure 3b``, ``Figs. 3 and 4`` is not resolved).

    EXAMPLES::

        >>> text = "Text. As shown in Fig. 2b, the rate was 50 mV/s. Fig. 3 differs.\n"
        >>> sources = {"paper": {1: text}}
        >>> citing_sentences(sources, "2")
        ['As shown in Fig. 2b, the rate was 50 mV/s.']

    """
    number = ocr_number(figure.lstrip("S"))
    supplement = "S" if figure.startswith("S") else ""
    cite = re.compile(
        rf"\bFig(?:ure)?s?\.?\s*{supplement}{number}(?![0-9])(?:[a-z]\b|\b|(?=[(,;.]))",
        re.I,
    )
    sentences = []
    for pages in sources.values():
        text = re.sub(r"\s+", " ", pages_to_text(pages))
        text = re.sub(r"=== page \d+ ===", " ", text)
        for sentence in re.split(
            r"(?<=[.!?])\s+(?=[A-Z(])(?<!Fig\. )(?<!Figs\. )", text
        ):
            if cite.search(sentence):
                sentences.append(sentence.strip())
    return sentences


#: A caption that refers to the caption of another figure ("Fig. 4. As Fig. 1 for Pt(544).").
_AS_FIGURE = re.compile(
    r"^\W*(?:Fig(?:ure)?s?\.?|FIG(?:URE)?S?\.?)\s*S?[0-9Il|Oo]+[a-z]?\W*"
    r"(?:As|Same as|Similar to|As in|Same as in)\s+(?:in\s+)?"
    r"Fig(?:ure)?\.?\s*(?P<figure>S?[0-9Il|]+)"
)


def caption_texts(sources, figure):
    r"""
    Return the likely captions of a figure (score 2 of
    :func:`echemdb_ecdata.pdftext.find_figure_captions`), followed by the captions of
    the figure it refers to ("As Fig. 1 for Pt(544)").

    EXAMPLES::

        >>> sources = {"paper": {
        ...     1: "Fig. 1. CVs (a) without and (b) with Cu at 20 mV s-1 and 0.2 mV s-1.\n",
        ...     2: "Fig. 4. As Fig. 1 for Pt(544).\n",
        ... }}
        >>> [c[:12] for c in caption_texts(sources, "4")]
        ['Fig. 4. As F', 'Fig. 1. CVs ']

    """
    texts = [
        c["text"] for c in find_figure_captions(sources, figure) if c["score"] == 2
    ]
    for text in list(texts):
        match = _AS_FIGURE.match(text)
        if match:
            other = match.group("figure").translate(str.maketrans("Il|", "111"))
            if other != figure:
                texts += [
                    c["text"]
                    for c in find_figure_captions(sources, other)
                    if c["score"] == 2
                ]
    return texts


#: A panel label in a caption: "(a)", "(B)", "a)". Not a reference to a panel of a
#: figure ("Fig. 1(a)", "Figs. l(b)-7(b)") and not part of a word ("Pt(a)").
_PANEL = re.compile(
    r"(?<![\w.])\((?P<paren>[a-hA-H])\)|(?:(?<=^)|(?<=[\s;,:]))(?P<bare>[a-h])\)(?=\s)"
)
#: An inset without a panel label of its own ("The inset shows", not "Inset (a)").
_INSET = re.compile(r"\b[Ii]nsets?\b(?!\s*\(?[a-hA-H]\))")
#: Abbreviations that end with a period inside a sentence.
_ABBREVIATION = re.compile(
    r"\b(?:Figs?|FIGS?|vs|ref|refs|Ref|Refs|Eq|eq|Eqs|ca|al|approx|resp|No)\.$"
)


def _sentences(text):
    r"""
    Split a caption into sentences.

    EXAMPLES::

        >>> _sentences("Fig. 1. CVs vs. RHE at 0.1 V/s. (b) Detail as in Fig. 2.")
        ['Fig. 1.', 'CVs vs. RHE at 0.1 V/s.', '(b) Detail as in Fig. 2.']

    """
    sentences = []
    for part in re.split(r"(?<=\.)\s+(?=[A-Z(])", text):
        if sentences and _ABBREVIATION.search(sentences[-1]):
            sentences[-1] += " " + part
        else:
            sentences.append(part)
    return sentences


def _markers(sentence):
    r"""
    Return the panel labels of a sentence as ``(position, panel)``, panels in lower
    case, ``inset`` for an inset without a label.

    EXAMPLES::

        >>> _markers("(a) Rh(111) and (B) Rh(100), as in Fig. 1(c); the inset shows a)")
        [(0, 'a'), (16, 'b'), (50, 'inset')]

    """
    found = [
        (m.start(), (m.group("paren") or m.group("bare")).lower())
        for m in _PANEL.finditer(sentence)
        if not re.search(r"Figs?\.?\s*\S{0,3}\s*$", sentence[: m.start()])
    ]
    found += [(m.start(), "inset") for m in _INSET.finditer(sentence)]
    return sorted(found)


def _split_values(rate):
    r"""
    Split a scan rate that lists several values into one scan rate per value.

    EXAMPLES::

        >>> [r["numbers"] for r in _split_values(scan_rates("at 20 and 0.2 mV/s")[0])]
        ['20', '0.2']

    """
    if rate["range"]:
        return [rate]
    numbers = re.findall(_OCR_NUMBER, rate["numbers"])
    return [dict(rate, numbers=number) for number in numbers]


def panel_rates(caption):
    r"""
    Return the scan rates of a caption by panel: ``{panel: [rate, ...]}`` with the
    panels in lower case (``inset`` for an inset without a label) and ``""`` for the
    rates that are tied to no panel.

    A sentence with one panel label gives its scan rates to that panel::

        >>> def show(caption):
        ...     return {k: [r["numbers"] for r in v] for k, v in panel_rates(caption).items()}
        >>> show("Fig. 6. The CV (10 mV/s) is shown in (a). The X-ray scans (1 mV/s) in (b).")
        {'a': ['10'], 'b': ['1']}

    Panels and scan rates are paired in order when the sentence says
    "respectively"::

        >>> show("Fig. 1. CVs in (a) the absence and (b) the presence of Cu at "
        ...      "20 mV s- 1 and 0.2 mV s- 1 respectively.")
        {'a': ['20'], 'b': ['0.2']}
        >>> show("CVs of (a) Au and (b) Pt at 50 and 10 mV/s, respectively.")
        {'a': ['50'], 'b': ['10']}

    Otherwise a scan rate belongs to the panel label before it::

        >>> show("Fig I. CVs (a) dipping technique, scan rate lO mV s - ' "
        ...      "(b) XAS cell, scan rate 20 mV s - '")
        {'a': ['lO'], 'b': ['20']}
        >>> show("Fig. 1. CVs at 20 mV/s. Inset (a) shows the double layer at 10 mV/s.")
        {'': ['20'], 'a': ['10']}
        >>> show("Figure 1. CVs, s = 5 mV s-1. The inset presents Pt(111), s = 50 mV s-1.")
        {'': ['5'], 'inset': ['50']}
        >>> show("Fig. 2. CVs of (a) Au and (b) Pt. The scan rate was 50 mV/s.")
        {'': ['50']}

    """
    found = {}
    for sentence in _sentences(caption):
        markers = _markers(sentence)
        rates = scan_rates(sentence)
        panels = list(dict.fromkeys(panel for _, panel in markers))
        values = [v for r in rates for v in _split_values(r)]
        if not markers:
            found.setdefault("", []).extend(rates)
        elif len(panels) == 1:
            found.setdefault(panels[0], []).extend(rates)
        elif re.search(r"respectiv", sentence) and len(values) == len(panels):
            for panel, value in zip(panels, values):
                found.setdefault(panel, []).append(value)
        else:
            for rate in rates:
                before = [panel for start, panel in markers if start < rate["start"]]
                found.setdefault(before[-1] if before else "", []).append(rate)
    return {k: v for k, v in found.items() if v}


def caption_panel_rates(captions, panel):
    r"""
    Return the scan rates that the captions of a figure tie to one ``panel`` (``a``,
    ``inset``; an empty list for no panel, ``main`` or a panel without a rate of its
    own).

    EXAMPLES::

        >>> captions = ["Fig. 4. As Fig. 1 for Pt(544).",
        ...             "Fig. 1. CVs of (a) Au and (b) Pt at 20 and 0.2 mV/s respectively."]
        >>> [r["numbers"] for r in caption_panel_rates(captions, "b")]
        ['0.2']
        >>> caption_panel_rates(captions, "main")
        []

    """
    if not panel:
        return []
    panel = panel.lower()
    return [r for caption in captions for r in panel_rates(caption).get(panel, [])]


#: Where scan rates of a figure are looked for, most specific first.
SOURCES = ("panel", "caption", "figure", "text", "experimental", "paper")


def figure_rates(sources, figure, figure_text="", panel=None):
    r"""
    Return the scan rates found for a figure, by source: the rates its caption ties
    to the ``panel`` of the curve (see :func:`panel_rates`), its ``caption`` (and the
    caption it refers to), the text printed in the ``figure`` (``figure_text``,
    read from the image), the sentences of the running ``text`` that cite it, the
    ``experimental`` section, and the whole ``paper``.

    EXAMPLES::

        >>> text = "2. Experimental\nCVs at 50 mV/s.\n3. Results\nFig. 1. CVs at 10 mV s-1.\n"
        >>> sources = {"paper": {1: text}}
        >>> rates = figure_rates(sources, "1")
        >>> {k: [r["text"] for r in v] for k, v in rates.items()}["caption"]
        ['10 mV s-1']
        >>> locate(0.05, rates)
        ('experimental', '50 mV/s')

    """
    experimental = " ".join(s["text"] for s in find_experimental_section(sources))
    paper = " ".join(pages_to_text(pages) for pages in sources.values())
    captions = caption_texts(sources, figure)
    return {
        "panel": caption_panel_rates(captions, panel),
        "caption": [r for t in captions for r in scan_rates(t)],
        "figure": scan_rates(figure_text),
        "text": [r for s in citing_sentences(sources, figure) for r in scan_rates(s)],
        "experimental": scan_rates(experimental),
        "paper": scan_rates(paper),
    }


def locate(value, rates):
    r"""
    Return ``(source, text)`` of the most specific scan rate in ``rates`` (see
    :func:`figure_rates`) that matches ``value`` (V/s), or None.
    """
    for source in SOURCES:
        for rate in rates.get(source, []):
            if matches(value, rate):
                return source, rate["text"]
    return None
