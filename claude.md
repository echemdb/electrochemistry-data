# Electrochemistry Data - Context Guide for Claude

## Project Overview

This repository builds a database for published electrochemical data (echemdb.org). It converts data from scientific publications into standardized, machine-readable formats using the [frictionless data package](https://frictionless.io/) specification.

**Current Branch**: `conversion-performance` (batch conversion for SVG and source data)
**Main Dependencies**: svgdigitizer, unitpackage, pydantic, pybtex

## Repository Structure

### Source Data (`literature/`)

The source material is organized by publication:

- **`bibliography/bibliography.bib`** - BibTeX references for all publications
- **`svgdigitizer/[paper_key]/`** - Data extracted from figures in publications
  - `*.svg` - Digitized plot traces from figures
  - `*.yaml` - Metadata describing experimental conditions
  - `*.pdf` - Source publication PDFs
  - Example: `atkin_2009_afm_13266_f4a_solid.svg` (figure 4a, solid line)
- **`source_data/[paper_key]/`** - Raw experimental data files (CSV) with metadata
  - `*.csv` - Original raw data files
  - `*.yaml` - Metadata describing experimental setup and data structure
  - Example: `engstfeld_2018_polycrystalline_17743_f4b_1.yaml`

### Generated Data (`data/generated/`)

Processed data packages validated against the [echemdb-metadata schema](https://github.com/echemdb/metadata-schema):

- **`svgdigitizer/[paper_key]/`** - Converted data from SVG sources
  - `*.json` - Frictionless datapackage metadata
  - `*.csv` - Extracted tabular data
- **`source_data/[paper_key]/`** - Converted raw data submissions
  - `*.json` - Frictionless datapackage metadata
  - `*.csv` - Processed raw data

## YAML Metadata Structure

Both `svgdigitizer/` and `source_data/` YAML files follow similar structures but serve different purposes:

### Common Sections

```yaml
experimental:
  tags: [BCV, LSV, etc.]  # Experiment type tags
  instrumentation:
    - name: Biologic
      type: potentiostat

system:
  type: electrochemical
  electrodes:
    - name: WE  # Working electrode
      function: working electrode
      material: Au
      crystallographicOrientation: '111'
      geometricElectrolyteContactArea:
        value: 0.3
        unit: cm2
    - name: CE  # Counter electrode
    - name: RE  # Reference electrode
  electrolyte:
    components:
      - name: KOH
        concentration:
          unit: mol / l
          value: 0.1
    temperature:
      unit: K
      value: 298.15

source:
  citationKey: atkin_2009_afm_13266  # Must match bibliography.bib
  url: https://doi.org/10.1021/jp9026755
  figure: 4a  # Figure reference
  curve: '1'  # Curve identifier

curation:
  process:
    - role: curator
      name: Jerome Mayer
      orcid: https://orcid.org/0000-0002-7451-9994
      date: 2022-01-10
```

### Additional for Raw Data (`source_data/`)

```yaml
dataDescription:
  type: raw  # Indicates raw experimental data
  measurementType: CV  # Cyclic Voltammetry
  scanRate:
    value: 50
    unit: mV / s
  dialect:  # CSV parsing information
    delimiter: ','
    decimal: '.'
    encoding: utf-8
    headerLines: 0
    columnHeaderLines: 2
  fieldMapping:  # Map original column names to standardized names
    'E / V vs. RHE': E
    'j / mA cm\+(-2)': j
  fieldUnits:
    - name: E
      unit: V
      reference: RHE
```

## Key Workflows

### Build Database from Source

```bash
# Clean previous builds
pixi run -e dev clean-data

# Convert SVG data (batch, single process)
pixi run -e dev convert-svg

# Convert raw data (batch, single process)
pixi run -e dev convert-raw

# Full conversion
pixi run -e dev convert

# Force full rebuild (ignore timestamps)
pixi run -e dev convert-force

# Verify batch output matches existing generated data
pixi run -e dev verify-svg
pixi run -e dev verify-raw
pixi run -e dev verify-all
```

### Validation

Two umbrella tasks cover all checks and are used in CI:

```bash
# Validate all input files (YAML schema + filenames/identifiers + bib keys)
pixi run -e dev validate-input

# Validate all generated files (JSON schema + identifiers)
pixi run -e dev validate-generated
```

Individual sub-tasks:

```bash
# Schema validation
pixi run -e dev validate-svgdigitizer-yaml  # Input YAML (svgdigitizer)
pixi run -e dev validate-source-yaml        # Input YAML (source data)
pixi run -e dev validate-svgdigitizer       # Generated JSON (svgdigitizer)
pixi run -e dev validate-raw                # Generated JSON (source data)

# Filename and identifier validation
pixi run -e dev validate-identifiers              # All input filenames
pixi run -e dev validate-svgdigitizer-filenames   # SVG digitizer filenames only
pixi run -e dev validate-source-filenames         # Source data filenames only
pixi run -e dev validate-generated-identifiers    # Generated data identifiers

# Bibliography key and encoding validation
pixi run -e dev validate-bib-keys  # Check bib keys match expected identifiers
pixi run -e dev validate-bib-utf8  # Check for LaTeX accent encodings
pixi run -e dev validate-bib-dois  # Check bib DOIs match source.url of the YAMLs
pixi run -e dev validate-citation-keys  # Check every YAML citationKey exists in the bib
# Check DOI URLs cited outside source.url (e.g. preparationProcedure.references) against the bib:
# known, no duplicate DOIs, no entry citing itself, every bib entry used
pixi run -e dev validate-cited-dois

# No mapping in an input YAML may have the same key twice (parsers keep the last value
# and drop the first without a warning, e.g. after a merge conflict kept both sides)
pixi run -e dev validate-duplicate-keys

# Water purification systems are spelled Milli-Q (the product) and Millipore (the company) only;
# the printed spelling may go into a comment sentence "Written MilliQ in the paper."
pixi run -e dev validate-water-systems

# Every input YAML must end with echemdbSchemaVersion == SCHEMA_VERSION
pixi run -e dev validate-schema-version-stamps

# svgdigitizer must take the end of each axis/scale bar marker line away from its
# label (it measures the distance to the baseline of the label, svgdigitizer#287)
pixi run -e dev validate-label-placement

# experimental.tags of every input YAML must match the tags derived from its
# electrolyte components (echemdb_ecdata.tags.compare_tags); prints the proposal
# and the evidence for each curve that differs
pixi run -e dev validate-tags

# Use specific schema version (default: echemdb_ecdata.validate.SCHEMA_VERSION)
# The version is a metadata-schema release tag (e.g. 0.8.0) or branch name (e.g. main)
pixi run -e dev validate-input --version 0.8.0
pixi run -e dev validate-generated --version main
```

Validation commands:
- Use the validation tools of the metadata-schema repository (`mdstools`): the
  JSON Schema is fetched once per run and all files are validated in-process,
  including the instrument-reference check for `operationParameters`
- Return non-zero exit code when validation fails or files are missing
- Schema validation requires the dev environment (`mdstools` needs Python >= 3.11);
  keep the `mdstools` git tag in `pyproject.toml` in sync with `SCHEMA_VERSION`

### Publication Text and Context Packs

PDFs are not in the repository (`util/pull.sh`). Search the extracted text instead of reading whole PDFs.

```bash
# Write <pdf>.txt with "=== page N ===" markers next to every PDF (skips up-to-date files)
pixi run -e dev extract-pdf-text
# Figure captions, experimental section, figure crops (figures/), axis labels of vector
# figures (text layer) and figure page PNGs (pages/)
# of one entry -> build/context/<entry>/
# (contains no metadata from the entry's YAML/SVG, so it can be used for blind extraction)
pixi run -e dev context-pack <paper>
pixi run -e dev context-pack-all
# Compare units, references and values of the curves with the axis labels in the PDF text
# layer (vector figures), and CSV headers / I/j area of source data -> build/figure-check/report.md
pixi run -e dev check-figure-labels
```

### Fix Utilities

```bash
# Lowercase SVG labels and filenames (enforced for Windows compatibility)
pixi run -e dev fix-lowercase          # Apply changes
pixi run -e dev fix-lowercase-dry-run  # Preview only

# Convert LaTeX accent encodings to UTF-8 in bibliography.bib
pixi run -e dev fix-bib-utf8           # Apply changes
pixi run -e dev fix-bib-utf8-dry-run   # Preview only

# Auto-fix identifier mismatches (detects dir name != YAML citationKey)
# Renames directories and files in both literature/svgdigitizer/ and data/generated/svgdigitizer/
pixi run -e dev fix-identifiers          # Apply changes
pixi run -e dev fix-identifiers-dry-run  # Preview only

# Move labels that validate-label-placement reports (baseline to the height of the
# line end next to the text, text box clear of that end)
pixi run -e dev fix-label-placement          # Apply changes
pixi run -e dev fix-label-placement-dry-run  # Preview only

# Rename directories and files after a bib key change (manual)
# Renames in both literature/svgdigitizer/ and data/generated/svgdigitizer/
pixi run -e dev rename-identifiers OLD_NAME NEW_NAME
# Or directly: bash util/rename_identifiers.sh OLD_NAME NEW_NAME

# Migrate input YAML metadata across breaking metadata-schema releases.
# Applies the migration steps from mdstools.schema.migrations (e.g. the 0.8.0
# move of system.electrolyte.temperature to experimental.operationParameters)
# and sets echemdbSchemaVersion in ALL input YAML (text-level edit for files
# without structural changes). Run it on every schema version update.
pixi run -e dev migrate-metadata          # Apply changes
pixi run -e dev migrate-metadata-dry-run  # Preview only
```

### Development Tasks

```bash
# Show all available commands
pixi run

# Run all tests (doctest + pytest)
pixi run -e dev test

# Use specific Python version
pixi run -e python-312 test
```

## Python API

### Access Published Database

```python
from unitpackage.database.echemdb import Echemdb
db = Echemdb.from_remote()
```

### Get Database URL

```python
from echemdb_ecdata.url import ECHEMDB_DATABASE_URL
print(ECHEMDB_DATABASE_URL)
```

## Naming Conventions

Files follow the pattern: `{citationKey}_f{figure}_{curve}.{ext}`

The `citationKey` is derived from the BibTeX entry using `svgdigitizer.pdf.Pdf.build_identifier` (author, year, slugified title keyword, starting page). All identifiers are enforced to be lowercase.

Examples:
- `engstfeld_2018_polycrystalline_17743_f4b_1.yaml` - Figure 4b, curve 1
- `atkin_2009_afm_13266_f4a_solid.svg` - Figure 4a, solid line

## Important Notes

- **Don't read all files in `literature/svgdigitizer/`** - There are 273+ entries. Sample a few to understand structure.
- **Schema validation** is critical - all generated JSON must validate against echemdb-metadata schema
- **Naming must match** - `citationKey` in YAML must match key in `bibliography.bib`, directory name, and filename prefix
- **Cited works are in the bib too** - a DOI URL outside the top-level `source.url` (e.g. in `preparationProcedure.references`) must be the `doi` of a bib entry. Add new ones with `pixi run -e dev add-bib-entries DOI ...` (doi.org, never during validation). An entry belongs to the dataset when a YAML uses its key as `source.citationKey`; `copy-bib` exports only those
- **DOIs live in both places** - each bib entry holds the bare `doi` (no `https://doi.org/` prefix) and each YAML holds `source.url: https://doi.org/<doi>`; `validate-bib-dois` keeps them in sync. Sources without a DOI keep their URL in the YAML only (pybtex escapes `_` in bib `url` fields when writing)
- **Bib keys are computed** - Use `svgdigitizer.pdf.Pdf.build_identifier` + `pybtex` to derive expected keys from BibTeX entries
- **Potential scale** - the SVG axis labels keep the reference as printed in the figure. When the text names it more specifically (figure `Ag/AgCl`, text "Ag/AgCl (3 M KCl)"), give the specific one in the YAML under `figureDescription.fields` (`name`, `reference`, `comment` with both sources); the conversion applies it (`echemdb_ecdata.digitize._apply_field_overrides`). If figure and text contradict each other, or the text says nothing, the figure's reference stays, unless at least two independent sources of the publication show it to be a misprint (caption, reference electrode, peak positions): then the YAML gives the intended reference with a comment that says what is printed (feng_2017_new_1003 f9)
- **Electrode names** - `system.electrodes[].name` is `WE`, `CE` or `RE`. Number them (`WE1`, `WE2`, `RE1`, ...) only when a curve has several electrodes with the same function
- **Lowercase enforced** - All identifiers, filenames, and SVG labels must be lowercase (Windows compatibility)
- **Raw data support** - `literature/source_data/` holds raw experimental data with CSV files and YAML metadata
- **Batch conversion** - Both SVG and source data conversion run in a single Python process via `echemdb_ecdata.digitize`, avoiding per-file import overhead (~3 s/file). Full rebuild: ~30-50 s instead of ~15 min

## Agent Workflow Notes (Tagging)

- **Tags live in the YAML only**: `experimental.tags` of each curve's YAML, for svgdigitizer and source data alike. SVGs carry no `tags:` label.
- **New SVGs with a `tags:` label**: `pixi run -e dev validate-input` runs `fix-svg-tags` and `validate-svg-tags`, so it moves the label automatically and fails on a conflict. CI fails when a PR still contains a label (commit the moved tags). `fix-svg-tags` alone moves the label to the YAML, removes a label that repeats the YAML list, and reports labels that differ from the YAML list (the curator chooses). `pixi run -e dev validate-svg-tags` fails on labels left in SVGs and on curves without `experimental.tags`.
- **Why digest files are generated during curation**: to review proposed tag updates before bulk edits and to document the inference rationale in a reproducible way.
- **Do not commit internal digest artifacts** unless explicitly requested.

Tag inference rules used for SVG curation:
- Start from baseline `BCV` when no explicit reactant oxidation tag applies.
- Add `SHA` when electrolyte components include halide salts or acids, fluoride included (e.g., `KCl`, `NaBr`, `KI`, `CsI`, `NaF`; but not oxyanions like `HClO4`/`KClO4`).
- Add `UPD` (not `Cu UPD`) when the electrolyte contains a salt of a metal deposited at underpotential (e.g., `CuSO4*5H2O`).
- Add reactant tags based on component names: `FAOR` (formic acid/formate), `COOR` (CO), `MOR` (methanol).
- `echemdb_ecdata.tags` implements these rules (`expected_tags`, `compare_tags`).
- `pixi run -e dev validate-tags` (part of `validate-input`, so CI) fails when `experimental.tags` of a YAML (svgdigitizer or source data) misses a rule tag or has one the electrolyte does not justify. It prints the proposed tags and the evidence. Context tags (`HER`, `OER`, `ORR`, ...) are never reported.
- Keep reaction-focused tags (e.g., `HER`, `OER`, `ORR`) only when explicitly justified by the entry context.

Practical reproducible workflow (no tables in repo docs):
- Read the electrolyte component names of each YAML and compare `experimental.tags` with `echemdb_ecdata.tags.compare_tags`.
- Edit `experimental.tags` in the YAML (list, one tag per item), never an SVG label.
- Run `pixi run -e dev validate-input` after bulk edits (it includes the tag checks, `validate-tags` among them).

## News Files (Changelog Fragments)

Each PR **must** add a separate news file under `doc/news/`. These fragments are
handled automatically at release time.

Rules:

- **Always required** - never finish a change without adding/updating its news file.
- **Name it after the current PR** - use the PR branch name, e.g. a branch
  `markovic_1996_oxygen_6715` gets `doc/news/markovic_1996_oxygen_6715.rst`.
  One news file per PR; keep appending to it as the PR grows.
- **Follow `doc/news/TEMPLATE.rst`** - the sections are `**Added:**`,
  `**Changed:**`, `**Deprecated:**`, `**Removed:**`, `**Fixed:**`,
  `**Performance:**`. Drop sections that do not apply.
- **Start each bullet with its section's verb** - `Added ...`, `Changed ...`,
  `Fixed ...`, `Removed ...`, `Deprecated ...`, `Improved ...` (Performance).
- **Bulk changes: say what, not where** - for schema migrations, bulk fixes or
  reformatting, name the rule or the changed field; never list the affected entries.
- **Schema version updates** - follow "Updating the metadata-schema version" in
  `CONTRIBUTING.md` (bump, migrate, fixtures, rebuild, validate). The news entry is
  one line: `Changed metadata-schema version from X to Y.`
- **Run `pixi run check-news`** - enforces these rules (also in CI, which additionally
  requires every PR to add or change a news file). Full rules: "News entry" in
  `CONTRIBUTING.md`.
- **Exception** - changes that do not belong in the ChangeLog (CI, doc typos) use a
  branch named `silent-fix-<topic>`; CI then skips the "news file added" check.

## Skills / Copilot Prompts

- **Single source of truth**: review skills are defined once in `.github/prompts/*.prompt.md` (shared with GitHub Copilot).
- **`.claude/skills/*/SKILL.md` are thin stubs** that point to those prompt files — edit the prompt file, never the stub. Editing a stub silently forks the two copies.
- **Settings split**: `.claude/settings.json` is shared (commit it); per-user permissions go in `.claude/settings.local.json` (gitignored). Claude Code auto-adds new approvals to `settings.json`, so review `git diff .claude/settings.json` before committing.

## Related Documentation

- [svgdigitizer workflow](https://echemdb.github.io/svgdigitizer/workflow.html) - Data extraction process
- [unitpackage docs](https://echemdb.github.io/unitpackage/) - Data API
- [metadata schema](https://github.com/echemdb/metadata-schema) - Validation schema
- [echemdb.org](https://www.echemdb.org/cv) - Public database frontend

## Testing

Run all tests (includes doctest and pytest):
```bash
pixi run -e dev test
```

Tests validate:
- JSON schema compliance
- Data integrity
- Conversion processes
- YAML metadata correctness
- CLI functionality and output format
