**Added:**

* Added `pixi run extract-pdf-text`, which writes the text of every publication PDF in `literature/` to a `.txt` file with page markers and reports PDFs without a text layer.
* Added `pixi run context-pack`, which collects the figure captions, the experimental section and images of the figure pages of a literature entry in `build/context/<entry>/`.

**Changed:**

* Changed the automated review to use all publications of an entry (main text and supporting information) and to prefer their extracted `.txt` files.
