"""Audit the current isolated production interpreter without importing packages.

Run with a fresh --no-dev environment, not the author's development interpreter.
SPDX-License-Identifier: GPL-3.0-only
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
import sysconfig

from license_audit import python_dependencies, normalized
from source_snapshot import ROOT

FORBIDDEN = frozenset({'xlrd', 'xlwt', 'unitypy', 'fmod-toolkit', 'pyfmodex', 'ruff', 'pyinstaller'})


def collect():
    dependencies = python_dependencies(ROOT)
    records = dependencies['installed']
    forbidden = sorted(normalized(row['name']) for row in records if normalized(row['name']) in FORBIDDEN)
    if forbidden:
        raise ValueError('Not a clean production environment; forbidden/stale tools: ' + ', '.join(forbidden))
    mismatches = [row['name'] for row in records if not row['version_matches_lock']]
    if mismatches:
        raise ValueError('Installed packages differ from the lock: ' + ', '.join(mismatches))
    missing = [row['name'] for row in records if not row['license_artifacts']
               or any(item.get('missing') for item in row['license_artifacts'] + row['native_artifacts'])]
    if missing:
        raise ValueError('Missing installed license/native artifacts: ' + ', '.join(missing))
    base = Path(sys.base_prefix)
    stdlib = Path(sysconfig.get_path('stdlib'))
    notices = []
    for path in sorted({base / 'LICENSE.txt', base / 'LICENSE', stdlib / 'LICENSE.txt', stdlib / 'LICENSE'}):
        if path.is_file():
            raw = path.read_bytes()
            notices.append({'location': 'stdlib/' + path.name if path.parent == stdlib else path.name,
                            'bytes': len(raw), 'sha256': sha256(raw).hexdigest()})
    return {'schema_version': 1, 'python': platform.python_version(), 'platform': sys.platform,
            'architecture': platform.machine(), 'lock_sha256': sha256((ROOT / 'uv.lock').read_bytes()).hexdigest(),
            'production_packages': len(records), 'native_artifacts': sum(len(row['native_artifacts']) for row in records),
            'license_artifacts': sum(len(row['license_artifacts']) for row in records),
            'interpreter_notices': notices, 'forbidden_packages': forbidden, 'packages': records,
            'scope': 'Actual clean production environment: package metadata, complete license bytes and native hashes. No package imports.',
            'limits': 'Not a final offline product bundle or blanket legal clearance; re-audit exact interpreter/native closure and notices when packaging it.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if not output.is_relative_to((ROOT / '.artifacts').resolve()):
            raise ValueError('Write private runtime evidence under .artifacts/')
        result = collect()
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(result, stream, indent=2)
            stream.write('\n')
        print(f"{result['platform']} {result['architecture']}: {result['production_packages']} production packages; "
              f"{result['native_artifacts']} native files; {result['license_artifacts']} license artifacts; no forbidden tools")
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    main()
