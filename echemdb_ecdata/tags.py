r"""
Tags of a curve derived from the components of its electrolyte.

The tags of a curated curve live in ``experimental.tags`` of its YAML, for SVG
curves and source data alike. A ``tags`` text label in an SVG (as svgdigitizer
documents it) is moved to the YAML by :func:`move_svg_tags`
(``pixi run fix-svg-tags``), so the tags are stored in one place only.

The tags are not printed in the publication. They follow curation rules and are
derived from the electrolyte:

* ``SHA`` (specific halide adsorption) when a halide salt or acid is a component
  (fluoride, chloride, bromide, iodide; not oxyanions such as perchlorate),
* ``UPD`` (underpotential deposition) when a salt of a metal that is deposited
  at underpotential is a component (for example ``CuSO4*5H2O``),
* ``COOR``, ``FAOR`` and ``MOR`` for CO, formic acid (formate) and methanol,
* ``BCV`` (blank cyclic voltammogram) unless one of the reactant tags applies.

Other tags (``HER``, ``OER``, ``ORR``, ...) depend on the context of the entry
and are kept as they are.

EXAMPLES::

    >>> expected_tags(["H2O", "HClO4", "KBr"])
    ['BCV', 'SHA']
    >>> compare_tags(["BCV"], ["H2O", "KCl"])
    ('differs', ['BCV', 'SHA'], 'KCl is a halide (SHA)')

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

import glob
import os
import re

import yaml

#: The tags the rules decide, in the order of a proposed tag list.
RULE_TAGS = ("BCV", "SHA", "UPD", "COOR", "FAOR", "MOR")

#: Tags of a reactant; ``BCV`` applies only without them.
REACTANT_TAGS = ("COOR", "FAOR", "MOR")

_CATION = r"(?:H|Li|Na|K|Rb|Cs|NH4|Mg|Ca|Sr|Ba)\d*"
_HALIDE = re.compile(rf"^{_CATION}(F|Cl|Br|I)\d*$")

#: Metals deposited at underpotential on the electrodes of the database.
UPD_METALS = (
    "Cu",
    "Ag",
    "Pb",
    "Bi",
    "Cd",
    "Zn",
    "Tl",
    "Sn",
    "Hg",
    "Pd",
    "Sb",
    "Se",
    "Te",
)
_METAL = re.compile(rf"^({'|'.join(UPD_METALS)})(?![a-z])")

_REACTANTS = {
    "COOR": re.compile(r"^(?:CO|carbon monoxide)$", re.I),
    "FAOR": re.compile(r"^(?:HCOOH|HCOO\w+|formic acid|\w* ?formate)$", re.I),
    "MOR": re.compile(r"^(?:CH3OH|MeOH|methanol)$", re.I),
}

_UPD_TAG = re.compile(r"^(?:\w+ )?UPD$")


def _formula(name):
    r"""
    The formula of a component name without water of crystallization.

    EXAMPLES::

        >>> _formula("CuSO4*5H2O")
        'CuSO4'
        >>> _formula(" KBr ")
        'KBr'

    """
    return (name or "").split("*")[0].strip()


def halide(name):
    r"""
    The halide of a component (``F``, ``Cl``, ``Br``, ``I``) or None.

    EXAMPLES::

        >>> [halide(n) for n in ("KBr", "HCl", "CsF", "NaI", "CaCl2", "NH4Cl")]
        ['Br', 'Cl', 'F', 'I', 'Cl', 'Cl']

    Oxyanions and ionic liquids are no halides::

        >>> [halide(n) for n in ("KClO4", "HClO4", "BMIm-BF4", "KBrO3", "H2O")]
        [None, None, None, None, None]

    """
    match = _HALIDE.match(_formula(name))
    return match.group(1) if match else None


def upd_metal(name):
    r"""
    The metal of a component that is deposited at underpotential, or None.

    EXAMPLES::

        >>> [upd_metal(n) for n in ("CuSO4*5H2O", "Cu", "AgNO3", "Pb(ClO4)2")]
        ['Cu', 'Cu', 'Ag', 'Pb']

    CO is no cobalt, Cs no metal of this list::

        >>> [upd_metal(n) for n in ("CO", "CsF", "Cs2SO4", "H2O", "Ar")]
        [None, None, None, None, None]

    """
    match = _METAL.match(_formula(name))
    return match.group(1) if match else None


def reasons(components):
    r"""
    The tags the rules derive from the component names, with the component that
    decides each tag: ``{tag: reason}``.

    EXAMPLES::

        >>> reasons(["H2O", "H2SO4", "CuSO4*5H2O", "Ar"])
        {'UPD': 'CuSO4*5H2O contains Cu (UPD)', 'BCV': 'no reactant (BCV)'}
        >>> reasons(["H2O", "HClO4", "HCOOH"])
        {'FAOR': 'HCOOH is a reactant (FAOR)'}

    """
    found = {}
    for name in components:
        name = (name or "").strip()
        if halide(name) and "SHA" not in found:
            found["SHA"] = f"{name} is a halide (SHA)"
        if upd_metal(name) and "UPD" not in found:
            found["UPD"] = f"{name} contains {upd_metal(name)} (UPD)"
        for tag, pattern in _REACTANTS.items():
            if pattern.match(_formula(name)) and tag not in found:
                found[tag] = f"{name} is a reactant ({tag})"
    if not any(tag in found for tag in REACTANT_TAGS):
        found["BCV"] = "no reactant (BCV)"
    return found


def expected_tags(components):
    r"""
    The tags the rules derive from the component names, in the order of RULE_TAGS.

    EXAMPLES::

        >>> expected_tags(["H2O", "HClO4"])
        ['BCV']
        >>> expected_tags(["H2O", "NaOH", "NaF"])
        ['BCV', 'SHA']
        >>> expected_tags(["H2O", "HClO4", "CO"])
        ['COOR']
        >>> expected_tags(["BMPyr-TFSI", "Li-TFSI"])
        ['BCV']

    """
    found = reasons(components)
    return [tag for tag in RULE_TAGS if tag in found]


def normalize(tag):
    r"""
    A tag in the spelling of the rules (``Cu UPD`` is ``UPD``).

    EXAMPLES::

        >>> [normalize(t) for t in ("Cu UPD", "UPD", " BCV", "HER")]
        ['UPD', 'UPD', 'BCV', 'HER']

    """
    tag = tag.strip()
    return "UPD" if _UPD_TAG.match(tag) else tag


def compare_tags(tags, components):
    r"""
    Compare curated tags with the tags derived from the electrolyte components.

    Returns ``(status, proposed tags, evidence)`` with status ``agree`` or
    ``differs``. The proposal holds the tags of the rules followed by the other
    curated tags (``HER``, ...) in their order.

    EXAMPLES::

        >>> compare_tags(["BCV", "SHA"], ["H2O", "HClO4", "KBr"])
        ('agree', ['BCV', 'SHA'], 'no reactant (BCV); KBr is a halide (SHA)')
        >>> compare_tags(["BCV", "HER", "SHA"], ["H2O", "NaOH", "NaBr"])[:2]
        ('agree', ['BCV', 'SHA', 'HER'])
        >>> compare_tags(["BCV"], ["H2O", "H2SO4", "CuSO4*5H2O"])
        ('differs', ['BCV', 'UPD'], 'CuSO4*5H2O contains Cu (UPD)')
        >>> compare_tags(["BCV", "Cu UPD"], ["H2O", "HClO4", "Cu"])
        ('differs', ['BCV', 'UPD'], 'spelled UPD instead of Cu UPD')
        >>> compare_tags(["BCV", "SHA"], ["H2O", "HClO4"])
        ('differs', ['BCV'], 'no halide in the electrolyte (no SHA)')
        >>> compare_tags([], ["H2O", "HClO4"])
        ('differs', ['BCV'], 'no reactant (BCV)')

    """
    tags = [t.strip() for t in tags if t.strip()]
    found = reasons(components)
    expected = [tag for tag in RULE_TAGS if tag in found]
    others = [t for t in tags if normalize(t) not in RULE_TAGS]
    proposed = expected + others
    have = {normalize(t) for t in tags}
    renamed = [t for t in tags if normalize(t) != t]
    if have == set(proposed) and not renamed:
        return (
            "agree",
            proposed,
            "; ".join(found[tag] for tag in RULE_TAGS if tag in found),
        )
    evidence = [found[tag] for tag in expected if tag not in have]
    for tag in RULE_TAGS:
        if tag in have and tag not in found:
            evidence.append(_absent(tag))
    evidence += [f"spelled {normalize(t)} instead of {t}" for t in renamed]
    return "differs", proposed, "; ".join(evidence)


def _absent(tag):
    r"""
    Why a curated rule tag does not apply.

    EXAMPLES::

        >>> _absent("BCV")
        'a reactant in the electrolyte (no BCV)'

    """
    return {
        "SHA": "no halide in the electrolyte (no SHA)",
        "UPD": "no metal salt in the electrolyte (no UPD)",
        "BCV": "a reactant in the electrolyte (no BCV)",
    }.get(tag, f"no reactant for {tag} in the electrolyte (no {tag})")


# --- where the tags are stored -------------------------------------------------

#: A ``<text>`` element of an SVG whose only content is the ``tags`` label.
#: svgdigitizer reads the label case-insensitively (``Tags: BCV``).
_SVG_TAG_TEXT = re.compile(
    r"[ \t]*<text\b(?:(?!</text>|>\s*[^<\s]).)*?>\s*tags\s*:(?P<value>[^<]*)"
    r"(?:(?!</text>|>\s*[^<\s]).)*?</text>(?:\r?\n)?",
    re.S | re.I,
)


def svg_tags(svg_text):
    r"""
    The tags of the ``tags`` label of an SVG, None without a label.

    EXAMPLES::

        >>> svg_tags('<svg><text id="t"><tspan>Tags: BCV, SHA </tspan></text></svg>')
        ['BCV', 'SHA']
        >>> svg_tags('<svg><text x="0">tags: BCV</text></svg>')
        ['BCV']
        >>> svg_tags('<svg><text><tspan>figure: 1a</tspan></text></svg>') is None
        True

    A ``<text>`` with more than the label is not taken (removing it would lose text)::

        >>> svg_tags('<text><tspan>figure: 1a</tspan><tspan>tags: BCV</tspan></text>') is None
        True

    """
    match = _SVG_TAG_TEXT.search(svg_text)
    if match is None:
        return None
    return [t.strip() for t in match.group("value").split(",") if t.strip()]


def remove_svg_tags(svg_text):
    r"""
    The SVG without the ``<text>`` element of its ``tags`` label.

    EXAMPLES::

        >>> svg = '''<g>
        ...     <text
        ...        inkscape:label="figure"><tspan>figure: 1a</tspan></text>
        ...     <text
        ...        inkscape:label="tags"><tspan
        ...          x="1">tags: BCV</tspan></text>
        ... </g>'''
        >>> print(remove_svg_tags(svg))
        <g>
            <text
               inkscape:label="figure"><tspan>figure: 1a</tspan></text>
        </g>

    """
    return _SVG_TAG_TEXT.sub("", svg_text, count=1)


def insert_yaml_tags(yaml_text, tags):
    r"""
    The YAML text with ``experimental.tags`` set to ``tags`` as the first entry of
    ``experimental``. A missing ``experimental`` section is added before ``system``
    (or before ``echemdbSchemaVersion``). The rest of the text is kept as it is.

    EXAMPLES::

        >>> text = "source:\n  figure: 1\nexperimental:\n  operationParameters: {}\nsystem: {}\n"
        >>> print(insert_yaml_tags(text, ["BCV", "SHA"]))
        source:
          figure: 1
        experimental:
          tags:
          - BCV
          - SHA
          operationParameters: {}
        system: {}
        <BLANKLINE>
        >>> print(insert_yaml_tags("source: {}\nsystem: {}\nechemdbSchemaVersion: 1\n", ["BCV"]))
        source: {}
        experimental:
          tags:
          - BCV
        system: {}
        echemdbSchemaVersion: 1
        <BLANKLINE>

    The line endings of the file are kept::

        >>> insert_yaml_tags("experimental:\r\n  operationParameters: {}\r\n", ["BCV"])
        'experimental:\r\n  tags:\r\n  - BCV\r\n  operationParameters: {}\r\n'

    """
    newline = "\r\n" if "\r\n" in yaml_text else "\n"
    block = f"  tags:{newline}" + "".join(f"  - {tag}{newline}" for tag in tags)
    if re.search(r"^experimental:[ \t]*\r?\n", yaml_text, re.M):
        return re.sub(
            r"^experimental:[ \t]*\r?\n",
            lambda m: m.group(0) + block,
            yaml_text,
            count=1,
            flags=re.M,
        )
    for key in ("system", "echemdbSchemaVersion"):
        match = re.search(rf"^{key}:", yaml_text, re.M)
        if match:
            start = match.start()
            return (
                yaml_text[:start]
                + f"experimental:{newline}"
                + block
                + yaml_text[start:]
            )
    return yaml_text.rstrip("\r\n") + f"{newline}experimental:{newline}" + block


def _yaml_tags(yaml_text):
    r"""
    The ``experimental.tags`` of a YAML text, None without.

    EXAMPLES::

        >>> _yaml_tags("experimental:\n  tags:\n  - BCV\n"), _yaml_tags("source: {}\n")
        (['BCV'], None)

    """
    data = yaml.safe_load(yaml_text) or {}
    tags = (data.get("experimental") or {}).get("tags")
    return [str(t).strip() for t in tags] if tags else None


def move_tags(svg_text, yaml_text):
    r"""
    Move the ``tags`` label of an SVG to ``experimental.tags`` of its YAML.

    Returns ``(status, svg_text, yaml_text)``. Status is ``moved`` (YAML had no
    tags), ``duplicate`` (YAML had the same tags, the label is removed),
    ``conflict`` (the tags differ: nothing is changed, the curator chooses) or
    ``none`` (no label).

    EXAMPLES::

        >>> svg = '<svg><text><tspan>tags: BCV, SHA</tspan></text></svg>'
        >>> text = "experimental:\n  operationParameters: {}\n"
        >>> status, svg_text, yaml_text = move_tags(svg, text)
        >>> status, svg_text
        ('moved', '<svg></svg>')
        >>> print(yaml_text)
        experimental:
          tags:
          - BCV
          - SHA
          operationParameters: {}
        <BLANKLINE>
        >>> move_tags(svg, "experimental:\n  tags:\n  - SHA\n  - BCV\n")[0:2]
        ('duplicate', '<svg></svg>')
        >>> move_tags(svg, "experimental:\n  tags:\n  - BCV\n")[0]
        'conflict'
        >>> move_tags('<svg></svg>', "source: {}\n")[0]
        'none'

    """
    label = svg_tags(svg_text)
    if label is None:
        return "none", svg_text, yaml_text
    current = _yaml_tags(yaml_text)
    if current is None:
        return "moved", remove_svg_tags(svg_text), insert_yaml_tags(yaml_text, label)
    if set(current) == set(label):
        return "duplicate", remove_svg_tags(svg_text), yaml_text
    return "conflict", svg_text, yaml_text


def move_svg_tags(literature_dir="literature/svgdigitizer", dry_run=False):
    r"""
    Move the ``tags`` labels of all SVGs to ``experimental.tags`` of their YAML
    (``pixi run fix-svg-tags``). Labels whose tags differ from the YAML list are
    left in place and reported: the curator chooses (see :func:`move_tags`).

    Returns the SVG files with a conflict.
    """
    counts = {"moved": 0, "duplicate": 0, "conflict": 0}
    conflicts = []
    for svg_file in sorted(glob.glob(os.path.join(literature_dir, "*", "*.svg"))):
        yaml_file = svg_file[: -len(".svg")] + ".yaml"
        if not os.path.exists(yaml_file):
            continue
        with open(svg_file, encoding="utf-8", newline="") as f:
            svg_text = f.read()
        with open(yaml_file, encoding="utf-8", newline="") as f:
            yaml_text = f.read()
        status, new_svg, new_yaml = move_tags(svg_text, yaml_text)
        if status == "none":
            continue
        counts[status] += 1
        if status == "conflict":
            conflicts.append(svg_file)
            print(
                f"CONFLICT {svg_file}: SVG label {', '.join(svg_tags(svg_text))}, "
                f"YAML {', '.join(_yaml_tags(yaml_text))}. Set experimental.tags to "
                "the tags you choose and delete the SVG label (or make both equal and "
                "run fix-svg-tags again)."
            )
            continue
        if dry_run:
            continue
        with open(svg_file, "w", encoding="utf-8", newline="") as f:
            f.write(new_svg)
        with open(yaml_file, "w", encoding="utf-8", newline="") as f:
            f.write(new_yaml)
    prefix = "Would move" if dry_run else "Moved"
    print(
        f"{prefix} {counts['moved']} SVG tags labels to the YAML, "
        f"{'would remove' if dry_run else 'removed'} {counts['duplicate']} labels "
        f"already in the YAML, {counts['conflict']} conflicts."
    )
    return conflicts


def validate_svg_tags(literature_dir="literature/svgdigitizer"):
    r"""
    Report SVGs that still have a ``tags`` label and YAMLs of SVG curves without
    ``experimental.tags``. Returns the number of problems.
    """
    problems = 0
    for svg_file in sorted(glob.glob(os.path.join(literature_dir, "*", "*.svg"))):
        yaml_file = svg_file[: -len(".svg")] + ".yaml"
        with open(svg_file, encoding="utf-8") as f:
            if svg_tags(f.read()) is not None:
                problems += 1
                print(f"{svg_file}: tags label in the SVG (run pixi run fix-svg-tags)")
        if os.path.exists(yaml_file):
            with open(yaml_file, encoding="utf-8") as f:
                if _yaml_tags(f.read()) is None:
                    problems += 1
                    print(f"{yaml_file}: no experimental.tags")
    print(f"{problems} tag problems.")
    return problems


def _components(data):
    r"""
    The names of the electrolyte components of a parsed YAML.

    EXAMPLES::

        >>> components = [{"name": "H2O"}, {"name": "KBr"}]
        >>> _components({"system": {"electrolyte": {"components": components}}})
        ['H2O', 'KBr']
        >>> _components({"system": {}})
        []

    """
    electrolyte = ((data or {}).get("system") or {}).get("electrolyte") or {}
    return [str(c.get("name", "")) for c in electrolyte.get("components") or []]


def validate_tags(literature_dir="literature"):
    r"""
    Compare ``experimental.tags`` of every YAML below ``literature_dir`` (SVG curves
    and source data) with the tags derived from its electrolyte components
    (:func:`compare_tags`). Prints each curve whose tags differ, with the proposed
    tags and the evidence, and returns the files that differ.

    EXAMPLES::

        >>> import os, tempfile
        >>> with tempfile.TemporaryDirectory() as tmp:  # doctest: +ELLIPSIS
        ...     for name, tags, salt in [("ok", "[BCV, SHA]", "KBr"), ("bad", "[BCV]", "KCl")]:
        ...         os.makedirs(os.path.join(tmp, name))
        ...         with open(os.path.join(tmp, name, f"{name}.yaml"), "w") as f:
        ...             _ = f.write(f"experimental:\n  tags: {tags}\nsystem:\n  electrolyte:\n"
        ...                         f"    components:\n    - name: H2O\n    - name: {salt}\n")
        ...     differs = validate_tags(tmp)
        TAGS DIFFER: ...bad.yaml has BCV, the rules propose BCV, SHA (KCl is a halide (SHA)).
        Validation of tags: checked 2 files, 1 differ.
        >>> len(differs)
        1

    """
    yaml_files = sorted(glob.glob(f"{literature_dir}/**/*.yaml", recursive=True))
    differs = []
    for yaml_file in yaml_files:
        with open(yaml_file, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        tags = [str(t) for t in (data.get("experimental") or {}).get("tags") or []]
        status, proposed, evidence = compare_tags(tags, _components(data))
        if status == "differs":
            differs.append(yaml_file)
            print(
                f"TAGS DIFFER: {yaml_file} has {', '.join(tags) or 'no tags'}, the rules "
                f"propose {', '.join(proposed)} ({evidence})."
            )
    print(
        f"Validation of tags: checked {len(yaml_files)} files, {len(differs)} differ."
    )
    return differs
