r"""
Check the spelling of water purification systems in the YAML metadata.

Only two spellings appear: ``Milli-Q`` for the product and ``Millipore`` for
the company. Variants that the publications print (MilliQ, Milli Q, MiliQ,
Millipore-Q) are written ``Milli-Q`` in the metadata. The printed spelling may
be recorded in a comment sentence of the form "Written MilliQ in the paper."

The check cannot tell whether a step names what the publication prints (a
company added or dropped); that remains part of the review.

EXAMPLES::

    >>> validate_water_systems()  # doctest: +SKIP
    Validation of water system spellings: checked 358 files, found 0 errors.
    []

"""

# ********************************************************************
#  This file is part of electrochemistry-data.
#
#        Copyright (C) 2027 Albert Engstfeld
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
import re
from pathlib import Path

import yaml

from echemdb_ecdata.bibliography import _print_validation_summary

# a comment sentence that records the printed spelling
_PRINTED_SPELLING = re.compile(r"Written [^.]*? in the (paper|SI|publication)\.")

# spellings of the product and of the company, the accepted one first
_SPELLINGS = (
    ("Milli-Q", re.compile(r"\bmillipore-q\b|\bmil+i[ \-\u2010\u2011]?q", re.IGNORECASE)),
    ("Millipore", re.compile(r"\bmil+ipore\b(?!-q\b)", re.IGNORECASE)),
)


def misspellings(text):
    r"""
    Return the spellings of water purification systems in ``text`` that differ
    from ``Milli-Q`` and ``Millipore``, each with the accepted spelling.

    EXAMPLES::

        >>> misspellings("Purified with a Millipore Milli-Q plus 185 system.")
        []
        >>> misspellings("Rinsed with MilliQ water.")
        [('MilliQ', 'Milli-Q')]
        >>> misspellings("ultrapure water (Millipore-Q)")
        [('Millipore-Q', 'Milli-Q')]
        >>> misspellings("Purified with a Milli Q system from millipore.")
        [('Milli Q', 'Milli-Q'), ('millipore', 'Millipore')]
        >>> misspellings("Purified with a MiliQplus 185 system.")
        [('MiliQ', 'Milli-Q')]
        >>> misspellings("Written MilliQ in the paper.")
        []
        >>> misspellings("Purified with a Millipore Super Q system.")
        []

    """
    text = _PRINTED_SPELLING.sub("", text)
    found = []
    for accepted, pattern in _SPELLINGS:
        found.extend(
            (match.start(), match.group(), accepted)
            for match in pattern.finditer(text)
            if match.group() != accepted
        )
    return [(spelling, accepted) for _, spelling, accepted in sorted(found)]


def _strings(node, path=""):
    r"""
    Yield the field path and value of every string in the loaded YAML ``node``.

    EXAMPLES::

        >>> list(_strings({"a": [{"b": "x"}, "y"], "c": 1}))
        [('a[0].b', 'x'), ('a[1]', 'y')]

    """
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{path}.{key}" if path else str(key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _strings(value, f"{path}[{index}]")
    elif isinstance(node, str):
        yield path, node


def validate_water_systems(literature_dir="literature"):
    r"""
    Validate that the YAML files below ``literature_dir`` spell water
    purification systems ``Milli-Q`` and ``Millipore``.

    Returns a list of error messages.

    EXAMPLES::

        >>> import os, tempfile
        >>> with tempfile.TemporaryDirectory() as tmp:  # doctest: +ELLIPSIS
        ...     for name, text in [("ok", "steps:\n  - Purified with a Milli-Q system.\n"),
        ...                        ("variant", "steps:\n  - Rinsed with MilliQ water.\n")]:
        ...         with open(os.path.join(tmp, f"{name}.yaml"), "w") as f:
        ...             _ = f.write(text)
        ...     errors = validate_water_systems(tmp)
        WATER SYSTEM: 'MilliQ' in steps[0] of ...variant.yaml. Write 'Milli-Q' ...
        Validation of water system spellings: checked 2 files, found 1 errors.

    """
    yaml_files = sorted(glob.glob(f"{literature_dir}/**/*.yaml", recursive=True))
    errors = []
    for yaml_file in yaml_files:
        metadata = yaml.safe_load(Path(yaml_file).read_text(encoding="utf-8"))
        for path, value in _strings(metadata):
            for spelling, accepted in misspellings(value):
                errors.append(
                    f"WATER SYSTEM: {spelling!r} in {path} of {yaml_file}. "
                    f"Write {accepted!r} (the printed spelling may go into a "
                    f'comment: "Written {spelling} in the paper.").'
                )

    _print_validation_summary("water system spellings", len(yaml_files), errors)
    return errors
