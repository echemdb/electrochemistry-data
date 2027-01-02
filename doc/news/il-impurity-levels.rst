**Added:**

* Added the impurity limits of ionic liquids that the papers state (water, halides, chloride, HF and oxides) to `source.purity.comment`.
* Added the gas that the papers state over the electrolyte as `system.atmosphere`, and the handling of electrolytes and chemicals under inert gas as preparation steps or comments.
* Added preparation details that the papers state and the YAMLs lacked: steps of growing and embedding single-crystal beads, the complete alternative UHV procedure and the humidification of ionic liquids.
* Added the suppliers and purities of gases and chemicals used for the electrode preparation and the reference electrode, where the papers state them.
* Added the instrument that measured the pH of the electrolyte to `ph.comment`, where the paper names it.
* Added values that other curves of the same entry already had for the same electrode or chemical (bead description, supplier and grade, chemical identifiers).
* Added single-crystal preparation according to Clavilier's method with its reference, the connection of auxiliary electrodes through capacitors, a probable capacitance misprint, an immersion under potential control, the purge gas and the stated temperature, where the papers state them.

**Changed:**

* Changed general preparation recommendations of a guide from preparation steps into a comment, when the guide does not say how the measured crystals were prepared.
* Changed concentrations written in two different units within one entry to the same unit.
* Changed purity ranges and upper limits from a grade or value string into a comment or value with comment.
* Changed the contact of the working electrode with the electrolyte under potential control from a preparation step to the cell description.

**Removed:**

* Removed values that the papers do not state for the measured curves: room temperature, a pH, a purge gas component, an atmosphere sentence, and electrodes, steps and cell types of other setups of the paper.
* Removed `source.figure` and `source.curve` from a YAML, since the SVG holds them.
