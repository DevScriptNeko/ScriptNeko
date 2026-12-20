"""Create the first administrator explicitly. Password is read without echo."""
import argparse
from contextlib import contextmanager
from functools import partial
import getpass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
from scriptneko.platform_requirements import require_supported_runtime

require_supported_runtime()
from config import Config
from scriptneko.bootstrap.locking import DataDirectoryLock
from scriptneko.bootstrap.settings import DataPaths
from scriptneko.adapters.persistence.accounts import AccountsUnitOfWork
from scriptneko.adapters.persistence.migrations import migrate
from scriptneko.services.first_administrator import FirstAdministrator
from werkzeug.security import generate_password_hash


@contextmanager
def installation(data_dir):
    """Own explicit offline storage for the entire check/prompt/create sequence."""
    require_supported_runtime()
    if data_dir is None:
        raise ValueError('Explicit data directory required')
    paths = DataPaths.select(data_dir, environ={})
    with DataDirectoryLock(paths.root):
        Config(paths.config)  # Atomic configuration upgrade precedes account creation.
        migrate(paths.database, projects_file=paths.projects_config)
        yield FirstAdministrator(partial(AccountsUnitOfWork, paths.database), generate_password_hash)


def bootstrap(username, password, data_dir):
    with installation(data_dir) as accounts:
        return accounts.create(username, password)


def main():
    require_supported_runtime()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--username', default='admin')
    parser.add_argument('--data-dir')
    parser.add_argument('--if-needed', action='store_true', help='Prompt only if the installation has no administrator')
    args = parser.parse_args()
    try:
        directory = DataPaths.select(args.data_dir).root
        print(f'ScriptNeko data directory: {directory}', flush=True)
        with installation(directory) as accounts:
            if args.if_needed and accounts.exists():
                return
            password = getpass.getpass('New administrator password: ')
            if password != getpass.getpass('Repeat password: '):
                parser.error('Passwords differ')
            accounts.create(args.username, password)
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print('Administrator created. Start the application normally.')


if __name__ == '__main__':
    main()
