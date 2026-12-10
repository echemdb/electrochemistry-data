#!/bin/bash
set -e

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
LITERATURE="`dirname "$SCRIPT_DIR"`/literature"

# The svgdigitizer PDFs live at the root of the remote, the source data PDFs in source_data/
# and shared review pages in build/.
echo "Pulling modified and new PDF documents…"
rclone copy --progress --update --fast-list --size-only \
  --filter '- /source_data/**' --filter '- /build/**' --filter '+ *.pdf' --filter '- *' \
  echemdb-private-crypt: "$LITERATURE/svgdigitizer"
rclone copy --progress --update --fast-list --size-only --include '*.pdf' \
  echemdb-private-crypt:source_data "$LITERATURE/source_data"
echo "Ok. Documents have been downloaded."
