r"""
Tags of a curve derived from the components of its electrolyte.

The tags of a curated curve (the ``tags`` label of an SVG, or
``experimental.tags`` of source data) are not printed in the publication. They
follow curation rules and are derived from the electrolyte:

* ``SHA`` (specific halide adsorption) when a halide salt or acid is a component
  (fluoride, chloride, bromide, iodide; not oxyanions such as perchlorate),
* ``UPD`` (underpotential deposition) when a salt of a metal that is deposited
  at underpotential is a component (for example ``CuSO4*5H2O``),
* ``COOR``, ``FAOR`` and ``MOR`` for CO, formic acid (formate) and methanol,
* ``BCV`` (blank cyclic voltammogram) unless one of the reactant tags applies.

Other tags (``HER``, ``OER``, ``ORR``, ...) depend on the context of the entry
and are kept as they are.

EXAMPLES::

    >>> expected_tags(["water", "HClO4", "KBr"])
    ['BCV', 'SHA']
    >>> compare_tags(["BCV"], ["water", "KCl"])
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

import re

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

        >>> [halide(n) for n in ("KClO4", "HClO4", "BMIm-BF4", "KBrO3", "water")]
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

        >>> [upd_metal(n) for n in ("CO", "CsF", "Cs2SO4", "water", "Ar")]
        [None, None, None, None, None]

    """
    match = _METAL.match(_formula(name))
    return match.group(1) if match else None


def reasons(components):
    r"""
    The tags the rules derive from the component names, with the component that
    decides each tag: ``{tag: reason}``.

    EXAMPLES::

        >>> reasons(["water", "H2SO4", "CuSO4*5H2O", "Ar"])
        {'UPD': 'CuSO4*5H2O contains Cu (UPD)', 'BCV': 'no reactant (BCV)'}
        >>> reasons(["water", "HClO4", "HCOOH"])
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

        >>> expected_tags(["water", "HClO4"])
        ['BCV']
        >>> expected_tags(["water", "NaOH", "NaF"])
        ['BCV', 'SHA']
        >>> expected_tags(["water", "HClO4", "CO"])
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

        >>> compare_tags(["BCV", "SHA"], ["water", "HClO4", "KBr"])
        ('agree', ['BCV', 'SHA'], 'no reactant (BCV); KBr is a halide (SHA)')
        >>> compare_tags(["BCV", "HER", "SHA"], ["water", "NaOH", "NaBr"])[:2]
        ('agree', ['BCV', 'SHA', 'HER'])
        >>> compare_tags(["BCV"], ["water", "H2SO4", "CuSO4*5H2O"])
        ('differs', ['BCV', 'UPD'], 'CuSO4*5H2O contains Cu (UPD)')
        >>> compare_tags(["BCV", "Cu UPD"], ["water", "HClO4", "Cu"])
        ('differs', ['BCV', 'UPD'], 'spelled UPD instead of Cu UPD')
        >>> compare_tags(["BCV", "SHA"], ["water", "HClO4"])
        ('differs', ['BCV'], 'no halide in the electrolyte (no SHA)')
        >>> compare_tags([], ["water", "HClO4"])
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
