**Fixed:**

* Fixed electrolyte components whose ``source.supplier`` also held the grade of the chemical (such as Suprapur, Puratronic, TraceSelect): the grade is now ``source.purity.grade`` and the supplier holds the company only.
