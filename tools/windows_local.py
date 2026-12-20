"""Build the Windows x64 release candidate, validate a clean extraction and retain the ZIP locally.

Use a new test directory with --check-dir to inspect the extracted
files. The command never starts the application or modifies a user's data.
SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import tomllib
import zipfile

from distribution_layout import validate_names
from offline_dependency_review import WINDOWS_REVIEW_PATH
from offline_distribution import (WINDOWS_DISTRIBUTION, WINDOWS_TARGET, ROOT_FILES,
                                  file_hash, parse, verify)
from source_snapshot import ROOT, OPTIONAL_PATCHERS


def package_text(version):
    readme = rf"""ScriptNeko {version} dla Windows x64

Pierwsze uruchomienie
1. Rozpakuj cały ZIP do nowego, krótkiego katalogu, np. C:\ScriptNeko-{version}.
2. Uruchom ScriptNeko.exe. Pozostaw folder system obok programu.
3. Przy pierwszym starcie utwórz konto administratora w przeglądarce.
   W istniejącej instalacji zaloguj się na dotychczasowe konto.

Przed aktualizacją zamknij poprzednią wersję w zasobniku systemowym, wykonaj
kopię całego folderu danych i sprawdź jej odtworzenie w osobnym katalogu.
Zamknięcie samej karty przeglądarki pozostawia aplikację uruchomioną.
Domyślny katalog danych to %LOCALAPPDATA%\ScriptNekoV3\data.
Możesz go zmienić przez --data-dir lub SCRIPTNEKO_DATA_DIR.

Program działa lokalnie i zawiera środowisko Python 3.14.8 oraz biblioteki.
Domyślny adres to http://127.0.0.1:20134. Funkcje korzystające z usług
zewnętrznych wymagają konfiguracji i połączenia z internetem.
Podręcznik znajdziesz w system\app\docs\site\index.html.

Import z folderu gry
Wybierz Nowy projekt, podaj nazwę oraz języki i kliknij Dalej.
W kroku Pliki gry wybierz Folder gry lub pliki, a następnie Folder gry.
Wskaż główny katalog gry. Po jednoznacznym rozpoznaniu plików ScriptNeko
włączy potrzebne wtyczki z paczki i dobierze formaty. Sprawdź zaznaczenia
w zakresie importu i kliknij Dalej. Wtyczkę wyłączoną wcześniej ręcznie
możesz ponownie włączyć w Ustawieniach. Zachowaj oryginalne pliki gry.

STEINS;GATE w wersji Steam (App ID 412830) wymaga dodatkowego lokalnego profilu.
Aby go przygotować, potrzebujesz zgodnej tabeli znaków dla tego wydania gry.
Narzędzie system\app\tools\materialize_steins_gate_steam_profile.py przyjmuje
ścieżkę do tabeli w opcji --charset i folder wtyczek w opcji --plugins.
Wybór samego folderu gry nie zastępuje tego kroku.

Kontrola z terminala w folderze programu
.\ScriptNeko.exe --runtime-info
.\ScriptNeko.exe --verify-package
.\ScriptNeko.exe --print-data-dir

Kopie i aktualizacja
Przed wykonaniem kopii lub aktualizacją zamknij aplikację w zasobniku.
Przechowuj kopie prywatnie. Mogą zawierać dane logowania i zawartość projektów.
Do pomocy technicznej przeznaczony jest tylko raport JSON z polecenia diagnose.
W terminalu nowej wersji sprawdź opcje przez .\ScriptNeko.exe --recovery --help
Przykłady z własnymi ścieżkami w miejsce podanych poniżej
.\ScriptNeko.exe --recovery backup --output C:\Kopie\projekt.zip
.\ScriptNeko.exe --recovery verify C:\Kopie\projekt.zip
.\ScriptNeko.exe --recovery restore C:\Kopie\projekt.zip --to C:\Przywrocony
.\ScriptNeko.exe --recovery update --from C:\PoprzedniScriptNeko --to C:\NoweDane
.\ScriptNeko.exe --recovery diagnose --output C:\Kopie\diagnostyka.json
Jeśli poprzednia wersja używała innego katalogu danych, dodaj --data-dir
ze ścieżką do tego katalogu przy wykonywaniu kopii i aktualizacji.
Aktualizacja tworzy kopię i przygotowuje nowy katalog. Pozostawia poprzedni
katalog bez zmian. Po aktualizacji uruchamiaj aplikację z nowym katalogiem
.\ScriptNeko.exe --data-dir C:\NoweDane\data

To lokalny kandydat do wydania. Plik EXE jest niepodpisany.
Kontrola integralności porównuje pliki z dołączonym manifestem.
Źródła i informacje o licencjach opisano w SOURCE.txt.
"""
    source = f"""ScriptNeko {version} for Windows x64. Original application code is GPL-3.0-only.
See LICENSE, THIRD_PARTY_NOTICES.txt and each component's original license.
Exact editable sources, tests, documentation and build tools are included in
system/app/ScriptNeko-source.zip. Extract to a new directory. Its
SNAPSHOT_HASHES.json identifies the exact delivered source files.

Read LICENSING.md, docs/THIRD_PARTY.md and docs/licenses/WINDOWS_REVIEW_{version}.md.
Use the clean production environment described there to export the runtime
with tools/offline_runtime.py --windows-portable. Build the Windows launcher
with tools/build_offline_launcher.py and tools/game-patcher/requirements.txt.
Run python tools/windows_local.py NEW.zip WINDOWS_RUNTIME.zip LAUNCHER_DIRECTORY.

The interpreter, native files, packages and their notices are listed in
system/runtime/windows-x86_64/RUNTIME.json. The launcher receipt and notices
are in system/launcher/. The source archive includes the technical record
{WINDOWS_REVIEW_PATH}
and the native library materials under tools/vendor/numpy-gnu-runtime/.
The record covers Windows x64 only. It makes no claim of publisher identity,
legal clearance or permission to redistribute game assets.
"""
    return {'README.txt': '\ufeff' + readme.replace('\n', '\r\n'), 'SOURCE.txt': source}


def check_launcher(info, version, source):
    from build_offline_release import LAUNCHER_SOURCES
    resource = (json.dumps({'version': version}, separators=(',', ':')) + '\n').encode()
    if ('tools/windows_local.py' not in source or 'pyproject.toml' not in source
            or info.get('application_version') != version
            or info.get('version_source_sha256') != source['pyproject.toml']
            or info.get('version_resource_sha256') != hashlib.sha256(resource).hexdigest()
            or info.get('network_downloader') is not False
            or info.get('source_files') != {key: source.get(key) for key in LAUNCHER_SOURCES}
            or not LAUNCHER_SOURCES.issubset(source)):
        raise ValueError('Windows launcher version or source differs from application')


def verify_layout(outer, paths, source):
    """Additional Windows checks after shared exact-member and source validation."""
    launcher = 'system/launcher/'
    runtime = 'system/runtime/' + WINDOWS_TARGET + '/'
    required = (ROOT_FILES - {'Start.sh'}) | {launcher + file for file in (
        'launcher.json', 'Start.ps1', 'THIRD_PARTY_NOTICES.txt')}
    if ({key for key in paths if not key.startswith(('system/app/', runtime))} != required
            or runtime + 'RUNTIME.json' not in paths or 'system/app/pyproject.toml' not in paths):
        raise ValueError('Unexpected Windows package layout')
    version = tomllib.loads(paths['system/app/pyproject.toml'].read_text('utf8'))['project']['version']
    receipt = parse(paths[launcher + 'launcher.json'].read_bytes())
    check_launcher(receipt, version, source)
    if (version != outer.get('version')
            or receipt['executable_sha256'] != outer['files']['ScriptNeko.exe']
            or receipt['notices_sha256'] != outer['files'][launcher + 'THIRD_PARTY_NOTICES.txt']
            or source['LICENSE'] != outer['files']['LICENSE']):
        raise ValueError('Windows package version, launcher or license mismatch')
    for name, text in package_text(version).items():
        if paths[name].read_bytes() != text.encode():
            raise ValueError('Windows package instructions differ: ' + name)


def build(output, runtime, launcher, *, check_dir=None):
    """Verify every file from the actual ZIP before finalizing a new local artifact."""
    from build_offline_release import build as assemble
    output = Path(output).absolute()
    checksum = output.with_suffix('.zip.sha256')
    if (output.suffix != '.zip' or os.path.lexists(output) or os.path.lexists(checksum)
            or not output.parent.is_dir() or output.parent.resolve() != output.parent):
        raise ValueError('Choose a new ZIP and checksum in an existing directory')
    if check_dir is not None:
        check_dir = Path(check_dir).absolute()
        if (os.path.lexists(check_dir) or not check_dir.parent.is_dir()
                or check_dir.parent.resolve() != check_dir.parent):
            raise ValueError('Choose a new check directory')
    with tempfile.TemporaryDirectory(prefix='win-', dir=output.parent) as temp:
        pending = Path(temp) / 'candidate.zip'
        print('Checking source files, launcher, installers and runtime. Building ZIP.', flush=True)
        result = assemble(pending, runtime, None, launcher, root=ROOT,
                          windows_only=True, include_distant_patcher=True)
        folder = check_dir or Path(temp) / 'check'
        print('Checking the extracted Windows package.', flush=True)
        with zipfile.ZipFile(pending) as archive:
            names = archive.namelist()
            validate_names(names)
            if len(names) != len(set(names)) or len(names) != result['files'] + 1:
                raise ValueError('Unexpected Windows ZIP members')
            required = {name for _, _, group in OPTIONAL_PATCHERS for name in group}
            required.add('tools/windows_recovery.py')
            if not {'system/app/' + name for name in required}.issubset(names):
                raise ValueError('Windows RC needs the recovery tool and all companion installer materials')
            folder.mkdir()
            for item in archive.infolist():
                if item.is_dir() or Path(archive.extract(item, folder)) != folder / item.filename:
                    raise ValueError('Unexpected Windows extraction path')
        checked = verify(folder, pristine=True)
        if (checked['distribution'] != WINDOWS_DISTRIBUTION or checked['version'] != result['version']
                or checked['release_review'] != result['release_review']
                or file_hash(pending) != result['sha256']):
            raise ValueError('Final Windows candidate changed')
        sidecar = Path(temp) / 'candidate.sha256'
        sidecar.write_bytes((result['sha256'] + '  ' + output.name + '\n').encode('utf-8'))
        os.link(pending, output)
        os.link(sidecar, checksum)
    return dict(result, pristine=True, extracted_files=len(names), unsigned=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('launcher', type=Path)
    parser.add_argument('--check-dir', type=Path, help='Keep this new verified extraction for smoke tests')
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.runtime, args.launcher, check_dir=args.check_dir), indent=2))
