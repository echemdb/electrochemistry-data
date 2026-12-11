**Added:**

* Added `validate-label-placement` (part of `validate-input`) and `fix-label-placement`, which report and move labels of axis points and scale bars when svgdigitizer reads the end of the marker line next to the label as the point on the axis.

**Fixed:**

* Fixed the position of axis point and scale bar labels whose marker line svgdigitizer read from the end next to the label, which distorted the current or current density of the curve by 1 to 30 percent.
