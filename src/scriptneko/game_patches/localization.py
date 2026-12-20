"""Offline release copy, selected by the project's target language.

Only complete, bundled translations are used. Unsupported languages fall back
to English; the installer's UI language never depends on the author's browser.
"""


def language(value):
    primary = value.replace('_', '-').split('-', 1)[0].lower() if isinstance(value, str) else ''
    return primary if primary in ('en', 'pl') else 'en'


_README = {
    'en': {
        'author': 'Author / team',
        'install': 'Installation',
        'steps': (
            '1. Extract the ENTIRE ZIP into a separate folder. Keep all files together.\n'
            '2. Close the game and run ScriptNekoPatcher.exe.\n'
            '3. Select the folder containing the supported version of the game and choose Install.\n'
            '4. Original-file backups are enabled by default. To undo the translation, open Info '
            'in this same patcher and choose Restore originals.'
        ),
        'requirements': 'No Python, ScriptNeko, AI account or translation plugin is required on the player\'s PC. '
                        'The patcher does not download files or launch the game.',
        'compatibility': 'The patcher accepts only the exact supported original game, or a verified previous '
                         'ScriptNeko patch with retained original files. It will not overwrite unrelated modifications.',
        'integrity': 'SHA-256 verifies file consistency, not publisher identity. Distribute the complete ZIP '
                     'through your trusted release channel.',
        'welcome': 'Welcome', 'instructions': 'Additional instructions',
        'changelog': 'Changelog', 'credits': 'Credits', 'completion': 'After installation',
        'extras': 'Additional files',
        'extras_help': 'These files are copied into the game folder using the paths below. Existing files '
                       'are always backed up before replacement, even if the general backup option is off. '
                       'Restore originals restores replaced files and removes files added by this patch. '
                       'The installer does not launch additional EXE files.',
    },
    'pl': {
        'author': 'Autor / zespół',
        'install': 'Instalacja',
        'steps': (
            '1. Rozpakuj CAŁĄ paczkę ZIP do osobnego folderu. Zachowaj wszystkie pliki razem.\n'
            '2. Zamknij grę i uruchom ScriptNekoPatcher.exe.\n'
            '3. Wskaż folder zawierający obsługiwaną wersję gry i wybierz Instaluj.\n'
            '4. Kopia oryginalnych plików jest domyślnie włączona. Aby cofnąć tłumaczenie, '
            'otwórz Info w tym samym patcherze i wybierz Przywróć oryginały.'
        ),
        'requirements': 'Na komputerze gracza nie są potrzebne Python, ScriptNeko, konto AI ani plugin do tłumaczeń. '
                        'Patcher nie pobiera plików i nie uruchamia gry.',
        'compatibility': 'Patcher obsługuje wyłącznie dokładnie zgodny oryginał gry albo zweryfikowany poprzedni '
                         'patch ScriptNeko z zachowanymi oryginałami. Nie nadpisuje innych modyfikacji.',
        'integrity': 'SHA-256 sprawdza spójność plików, a nie tożsamość wydawcy. Udostępniaj kompletny ZIP '
                     'przez zaufany kanał dystrybucji.',
        'welcome': 'Powitanie', 'instructions': 'Dodatkowe instrukcje',
        'changelog': 'Lista zmian', 'credits': 'Podziękowania', 'completion': 'Po instalacji',
        'extras': 'Dodatkowe pliki',
        'extras_help': 'Pliki są kopiowane do folderu gry według poniższych ścieżek. Istniejące pliki '
                       'zawsze otrzymują kopię przed podmianą, także przy wyłączonej ogólnej opcji kopii. '
                       'Przywracanie oryginałów odtwarza podmienione pliki i usuwa pliki dodane przez patch. '
                       'Instalator nie uruchamia dodatkowych plików EXE.',
    },
}


def readme(manifest):
    branding = manifest['branding']
    custom = branding.get('readme_text', '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if custom:
        return (custom + '\n').encode('utf-8')
    copy = _README[language(manifest.get('locale'))]
    paragraphs = [f"{branding['title']} {branding['version']}"]
    if branding.get('author'):
        paragraphs.append(f"{copy['author']}: {branding['author']}")
    paragraphs.extend((copy['install'], copy['steps'], copy['requirements'], copy['compatibility'], copy['integrity']))
    if manifest.get('extras'):
        paragraphs.extend((copy['extras'], copy['extras_help'],
                           '\n'.join('- ' + item['path'] for item in manifest['extras'])))
    for name in ('welcome', 'instructions', 'changelog', 'credits', 'completion'):
        if branding.get(name, '').strip():
            paragraphs.extend((copy[name], branding[name]))
    return ('\n\n'.join(paragraphs) + '\n').encode('utf-8')


def source_instructions(locale):
    """Always included, including when the author overrides the README body."""
    if language(locale) == 'pl':
        text = ('ŹRÓDŁA PATCHERA — GPL-3.0-only\n\n'
                'Edytowalny kod tego patchera, instrukcje kompilacji, wersje zależności i licencje '
                'są dołączone wewnątrz EXE. Otwórz Info → Zapisz źródła patchera lub użyj:\n\n'
                'ScriptNekoPatcher.exe --extract-source ScriptNekoPatcher-source.zip\n\n'
                'Wskaż nowy plik ZIP; istniejące pliki nie są nadpisywane. Nie jest wymagany internet, '
                'konto ani zainstalowana gra. Źródła nie zawierają gry ani tłumaczenia. '
                'Bez uruchamiania EXE (również na Linuksie) można użyć darmowego narzędzia '
                'pyi-archive_viewer z PyInstaller i polecenia X, aby wyodrębnić '
                'wpis ScriptNekoPatcher-source.zip w katalogu scriptneko-source. '
                'Skopiuj dokładną nazwę wpisu wyświetloną przez narzędzie. '
                'Format źródeł to standardowy ZIP bez hasła; opis kompilacji jest w '
                'tools/game-patcher/README.md. Prawa do treści gry i dodatkowych plików są odrębne.')
    else:
        text = ('PATCHER CORRESPONDING SOURCE — GPL-3.0-only\n\n'
                'This EXE includes its editable patcher source, build instructions, dependency versions '
                'and licenses. Open Info → Save patcher source, or run:\n\n'
                'ScriptNekoPatcher.exe --extract-source ScriptNekoPatcher-source.zip\n\n'
                'Choose a new ZIP file; existing files are never overwritten. No internet, account or '
                'installed game is required. The source contains no game or translation content. '
                'To extract without running the EXE (including on Linux), use the free PyInstaller '
                'pyi-archive_viewer tool and its X command to extract the '
                'ScriptNekoPatcher-source.zip entry under scriptneko-source. '
                'Copy the exact entry name displayed by the tool. '
                'The source is a standard ZIP without a password; build instructions are in '
                'tools/game-patcher/README.md. Rights to the game content and additional files are separate.')
    return (text + '\n').encode('utf-8')
