#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu
release_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
app_launcher="$release_root/system/app/Start.sh"
if [ ! -f "$app_launcher" ]; then
    printf '%s\n' 'ScriptNeko application files are missing. Extract the entire ZIP before starting.' >&2
    exit 1
fi
exec sh "$app_launcher" "$@"
