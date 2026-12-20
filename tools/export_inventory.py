"""Inventory derived exports offline. No startup, migration, cleanup or provider call."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from scriptneko.adapters.export_inventory import inventory
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.paths import within


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', required=True, help='Existing data directory; stop its server first')
    args = parser.parse_args(argv)
    data = Path(args.data_dir).absolute()
    try:
        database = within(data, 'translator.db')
        if not data.is_dir() or not database.is_file():
            raise ValueError('Existing data required')
        with DataDirectoryLock(data), closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute('BEGIN')
            result = inventory(data, connection)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, sqlite3.Error, RuntimeError):
        parser.exit(1, 'Inventory unavailable. Stop the server and check the selected data directory. No exports were removed.\n')


if __name__ == '__main__':
    main()
