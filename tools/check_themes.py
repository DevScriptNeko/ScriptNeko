"""Validate theme manifests and opt-in DOM compatibility without starting Flask."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from appearance import AppearanceRegistry
from scriptneko.themes.dom import validate_package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT / 'appearance')
    parser.add_argument('--require-contract', action='store_true', help='Require DOM contract for API 4 themes')
    args = parser.parse_args()
    registry = AppearanceRegistry(args.root)
    errors = list(registry.errors)
    for identity, manifest in registry.templates.items():
        if args.require_contract and not manifest.get('dom_contract'):
            errors.append({'directory': identity, 'error': 'Declare dom_contract: 2'})
        elif manifest.get('dom_contract'):
            try:
                validate_package(registry.paths[identity], manifest)
            except ValueError as error:
                errors.append({'directory': identity, 'error': str(error)})
    for error in errors:
        print(error['directory'] + ': ' + error['error'])
    print(f'{len(registry.templates)} web themes; {len(errors)} errors')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
