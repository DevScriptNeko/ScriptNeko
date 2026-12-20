"""Reset one administrator offline. Stop ScriptNeko first; passwords are never CLI arguments."""
import argparse
from contextlib import closing
from functools import partial
import getpass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
from scriptneko.platform_requirements import require_supported_runtime
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.bootstrap.settings import DataPaths


def reset(username, password, data_dir, *, reactivate=False):
    require_supported_runtime()
    if data_dir is None:
        raise ValueError('Explicit data directory required')
    paths = DataPaths.select(data_dir, environ={})
    if not paths.database.is_file():
        raise ValueError('No existing database in the selected data directory')
    from config import Config
    from scriptneko.adapters.persistence.migrations import migrate
    from scriptneko.adapters.persistence.administrator_recovery import RecoveryWork
    from scriptneko.services.administrator_recovery import AdministratorRecovery
    from werkzeug.security import generate_password_hash
    with DataDirectoryLock(paths.root):
        if paths.database.is_symlink():
            raise ValueError('Recovery requires a regular installation database')
        import sqlite3
        with closing(sqlite3.connect(paths.database.resolve().as_uri() + '?mode=ro', uri=True)) as connection:
            columns = {row[1] for row in connection.execute('PRAGMA table_info(translator_users)')}
            if not {'id', 'username', 'role', 'is_active', 'password_hash'} <= columns:
                raise ValueError('Not a ScriptNeko account database; verify --data-dir')
        Config(paths.config)
        migrate(paths.database, projects_file=paths.projects_config)
        return AdministratorRecovery(partial(RecoveryWork, paths.database), generate_password_hash).reset(
            username, password, reactivate=reactivate)


def main(argv=None):
    require_supported_runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir')
    parser.add_argument('--username', default='admin')
    parser.add_argument('--reactivate', action='store_true', help='Also reactivate this inactive administrator')
    args = parser.parse_args(argv)
    paths = DataPaths.select(args.data_dir)
    print(f'ScriptNeko data directory: {paths.root}', flush=True)
    try:
        password = getpass.getpass('New administrator password (at least 15 characters): ')
        if password != getpass.getpass('Repeat password: '):
            parser.error('Passwords differ')
        reset(args.username, password, paths.root, reactivate=args.reactivate)
    except (ValueError, RuntimeError) as error:
        parser.error(str(error))
    print('Administrator password replaced. Previous browser sessions and MCP grants were revoked.')


if __name__ == '__main__':
    main()
