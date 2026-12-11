**Added:**

* Added `pixi run extract-pdf-text`, which writes the text of every publication PDF in `literature/` to a `.txt` file with page markers and reports PDFs without a text layer.
* Added `pixi run context-pack`, which collects the figure captions, the experimental section and images of the figure pages of a literature entry in `build/context/<entry>/`.
* Added figure crops to the context packs: every figure is located next to its caption (images, vector drawings and axis labels, or the gap next to the caption on scanned pages) and rendered at a resolution that keeps axis labels legible.
* Added the axis labels of vector figures to the context packs: axis titles, tick values, panel letters and legend text are read from the PDF text layer, with super- and subscripts marked. The position of every tick label on the page is returned as well, so that axis points can be checked against the tick scale.
* Added `pixi run check-figure-labels`, which compares the units, reference electrodes and axis values of the curated curves with the axis labels in the PDF text layer, and checks the CSV column headers and the electrode area (current divided by current density) of source data.
* Added `echemdb_ecdata.scanrate`, which finds the scan rates printed for a figure (its caption, the caption it refers to, the sentences citing it and the experimental section), including units misread in scanned PDFs. Rates that a caption ties to a panel ("(a) ... and (b) ... at 20 and 0.2 mV/s respectively", "the inset ... at 50 mV/s") are assigned to that panel.
* Added `echemdb_ecdata.tags`, which derives the tags of a curve from its electrolyte components (`BCV` without a reactant, `SHA` for halides, `UPD` for salts of metals deposited at underpotential, `COOR`, `FAOR` and `MOR` for reactants) and compares them with the curated tags.
* Added `pixi run fix-svg-tags`, which moves the `tags` label of an SVG to `experimental.tags` of its YAML and reports labels that differ from an existing YAML list, and `pixi run validate-svg-tags`, which fails on labels left in SVGs. `pixi run validate-input` runs both: it moves the labels and fails when a label differs from the YAML list, and CI fails when a pull request still contains a label.
* Added the electrolyte contact area of source data curves where the current and the current density give it.
* Added comments to SVG curves that are cut off at the axis limits or whose zero-current baseline was estimated.

**Changed:**

* Changed the automated review to use all publications of an entry (main text and supporting information) and to prefer their extracted `.txt` files.
* Changed the place of the tags of SVG curves: they live in `experimental.tags` of the YAML only, and the `tags` labels of the SVGs were moved there. The automated review reports a `tags` label left in an SVG and a YAML without tags.

**Fixed:**

* Fixed tags that broke the curation rules: `SHA` added for halide electrolytes (fluoride included), `UPD` added for salts of metals deposited at underpotential and written `UPD` instead of `Cu UPD`.
* Fixed the current density of a curve calibrated on the left axis of a figure with two current axes instead of the right axis the curve belongs to.
* Fixed figure captions found in the PDF text running on into the caption of the next figure.
* Fixed axis point values, units and scan rates of SVG curves that did not match the published figure.
* Fixed digitized curves that followed another printed curve or left out parts of it, and renamed curves whose name did not describe the printed curve (colour names that fit several curves, line styles, unprinted numbers).
* Fixed the reference electrode of quasi-reference electrodes and of reference couples calibrated against ferrocene (type, material and description as given in the publication).
* Fixed working and counter electrodes whose material, shape and area did not match the publication.
