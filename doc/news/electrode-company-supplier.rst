**Fixed:**

* Fixed electrode companies recorded as ``source.manufacturer`` although the publication only names the company the electrode came from: they are now ``source.supplier``, which is used unless the publication states that the company grew or made the crystal. Single crystals that the curators know were made by MaTecK (used in Ulm and in one DTU study) keep ``source.manufacturer``.
