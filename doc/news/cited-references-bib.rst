**Added:**

* Added the works cited by DOI in the metadata, such as the preparation of an electrode or the electrochemical cell, to `bibliography.bib`.
* Added the task `validate-cited-dois` to `validate-input`. It checks that every DOI URL outside the top-level `source.url` is the doi of an entry of `bibliography.bib`, that no DOI appears twice, that no entry cites its own DOI and that every entry of the bibliography is used.
* Added the task `add-bib-entries`, which adds works cited in the metadata to `bibliography.bib` from their DOIs.

**Changed:**

* Changed `copy-bib` to export only the entries used as `source.citationKey`, not the works cited in the metadata.

**Fixed:**

* Fixed `fix-bib-format` adding another backslash before `&` on every run.
