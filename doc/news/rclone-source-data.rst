**Fixed:**

* Fixed `util/push.sh` and `util/pull.sh` skipping the publications of `literature/source_data/`. They are kept in `source_data/` on the remote, which a `push.sh sync` of the svgdigitizer publications leaves untouched.
