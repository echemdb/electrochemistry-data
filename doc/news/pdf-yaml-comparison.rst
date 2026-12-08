**Added:**

* Added `pixi run extract-pdf-text`, which writes the text of every publication PDF in `literature/` to a `.txt` file with page markers and reports PDFs without a text layer.
* Added `pixi run context-pack`, which collects the figure captions, the experimental section and images of the figure pages of a literature entry in `build/context/<entry>/`.
* Added figure crops to the context packs: every figure is located next to its caption (images, vector drawings and axis labels, or the gap next to the caption on scanned pages) and rendered at a resolution that keeps axis labels legible.
* Added the axis labels of vector figures to the context packs: axis titles, tick values, panel letters and legend text are read from the PDF text layer, with super- and subscripts marked.

**Changed:**

* Changed the automated review to use all publications of an entry (main text and supporting information) and to prefer their extracted `.txt` files.
