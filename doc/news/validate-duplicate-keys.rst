**Added:**

* Added the check `validate-duplicate-keys` to `validate-input`: it fails when a mapping in an input YAML has the same key twice, since YAML parsers keep only the last value.
