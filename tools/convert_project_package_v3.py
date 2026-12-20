"""Convert one non-native format-3 project ZIP to format 4, preserving its source."""
import argparse
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]

from scriptneko.bootstrap.project_package_v3_migration import convert
from scriptneko.project_packages import PackageError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = convert(args.source, args.output)
    except PackageError as error:
        parser.exit(1, error.code + ': ' + str(error) + '\n')
    except (OSError, ValueError, zipfile.BadZipFile):
        parser.exit(1, 'Conversion failed; check paths, ZIP integrity and free disk space.\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
