r"""
Works cited in the metadata and their entries in ``bibliography.bib``.

Besides the publications of the dataset, the YAML files point to other works
by their DOI, for example ``preparationProcedure.references`` of an electrode
(papers that describe the preparation) or ``references`` of the
``electrochemicalCell``. These works are kept in the same
``literature/bibliography/bibliography.bib``, keyed with
``svgdigitizer.pdf.Pdf.build_identifier`` like all other entries. A work that
is a dataset entry itself is already in the file, so each work appears once.

An entry belongs to the dataset when a YAML file uses its key as
``source.citationKey``. This is derived from the YAML files, the bibliography
holds no marker. :func:`export_bib` writes only these entries to
``data/generated/bibliography/``.

:func:`validate_cited_dois` checks the cited DOIs against the bibliography
without any network access. :func:`add_bib_entries` downloads the BibTeX entry
of a new work from doi.org; it is only used when adding works.

EXAMPLES:

Validate the cited DOIs::

    >>> validate_cited_dois()  # doctest: +SKIP

Add the works cited by a new entry::

    >>> add_bib_entries(["10.1021/ja309886p"])  # doctest: +SKIP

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
import html
import os
import re
import sys
import time
from pathlib import Path

import requests
from pybtex.database import BibliographyData, Entry, parse_file, parse_string
from pybtex.exceptions import PybtexError
from svgdigitizer.pdf import Pdf

from echemdb_ecdata.bibliography import (
    _print_validation_summary,
    fix_bib_utf8,
    normalize_bib,
    validate_bib_utf8,
)
from echemdb_ecdata.validate import _doi_from_url, _read_yaml_metadata

BIB_PATH = "literature/bibliography/bibliography.bib"

#: Fields kept from the BibTeX entry that doi.org returns. Others, such as
#: ``url`` (the DOI again), ``ISSN``, ``month``, ``abstract`` or ``keywords``,
#: are not used in the bibliography.
KEPT_FIELDS = (
    "title",
    "journal",
    "booktitle",
    "series",
    "edition",
    "editor",
    "school",
    "institution",
    "volume",
    "number",
    "pages",
    "year",
    "publisher",
    "address",
    "doi",
)


def _yaml_files(literature_dir="literature"):
    r"""
    Return the input YAML files of svgdigitizer and source data, sorted.

    EXAMPLES::

        >>> files = _yaml_files()
        >>> all(f.endswith(".yaml") for f in files)
        True

    """
    return sorted(
        f
        for subdir in ("svgdigitizer", "source_data")
        for f in glob.glob(
            os.path.join(literature_dir, subdir, "**", "*.yaml"), recursive=True
        )
    )


def cited_dois(metadata):
    r"""
    Return the DOI URLs of ``metadata`` outside the top-level ``source.url``
    as a list of ``(path, doi)`` tuples, where ``path`` names the field.

    Only values that are a DOI URL as a whole count, DOIs inside free text
    are not considered.

    EXAMPLES::

        >>> metadata = {
        ...     "source": {"citationKey": "a_2020_x_1", "url": "https://doi.org/10.1000/a"},
        ...     "system": {
        ...         "electrodes": [{
        ...             "name": "WE",
        ...             "preparationProcedure": {
        ...                 "references": [
        ...                     "https://doi.org/10.1000/B",
        ...                     "https://doi.org/10.1000/f",
        ...                 ],
        ...                 "comment": "See https://doi.org/10.1000/c.",
        ...             },
        ...         }],
        ...         "electrochemicalCell": {"references": ["http://dx.doi.org/10.1000/d"]},
        ...     },
        ...     "curation": {"process": [{"orcid": "https://orcid.org/0000-0002-7451-9994"}]},
        ... }
        >>> cited_dois(metadata)  # doctest: +NORMALIZE_WHITESPACE
        [('system.electrodes[0].preparationProcedure.references[0]', '10.1000/B'),
         ('system.electrodes[0].preparationProcedure.references[1]', '10.1000/f'),
         ('system.electrochemicalCell.references[0]', '10.1000/d')]

    """
    found = []

    def walk(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")
        elif isinstance(value, str) and path != "source.url":
            doi = _doi_from_url(value.strip())
            if doi is not None:
                found.append((path, doi))

    walk(metadata or {}, "")
    return found


def dataset_keys(literature_dir="literature"):
    r"""
    Return the keys of the bibliography entries that belong to the dataset,
    i.e., the ``source.citationKey`` of all input YAML files.

    EXAMPLES::

        >>> "engstfeld_2018_polycrystalline_17743" in dataset_keys()
        True

    """
    keys = set()
    for yaml_file in _yaml_files(literature_dir):
        key = ((_read_yaml_metadata(yaml_file) or {}).get("source") or {}).get(
            "citationKey"
        )
        if key:
            keys.add(key)
    return keys


def _bare_doi(doi):
    r"""
    Return ``doi`` without a ``https://doi.org/`` prefix, in lower case
    (DOIs are case-insensitive).

    EXAMPLES::

        >>> _bare_doi("10.1021/JA309886P")
        '10.1021/ja309886p'
        >>> _bare_doi("https://doi.org/10.1021/ja309886p")
        '10.1021/ja309886p'

    """
    return (_doi_from_url(doi) or doi).strip().casefold()


def _dois_of_bib(bib_data):
    r"""
    Return a mapping from the (lower case) DOI to the list of keys that carry it.

    EXAMPLES::

        >>> bib = parse_string(
        ...     '@article{a_2020_x_1, title = {A}, doi = {10.1000/ABC}}\n'
        ...     '@article{b_2020_x_1, title = {B}}\n', "bibtex")
        >>> _dois_of_bib(bib)
        {'10.1000/abc': ['a_2020_x_1']}

    """
    dois = {}
    for key, entry in bib_data.entries.items():
        doi = entry.fields.get("doi")
        if doi:
            dois.setdefault(_bare_doi(doi), []).append(key)
    return dois


def _own_doi(bib_data, source):
    r"""
    Return the (lower case) DOI of the entry described by ``source``: the
    ``doi`` of its bibliography entry, or else the DOI of ``source.url``.
    Returns ``None`` if neither has a DOI.

    EXAMPLES::

        >>> bib = parse_string('@article{a_2020_x_1, title = {A}, doi = {10.1000/A}}', "bibtex")
        >>> _own_doi(bib, {"citationKey": "a_2020_x_1"})
        '10.1000/a'
        >>> _own_doi(bib, {"citationKey": "b", "url": "https://doi.org/10.1000/B"})
        '10.1000/b'
        >>> _own_doi(bib, {"citationKey": "b", "url": "https://example.com"}) is None
        True

    """
    entry = bib_data.entries.get(source.get("citationKey") or "")
    doi = entry.fields.get("doi") if entry is not None else None
    doi = doi or _doi_from_url(source.get("url") or "")
    return _bare_doi(doi) if doi else None


def _scan_citations(bib_data, dois, literature_dir, errors):
    r"""
    Scan the input YAML files for cited DOIs (see :func:`validate_cited_dois`).

    Appends an ``OWN DOI`` error to ``errors`` for each DOI that is the DOI of
    the citing entry itself. Returns the keys of the used entries, a mapping
    from each DOI that is not in the bibliography to the citing entries, and
    the number of scanned files.

    EXAMPLES::

        >>> import tempfile
        >>> tmp = Path(tempfile.mkdtemp())
        >>> path = tmp / "svgdigitizer" / "a" / "a.yaml"
        >>> path.parent.mkdir(parents=True)
        >>> _ = path.write_text(
        ...     "source:\n  citationKey: a_2020_x_1\n"
        ...     "system:\n  electrochemicalCell:\n    source:\n"
        ...     "      url: https://doi.org/10.1000/E\n", encoding="utf-8")
        >>> bib = parse_string('@article{a_2020_x_1, title = {A}}', "bibtex")
        >>> _scan_citations(bib, {}, tmp, [])
        ({'a_2020_x_1'}, {'10.1000/e': {'a_2020_x_1'}}, 1)

    """
    used = set()
    unknown = {}
    checked = 0
    for yaml_file in _yaml_files(literature_dir):
        metadata = _read_yaml_metadata(yaml_file) or {}
        checked += 1
        source = metadata.get("source") or {}
        citing = source.get("citationKey") or Path(yaml_file).parent.name
        used.add(citing)
        own = _own_doi(bib_data, source)

        for path, doi in cited_dois(metadata):
            bare = _bare_doi(doi)
            if bare == own:
                errors.append(
                    f"OWN DOI: {Path(yaml_file).name}: {path} cites '{doi}', "
                    "the doi of the entry itself"
                )
            elif bare in dois:
                used.update(dois[bare])
            else:
                unknown.setdefault(bare, set()).add(citing)
    return used, unknown, checked


def validate_cited_dois(bib_path=BIB_PATH, literature_dir="literature"):
    r"""
    Validate the DOIs cited in the metadata against the bibliography.

    Checks that

    - every DOI URL outside the top-level ``source.url`` (see :func:`cited_dois`)
      is the ``doi`` of an entry of the bibliography,
    - no DOI appears twice in the bibliography,
    - no cited DOI is the DOI of the entry itself (the entry of
      ``source.citationKey``, or ``source.url`` if that has no DOI),
    - every entry of the bibliography is used, as ``source.citationKey`` or
      as a cited DOI.

    Returns a list of error messages (empty if all valid).

    EXAMPLES::

        >>> import tempfile
        >>> tmp = Path(tempfile.mkdtemp())
        >>> _ = (tmp / "refs.bib").write_text(
        ...     '@article{a_2020_x_1, title = {A}, doi = {10.1000/a}}\n'
        ...     '@article{b_2020_x_1, title = {B}, doi = {10.1000/B}}\n'
        ...     '@article{c_2020_x_1, title = {C}, doi = {10.1000/b}}\n'
        ...     '@article{d_2020_x_1, title = {D}, doi = {10.1000/d}}\n',
        ...     encoding="utf-8")
        >>> path = tmp / "svgdigitizer" / "a" / "a.yaml"
        >>> path.parent.mkdir(parents=True)
        >>> _ = path.write_text(
        ...     "source:\n  citationKey: a_2020_x_1\n  url: https://doi.org/10.1000/a\n"
        ...     "system:\n  electrodes:\n"
        ...     "  - name: WE\n    preparationProcedure:\n"
        ...     "      references:\n      - https://doi.org/10.1000/b\n"
        ...     "  - name: CE\n    preparationProcedure:\n"
        ...     "      references:\n      - https://doi.org/10.1000/e\n"
        ...     "  electrochemicalCell:\n    references:\n"
        ...     "    - https://doi.org/10.1000/A\n",
        ...     encoding="utf-8")
        >>> errors = validate_cited_dois(tmp / "refs.bib", tmp)  # doctest: +NORMALIZE_WHITESPACE
        DUPLICATE DOI: doi '10.1000/b' appears in entries 'b_2020_x_1', 'c_2020_x_1'
        OWN DOI: a.yaml: system.electrochemicalCell.references[0] cites '10.1000/A',
            the doi of the entry itself
        UNKNOWN DOI: '10.1000/e' is not the doi of an entry of the bibliography
            (cited by a_2020_x_1)
        UNUSED ENTRY: entry 'd_2020_x_1' is neither a source.citationKey nor cited by a DOI URL
        Validation of cited DOIs: checked 1 files, found 4 errors.

    """
    bib_data = parse_file(str(bib_path), bib_format="bibtex")
    dois = _dois_of_bib(bib_data)

    errors = []
    for doi, keys in sorted(dois.items()):
        if len(keys) > 1:
            errors.append(
                f"DUPLICATE DOI: doi '{doi}' appears in entries "
                + ", ".join(f"'{key}'" for key in keys)
            )

    used, unknown, checked = _scan_citations(bib_data, dois, literature_dir, errors)

    for doi, citing in sorted(unknown.items()):
        errors.append(
            f"UNKNOWN DOI: '{doi}' is not the doi of an entry of the bibliography "
            "(cited by " + ", ".join(sorted(citing)) + ")"
        )

    for key in bib_data.entries:
        if key not in used:
            errors.append(
                f"UNUSED ENTRY: entry '{key}' is neither a source.citationKey "
                "nor cited by a DOI URL"
            )

    _print_validation_summary("cited DOIs", checked, errors)
    return errors


def export_bib(
    bib_path=BIB_PATH,
    target="data/generated/bibliography/bibliography.bib",
    literature_dir="literature",
):
    r"""
    Write the entries of the bibliography that belong to the dataset (see
    :func:`dataset_keys`) to ``target``. The works that are only cited in the
    metadata are left out.

    Returns the number of exported entries.

    EXAMPLES::

        >>> import tempfile
        >>> tmp = Path(tempfile.mkdtemp())
        >>> _ = (tmp / "refs.bib").write_text(
        ...     '@article{a_2020_x_1, title = {A}}\n'
        ...     '@article{b_2020_x_1, title = {B}}\n', encoding="utf-8")
        >>> path = tmp / "svgdigitizer" / "a" / "a.yaml"
        >>> path.parent.mkdir(parents=True)
        >>> _ = path.write_text("source:\n  citationKey: a_2020_x_1\n", encoding="utf-8")
        >>> export_bib(tmp / "refs.bib", tmp / "out" / "export.bib", tmp)
        Exported 1 of 2 bibliography entries to ...export.bib.
        1
        >>> print((tmp / "out" / "export.bib").read_text(encoding="utf-8"))
        @article{a_2020_x_1,
            title = "A"
        }
        <BLANKLINE>

    """
    bib_data = parse_file(str(bib_path), bib_format="bibtex")
    keys = dataset_keys(literature_dir)
    exported = BibliographyData(
        entries={key: entry for key, entry in bib_data.entries.items() if key in keys}
    )
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(exported.to_string("bibtex"))
    print(
        f"Exported {len(exported.entries)} of {len(bib_data.entries)} "
        f"bibliography entries to {target}."
    )
    return len(exported.entries)


def article_number(doi):
    r"""
    Return the article number of ``doi`` from the Crossref API, or ``None``.

    The BibTeX entry of doi.org has no pages for articles that have an
    article number instead (e.g. AIP, APS since 2010, Elsevier since about 2019).

    EXAMPLES::

        >>> article_number("10.1063/1.4922859")  # doctest: +REMOTE_DATA
        '064102'

    """
    try:
        response = requests.get(f"https://api.crossref.org/works/{doi}", timeout=10)
    except requests.RequestException:
        return None
    if not response.ok:
        return None
    return response.json().get("message", {}).get("article-number")


def download_bibtex(doi, attempts=3, delay=2):
    r"""
    Download the BibTeX entry of ``doi`` from doi.org (content negotiation,
    answered by Crossref, DataCite or another registration agency).

    EXAMPLES::

        >>> print(download_bibtex("10.1021/ja309886p"))  # doctest: +REMOTE_DATA +ELLIPSIS
        @article{Inukai_2013, title={Direct STM Elucidation ...

    """
    reason = ""
    for attempt in range(1, attempts + 1):
        try:
            response = requests.get(
                "https://doi.org/" + doi,
                headers={"Accept": "application/x-bibtex; charset=utf-8"},
                timeout=10,
            )
        except requests.RequestException as error:
            reason = str(error)
        else:
            if response.ok:
                return response.content.decode("utf-8").strip()
            reason = f"HTTP {response.status_code} {response.reason}"
            if response.status_code < 500 and response.status_code != 429:
                break
        if attempt < attempts:
            time.sleep(delay)
    raise KeyError(f"Failed to get the BibTeX entry of DOI {doi} ({reason}).")


def bib_entry_from_bibtex(bibtex, doi):
    r"""
    Return ``(key, entry)`` for a BibTeX string as returned by doi.org.

    Keeps the authors and the fields in :data:`KEPT_FIELDS`, writes page ranges
    with ``--`` and stores ``doi`` as the bare DOI. The key is built with
    ``svgdigitizer.pdf.Pdf.build_identifier``; works without pages (theses,
    books) get a key without the page.

    EXAMPLES::

        >>> key, entry = bib_entry_from_bibtex(
        ...     '@article{Inukai_2013, title={Direct STM Elucidation of the Effects}, '
        ...     'volume={135}, ISSN={1520-5126}, url={http://dx.doi.org/10.1021/ja309886p}, '
        ...     'DOI={10.1021/ja309886p}, number={4}, journal={Journal of the American '
        ...     'Chemical Society}, publisher={American Chemical Society (ACS)}, '
        ...     'author={Inukai, Junji and Tryk, Donald A.}, year={2013}, month=Sept, '
        ...     'pages={1476–1490} }', "10.1021/ja309886p")
        >>> key
        'inukai_2013_direct_1476'
        >>> print(BibliographyData(entries={key: entry}).to_string("bibtex"))
        @article{inukai_2013_direct_1476,
            author = "Inukai, Junji and Tryk, Donald A.",
            title = "Direct STM Elucidation of the Effects",
            journal = "Journal of the American Chemical Society",
            volume = "135",
            number = "4",
            pages = "1476--1490",
            year = "2013",
            publisher = "American Chemical Society (ACS)",
            doi = "10.1021/ja309886p"
        }
        <BLANKLINE>

    HTML entities and escaped ampersands are written as plain characters::

        >>> key, entry = bib_entry_from_bibtex(
        ...     '@article{OMahony_2008, title={Effect of Water}, author={O’Mahony, Aoife M.}, '
        ...     'journal={Journal of Chemical \\&amp; Engineering Data}, year={2008}, '
        ...     'pages={2884–2891}}', "10.1021/je800678e")
        >>> key, entry.fields["journal"]
        ('omahony_2008_effect_2884', 'Journal of Chemical & Engineering Data')

    Markup in the title is removed, a month at the end of the entry as well::

        >>> key, entry = bib_entry_from_bibtex(
        ...     '@article{Wang_1992, title={<i>In situ</i>x-ray-diffraction of Au(111)}, '
        ...     'author={Wang, Jia}, year={1992}, pages={10321--10338}, month=June }',
        ...     "10.1103/physrevb.46.10321")
        >>> key, entry.fields["title"]
        ('wang_1992_situ_10321', 'In situ x-ray-diffraction of Au(111)')

    The requested DOI is kept when doi.org answers with an alias::

        >>> key, entry = bib_entry_from_bibtex(
        ...     '@article{Bewick_1975, title={Optical studies}, author={Bewick, A}, '
        ...     'year={1975}, pages={911--931}, DOI={10.1016/0368-1874(75)85166-5}}',
        ...     "10.1016/s0022-0728(75)80172-0")  # doctest: +NORMALIZE_WHITESPACE
        CHECK: doi.org returned the DOI 10.1016/0368-1874(75)85166-5
            for 10.1016/s0022-0728(75)80172-0, kept 10.1016/s0022-0728(75)80172-0.
        >>> entry.fields["doi"]
        '10.1016/s0022-0728(75)80172-0'

    A DataCite entry of a thesis, whose key is a URL::

        >>> key, entry = bib_entry_from_bibtex(
        ...     '@phdthesis{https://doi.org/10.18725/oparu-1911,\n'
        ...     '  doi = {10.18725/OPARU-1911},\n'
        ...     '  url = {https://oparu.uni-ulm.de/xmlui/handle/123456789/1938},\n'
        ...     '  author = {Bergbreiter, Andreas},\n'
        ...     '  title = {Atomic structure, stability and formation of surface '
        ...     'confined alloys},\n'
        ...     '  publisher = {Universität Ulm},\n'
        ...     '  year = {2016}\n}', "10.18725/OPARU-1911")
        >>> key, entry.type, entry.fields["doi"]
        ('bergbreiter_2016_atomic', 'phdthesis', '10.18725/OPARU-1911')

    """
    # The key returned by doi.org may be a URL, which pybtex does not accept.
    bibtex = re.sub(r"^\s*@(\w+)\s*\{[^,]*,", r"@\1{doi_entry,", bibtex, count=1)
    # The month is not kept. Crossref writes it as a macro such as ``Sept``,
    # which pybtex does not know.
    bibtex = re.sub(r"(?i),\s*month\s*=\s*\w+\s*(?=[,}])", "", bibtex)
    parsed = parse_string(bibtex, bib_format="bibtex").entries["doi_entry"]

    fields = {}
    for name in KEPT_FIELDS:
        value = parsed.fields.get(name)
        if value:
            # Crossref escapes some characters twice, e.g. \\&amp; for &.
            fields[name] = html.unescape(value).replace("\\&", "&")
    if "title" in fields:
        # Crossref marks up parts of some titles, e.g. <i>In situ</i>.
        title = re.sub(r"</[^>]+>(?=\w)", " ", fields["title"])
        fields["title"] = re.sub(r"<[^>]+>", "", title).replace("\u2010", "-")
    if "pages" in fields:
        fields["pages"] = re.sub(r"\s*[–—-]+\s*", "--", fields["pages"])
    # Keep the DOI that was asked for: doi.org may answer with another DOI
    # that is registered for the same work (an alias).
    returned = _doi_from_url(fields.get("doi", "")) or fields.get("doi")
    if returned and _bare_doi(returned) != _bare_doi(doi):
        print(f"CHECK: doi.org returned the DOI {returned} for {doi}, kept {doi}.")
    fields["doi"] = _doi_from_url(doi) or doi

    persons = {role: list(people) for role, people in parsed.persons.items()}
    entry = Entry(parsed.type, fields=fields, persons=persons)
    key = Pdf.build_identifier(BibliographyData(entries={"key": entry}))
    return key, entry


#: Markup, HTML entities and LaTeX commands left in a title or an author name
_SUSPICIOUS = re.compile(r"<[^>]+>|&\w+;|\\[a-zA-Z]+|\{\\")
#: A space before a Miller index, e.g. ``Pt (111)`` instead of ``Pt(111)``
_SPACED_MILLER = re.compile(r"\b[A-Z][a-z]? \((\d{3,}|\d+ \d+ \d+)\)")


def _insert_sorted(bib_data, new_entries):
    r"""
    Return a copy of ``bib_data`` with ``new_entries`` (a dict key: entry)
    inserted before the first existing key that sorts after them, so that an
    alphabetical bibliography stays alphabetical.

    EXAMPLES::

        >>> bib = parse_string(
        ...     '@article{a_1, title = {A}}\n@article{c_1, title = {C}}\n', "bibtex")
        >>> new = {"b_1": Entry("article", fields={"title": "B"}),
        ...        "d_1": Entry("article", fields={"title": "D"})}
        >>> list(_insert_sorted(bib, new).entries)
        ['a_1', 'b_1', 'c_1', 'd_1']

    """
    pending = sorted(new_entries)
    entries = {}
    for key, entry in bib_data.entries.items():
        while pending and pending[0] < key:
            new_key = pending.pop(0)
            entries[new_key] = new_entries[new_key]
        entries[key] = entry
    for key in pending:
        entries[key] = new_entries[key]
    return BibliographyData(entries=entries)


def _report_entry(key, entry):
    r"""
    Print what a curator should check in a new entry.

    EXAMPLES::

        >>> _report_entry("x", Entry("article", fields={
        ...     "title": "CO on Ru (001) and H<sub>2</sub> onto (111) oriented Ag"}))
        ... # doctest: +NORMALIZE_WHITESPACE
        CHECK: entry 'x' contains markup or LaTeX commands:
            CO on Ru (001) and H<sub>2</sub> onto (111) oriented Ag
        CHECK: entry 'x' has a space before a Miller index, e.g. Pt(111) instead of Pt (111)

    """
    text = " ".join(
        [entry.fields.get("title", "")]
        + [str(person) for person in entry.persons.get("author", [])]
    )
    if _SUSPICIOUS.search(text):
        print(f"CHECK: entry '{key}' contains markup or LaTeX commands: {text}")
    if _SPACED_MILLER.search(entry.fields.get("title", "")):
        print(
            f"CHECK: entry '{key}' has a space before a Miller index, "
            "e.g. Pt(111) instead of Pt (111)"
        )


def add_bib_entries(dois, bib_path=BIB_PATH, dry_run=False):
    r"""
    Add the works with the given DOIs to the bibliography.

    Downloads each entry from doi.org (see :func:`download_bibtex`), skips DOIs
    that are already in the bibliography, inserts the new entries at their
    alphabetical position, then normalizes the file with
    :func:`~echemdb_ecdata.bibliography.normalize_bib` and
    :func:`~echemdb_ecdata.bibliography.fix_bib_utf8`. Titles and authors
    with markup or LaTeX commands left after the conversion (for example
    ``<sub>``, ``&amp;`` or ``{\v{c}}``) and titles with a space before a Miller
    index (``Pt (111)``) are reported and need a manual fix. Author names from
    doi.org need a look as well.

    Returns the list of added keys.

    EXAMPLES::

        >>> add_bib_entries(["10.1021/ja309886p"], dry_run=True)  # doctest: +REMOTE_DATA +SKIP

    """
    bib_data = parse_file(str(bib_path), bib_format="bibtex")
    known = _dois_of_bib(bib_data)

    added = []
    new_entries = {}
    for doi in dois:
        doi = _doi_from_url(doi) or doi
        if _bare_doi(doi) in known:
            print(
                f"SKIPPED: {doi} is already in the bibliography as "
                f"'{known[_bare_doi(doi)][0]}'."
            )
            continue
        try:
            key, entry = bib_entry_from_bibtex(download_bibtex(doi), doi)
            if "pages" not in entry.fields and article_number(doi):
                entry.fields["pages"] = article_number(doi)
                key = Pdf.build_identifier(BibliographyData(entries={key: entry}))
        except (KeyError, ValueError, PybtexError) as error:
            print(f"FAILED: {doi}: {error}")
            continue
        if key in bib_data.entries or key in new_entries:
            print(
                f"FAILED: {doi}: key '{key}' is already in the bibliography "
                "for another work. Add the entry manually."
            )
            continue
        new_entries[key] = entry
        known[_bare_doi(doi)] = [key]
        added.append(key)
        print(f"ADDED: {key} ({doi})")

    if dry_run or not added:
        return added

    content = _insert_sorted(bib_data, new_entries).to_string("bibtex")
    with open(bib_path, "w", encoding="utf-8") as f:
        f.write(content)
    normalize_bib(bib_path)
    fix_bib_utf8(bib_path)
    validate_bib_utf8(bib_path)

    bib_data = parse_file(str(bib_path), bib_format="bibtex")
    for key in added:
        _report_entry(key, bib_data.entries[key])
    return added


def add_bib_entries_cli(argv=None):
    r"""
    Command line entry point: ``python -m echemdb_ecdata.citations DOI [DOI ...]``.

    EXAMPLES::

        >>> add_bib_entries_cli([])
        Usage: pixi run -e dev add-bib-entries DOI [DOI ...]
        2

    """
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("Usage: pixi run -e dev add-bib-entries DOI [DOI ...]")
        return 2
    dry_run = "--dry-run" in argv
    add_bib_entries([doi for doi in argv if doi != "--dry-run"], dry_run=dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(add_bib_entries_cli())
