"""Plan/copy an installation into a new directory. Stop its server before applying."""
import argparse
import json
from scriptneko.bootstrap.migration import migration_plan, migrate_data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from', dest='source', required=True)
    parser.add_argument('--to', dest='destination', required=True)
    parser.add_argument('--apply', action='store_true', help='Copy after checking the plan; never remove the source')
    args = parser.parse_args()
    if args.apply:
        print(json.dumps(migrate_data(args.source, args.destination), ensure_ascii=False))
    else:
        _, _, files = migration_plan(args.source, args.destination)
        print(json.dumps({'files': files, 'count': len(files)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
