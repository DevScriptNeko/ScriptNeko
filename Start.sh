#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Same application and CLI as Start.ps1; this script never downloads dependencies.
set -eu
app_root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
app_python="$app_root/.venv/bin/python"
if [ ! -x "$app_python" ]; then
    printf '%s\n' 'ScriptNeko dependencies are not installed.' \
        'Follow the Linux installation steps in docs/en/getting-started/installation.md.' >&2
    exit 1
fi
"$app_python" -I -S "$app_root/src/scriptneko/platform_requirements.py"
for argument in "$@"; do
    case "$argument" in
        -h|--help|--print-data-dir)
            exec "$app_python" "$app_root/app.py" "$@"
            ;;
    esac
done
app_data_dir=$("$app_python" "$app_root/app.py" "$@" --print-data-dir)
exec "$app_python" "$app_root/app.py" "$@" --data-dir "$app_data_dir"
