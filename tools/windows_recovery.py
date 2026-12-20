"""Local paired backups and side-by-side upgrades for the Windows package.

No code from the previous release or a supplied archive is executed.
The only candidate allowed to migrate a copy is the running package.
SPDX-License-Identifier: GPL-3.0-only
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import zipfile

APP = Path(__file__).resolve().parents[1]
PACKAGE = APP.parent.parent if APP.name == 'app' and APP.parent.name == 'system' else APP
if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(APP / 'src'), str(APP), str(APP / 'tools')]

from installation import CANDIDATE_TIMEOUT_SECONDS, validate_candidate
from offline_distribution import (APPLICATION_ROOT, WINDOWS_DISTRIBUTION, checked_files, checked_path,
                                  file_hash, manifest_paths, parse)
from scriptneko.adapters.diagnostics import report
from scriptneko.bootstrap.locking import DataDirectoryBusy
from scriptneko.bootstrap.recovery import create_backup, prepare_upgrade, restore_backup, verify_backup
from scriptneko.bootstrap.settings import DataPaths


def _inventory(package):
    """Check the application bytes recorded in both Windows release manifests."""
    app = package / APPLICATION_ROOT
    outer = parse(checked_path(package, 'RELEASE.json').read_bytes())
    if (outer.get('distribution'), outer.get('format')) not in {
            (WINDOWS_DISTRIBUTION, 4), ('scriptneko-windows-local-r19', 1)}:
        raise ValueError('Unsupported Windows package')
    checked_path(package, 'ScriptNeko.exe')
    manifest = checked_path(package, APPLICATION_ROOT + '/RELEASE.json')
    if file_hash(manifest) != outer['files'][APPLICATION_ROOT + '/RELEASE.json']:
        raise ValueError('Application receipt changed')
    inner = parse(manifest.read_bytes())
    files = checked_files(inner['files'])
    inventory = {name.removeprefix(APPLICATION_ROOT + '/'): digest for name, digest in outer['files'].items()
                 if name.startswith(APPLICATION_ROOT + '/') and name != APPLICATION_ROOT + '/RELEASE.json'}
    if (files != inventory or inner.get('format') != 2 or inner['version'] != outer['version']
            or inner['distribution'] != outer['distribution']):
        raise ValueError('Inconsistent package')
    paths = manifest_paths(app, files)
    for name, path in paths.items():
        if file_hash(path) != files[name]:
            raise ValueError('Application files differ from package')
    return paths, inner['version']


def _path(value):
    path = Path(os.path.abspath(os.path.expanduser(os.fspath(value))))
    if path.drive.startswith('\\\\') or path.resolve() != path:
        raise ValueError('Use a local path without links')
    return path


def _destination(value, *protected):
    path = _path(value)
    if os.path.lexists(path):
        raise FileExistsError('Destination is already present')
    if any(path.is_relative_to(other) or other.is_relative_to(path) for other in protected):
        raise ValueError('Destinations must be separate')
    return path


def _arguments(argv):
    parser = argparse.ArgumentParser(prog='ScriptNeko.exe --recovery', allow_abbrev=False,
        description='Kopie lokalne i aktualizacja w osobnym folderze. Zamknij aplikację w zasobniku '
                    'przed utworzeniem kopii. ZIP zawiera prywatne dane i ustawienia. Zachowaj starszą '
                    'wersję programu do przywracania. Korzystaj wyłącznie z własnych kopii.')
    commands = parser.add_subparsers(dest='command', required=True)
    backup = commands.add_parser('backup', help='Utwórz i zweryfikuj prywatną kopię ZIP.')
    update = commands.add_parser('update', help='Utwórz kopię, odtwórz ją i sprawdź migrację do tej wersji.')
    verify = commands.add_parser('verify', help='Sprawdź sumy kontrolne prywatnej kopii.')
    restore = commands.add_parser('restore', help='Odtwórz własną kopię w nowym folderze.')
    diagnose = commands.add_parser('diagnose', help='Pokaż raport JSON bez ścieżek, treści i danych kont.')
    for command in (backup, update, diagnose):
        command.add_argument('--data-dir', metavar='DIR', help='Folder danych zgodny z ustawieniami aplikacji.')
    for command in (backup, update):
        command.add_argument('--output', metavar='ZIP', help='Nowa kopia ZIP. Domyślnie obok folderu danych w recovery.')
    for command in (verify, restore):
        command.add_argument('archive', metavar='ZIP', help='Własna kopia utworzona przez ScriptNeko.')
    for command in (restore, update):
        command.add_argument('--to', required=True, metavar='DIR',
                             help='Nowy, nieistniejący katalog. Otrzymasz w nim podfoldery data i code.')
    update.add_argument('--from', dest='previous', required=True, metavar='DIR',
                        help='Folder poprzedniej wersji zawierający ScriptNeko.exe.')
    diagnose.add_argument('--output', metavar='JSON', help='Nowy plik raportu. Bez tej opcji raport trafia na ekran.')
    return parser.parse_args(argv)


def _run(args):
    # Maintenance never switches an active installation and never replaces an
    # existing output. A failed migration leaves its verified rollback ZIP.
    command = args.command
    data = DataPaths.select(getattr(args, 'data_dir', None)).root
    if command == 'diagnose':
        if (data / 'translator.db').is_symlink() or (data / 'translator.db').is_junction():
            raise ValueError('Linked database')
        result = report(data)
        # A portable distribution has no installed ScriptNeko wheel metadata.
        # Never copy an arbitrary manifest field into a shareable diagnostic.
        try:
            version = parse(checked_path(PACKAGE, 'RELEASE.json').read_bytes()).get('version')
        except (OSError, ValueError):
            version = None
        if isinstance(version, str) and re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){2}(?:(?:a|b|rc|\.dev)[0-9]{1,6})?', version):
            result['packages']['scriptneko'] = version
        raw = json.dumps(result, indent=2, allow_nan=False)
        if args.output:
            output = _destination(args.output, data, PACKAGE)
            with output.open('x', encoding='utf-8') as stream:
                stream.write(raw + '\n')
            print('Zapisano lokalny raport diagnostyczny JSON.')
        else:
            print(raw)
        return
    if command in ('verify', 'restore'):
        archive = _path(args.archive)
        if command == 'verify':
            verify_backup(archive)
            print('Zweryfikowano sumy kontrolne kopii.')
        else:
            target = _destination(args.to, PACKAGE, data, archive)
            restore_backup(archive, target)
            print('Odtworzono kopię. Uruchom pasującą starszą wersję z opcją --data-dir wskazującą '
                  'podfolder data w nowym katalogu.')
        return

    previous = _path(args.previous) if command == 'update' else PACKAGE
    if (not data.is_dir() or not (data / 'config.json').is_file() or not (data / 'translator.db').is_file()
            or any(data.is_relative_to(app) or app.is_relative_to(data) for app in (PACKAGE, previous))):
        raise ValueError('Missing or overlapping data directory')
    name = datetime.now().strftime('ScriptNeko-%Y%m%d-%H%M%S-') + secrets.token_hex(4) + '.zip'
    archive = _destination(args.output or data.parent / 'recovery' / name, data, previous, PACKAGE)
    if command == 'update':
        target = _destination(args.to, data, previous, PACKAGE, archive)
    print('Sprawdzam pliki programu i przygotowuję prywatną kopię...', flush=True)
    files, version = _inventory(previous)
    create_backup(data, archive, code_files=files, version=version)
    print(f'Zweryfikowana prywatna kopia ZIP znajduje się w {archive}', flush=True)
    if command == 'update':
        print('Odtwarzam i sprawdzam nową wersję w osobnym katalogu...', flush=True)
        candidate, _ = _inventory(PACKAGE)
        prepare_upgrade(archive, target, code_files=candidate, validate=validate_candidate)
        print('Gotowe. Uruchom tę wersję z opcją --data-dir wskazującą podfolder data w nowym katalogu. '
              'Poprzednie dane i kopia pozostają na dysku.')


def main(argv=None):
    args = _arguments(argv)
    try:
        _run(args)
    except DataDirectoryBusy:
        print('Zamknij ScriptNeko w zasobniku systemowym i zakończ pozostałe operacje na danych.', file=sys.stderr)
        return 2
    except FileExistsError:
        print('Miejsce docelowe już istnieje. Wybierz nowe. Nie nadpisano plików.', file=sys.stderr)
        return 2
    except subprocess.TimeoutExpired:
        print(f'Sprawdzanie aktualizacji przekroczyło {CANDIDATE_TIMEOUT_SECONDS} s. '
              'Zachowano dane źródłowe i kopię ZIP. Spróbuj ponownie przy mniejszym obciążeniu.',
              file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, sqlite3.Error,
            zipfile.BadZipFile, zipfile.LargeZipFile):
        # Never pass plugin diagnostics, paths, exception text or raw log entries to a report.
        print('Operacja nie powiodła się. Sprawdź foldery, integralność paczki i wolne miejsce. '
              'Nie zastąpiono danych źródłowych.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
