#!/bin/bash
set -e

SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
LITERATURE="`dirname "$SCRIPT_DIR"`/literature"

# Run this script as "util/push.sh sync" to delete all files remotely that are not present locally.
ACTION=${1:-copy}

# The svgdigitizer PDFs live at the root of the remote, the source data PDFs in source_data/
# and shared review pages in build/. The svgdigitizer call excludes
# source_data/ and build/ so that a sync never deletes them.
echo "Pushing modified and new PDF documents…"
rclone "$ACTION" --progress --update --fast-list --size-only \
  --filter '- /source_data/**' --filter '- /build/**' --filter '+ *.pdf' --filter '- *' \
  "$LITERATURE/svgdigitizer" echemdb-private-crypt:
rclone "$ACTION" --progress --update --fast-list --size-only --include '*.pdf' \
  "$LITERATURE/source_data" echemdb-private-crypt:source_data
echo "Ok. Documents have been uploaded."
