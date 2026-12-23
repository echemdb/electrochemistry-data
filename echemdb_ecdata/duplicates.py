r"""
Check that no mapping in the YAML metadata has the same key twice.

YAML parsers keep the last value of a key that occurs twice in a mapping and
drop the first one without a warning. The schema validation therefore never
sees a duplicate. Duplicates come for instance from merge conflicts that were
resolved by keeping both sides.

EXAMPLES::

    >>> validate_duplicate_keys()  # doctest: +SKIP
    Validation of duplicate keys: checked 358 files, found 0 errors.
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
from pathlib import Path

import yaml

from echemdb_ecdata.bibliography import _print_validation_summary


def duplicate_keys(text):
    r"""
    Return the keys that occur more than once in a mapping of the YAML
    ``text``, each with the line of its second occurrence.

    EXAMPLES::

        >>> duplicate_keys("a: 1\nb:\n  c: 2\n  c: 3\n")
        [('c', 4)]
        >>> duplicate_keys("a:\n  - c: 1\n  - c: 2\n")
        []
        >>> duplicate_keys("a:\n  - c: 1\n    c: 2\n")
        [('c', 3)]
        >>> duplicate_keys("")
        []

    """
    duplicates = []
    nodes = [yaml.compose(text, Loader=yaml.SafeLoader)]
    while nodes:
        node = nodes.pop()
        if isinstance(node, yaml.MappingNode):
            seen = set()
            for key, value in node.value:
                if key.value in seen:
                    duplicates.append((key.value, key.start_mark.line + 1))
                seen.add(key.value)
                nodes.append(value)
        elif isinstance(node, yaml.SequenceNode):
            nodes.extend(node.value)
    return sorted(duplicates, key=lambda duplicate: duplicate[1])


def validate_duplicate_keys(literature_dir="literature"):
    r"""
    Validate that no mapping in the YAML files below ``literature_dir`` has the
    same key twice.

    Returns a list of error messages.

    EXAMPLES::

        >>> import os, tempfile
        >>> with tempfile.TemporaryDirectory() as tmp:  # doctest: +ELLIPSIS
        ...     for name, text in [("ok", "a:\n  b: 1\n  c: 2\n"),
        ...                        ("twice", "a:\n  b: 1\n  b: 2\n")]:
        ...         with open(os.path.join(tmp, f"{name}.yaml"), "w") as f:
        ...             _ = f.write(text)
        ...     errors = validate_duplicate_keys(tmp)
        DUPLICATE KEY: 'b' occurs twice in its mapping, second time on line 3 of ...twice.yaml. ...
        Validation of duplicate keys: checked 2 files, found 1 errors.

    """
    yaml_files = sorted(glob.glob(f"{literature_dir}/**/*.yaml", recursive=True))
    errors = []
    for yaml_file in yaml_files:
        for key, line in duplicate_keys(Path(yaml_file).read_text(encoding="utf-8")):
            errors.append(
                f"DUPLICATE KEY: {key!r} occurs twice in its mapping, second time "
                f"on line {line} of {yaml_file}. Keep one key and merge the values."
            )

    _print_validation_summary("duplicate keys", len(yaml_files), errors)
    return errors
