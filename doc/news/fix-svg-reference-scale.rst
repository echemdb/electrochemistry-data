**Added:**

* Added `figureDescription.fields` to the YAML of SVG entries. The conversion applies their `reference`, `comment` and `title` to the field of the same name, so the SVG keeps the reference printed in the figure while the YAML gives the reference electrode named more specifically in the publication.
* Added SVG comments on inconsistencies in the publications about the potential scale and the electrode of a figure.

**Fixed:**

* Fixed the reference of the potential axis in SVGs that did not match the reference printed in the figure.
* Fixed the reference of curves whose publication names the reference electrode more specifically than the figure.
