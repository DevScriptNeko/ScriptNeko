"""Validate native CSS packages without opening windows or using project data."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from native_overlay_theme import NativeThemeRegistry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, help='Directory containing native theme packages')
    args = parser.parse_args()
    try:
        registry = NativeThemeRegistry(args.root)
    except (OSError, ValueError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    for theme in registry.themes.values():
        print(f'OK: {theme.id} ({theme.name}) — {len(theme.values)} tokens')
    for name, error in registry.errors.items():
        print(f'ERROR: {name}: {error}', file=sys.stderr)
    return int(bool(registry.errors))


if __name__ == '__main__':
    raise SystemExit(main())
