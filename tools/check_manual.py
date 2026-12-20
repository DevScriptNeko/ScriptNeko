"""Check English manual navigation/links and inventory every release source file.

No application/plugin import, database access, network, or source mutation.
An optional private JSON ledger records exhaustive static coverage, not a claim
of manual review or legal/functional clearance.
SPDX-License-Identifier: GPL-3.0-only
"""
import argparse
import ast
from collections import Counter
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from source_snapshot import ROOT, source_files
from build_manual_site import USER_DOWNLOADS, GUIDE_METADATA, CURRENT_TECHNICAL_DOCUMENTS, TECHNICAL_SOURCE_SUFFIXES

MANUAL = ROOT / 'docs/en'
LINK = re.compile(r'(?<!!)\[[^\]\n]+\]\(([^\s)]+)(?:\s+"[^"]*")?\)')
POLISH_PROSE = re.compile(r'\b(?:użytkownik(?:a|iem|ów|owi|om|ach)?|użytkownicy|dokumentacj[aeęią]|zainstaluj|sprawdź|wybierz|ustawienia|przykład(?:y|u|em)?|możesz|należy|pamiętaj|zależnoś(?:ć|ci))\b', re.I)
MOJIBAKE = re.compile(r'\ufffd|Ã[\x80-\xbf]|Â[\x80-\xbf]|â[€„“”–—]|ðŸ')


def prose(value):
    return re.sub(r'^```[^\n]*\n.*?^```\s*$', '', value, flags=re.M | re.S)


def english_prose_issues(value):
    """Catch known regressions, not certify a document's natural language.

    Code, link destinations and native names remain valid source/example data.
    The deliberately small word list avoids treating every non-ASCII name as
    foreign prose. Human reading still establishes English and current meaning.
    """
    issues, fence = [], None
    for number, line in enumerate(value.splitlines(), 1):
        marker = re.match(r'^\s{0,3}(`{3,}|~{3,})', line)
        if marker:
            kind = marker[1][0]
            if fence is None:
                fence = (kind, len(marker[1]))
            elif kind == fence[0] and len(marker[1]) >= fence[1]:
                fence = None
            continue
        if fence is not None:
            continue
        line = re.sub(r'`+[^`]*`+', '', line)
        line = re.sub(r'\]\([^)]*\)', ']', line)
        line = re.sub(r'https?://\S+|<[^>]*>', '', line)
        if POLISH_PROSE.search(line):
            issues.append((number, 'known Polish prose marker'))
        if MOJIBAKE.search(line):
            issues.append((number, 'known mojibake/replacement marker'))
    return issues


def heading_ids(value):
    result, seen = set(), Counter()
    for match in re.finditer(r'^#{1,6}\s+(.+?)\s*#*$', prose(value), flags=re.M):
        label = unescape(re.sub(r'<[^>]*>', '', match[1])).lower()
        label = re.sub(r'[^\w\- ]', '', label, flags=re.UNICODE).replace(' ', '-')
        number = seen[label]
        seen[label] += 1
        result.add(label + (f'-{number}' if number else ''))
    return result


def validate_manual(root=ROOT, profile='full'):
    if profile not in {'full', 'user'}:
        raise ValueError('Unknown manual profile')
    manual = root / 'docs/en'
    navigation = json.loads((manual / ('navigation.user.json' if profile == 'user' else 'navigation.json')).read_text(encoding='utf-8'))
    if navigation.get('version') != 1 or navigation.get('language') != 'en':
        raise ValueError('Expected English navigation version 1')
    entries = [navigation['home']]
    for section in navigation['sections']:
        if not section['title'] or not section['pages']:
            raise ValueError('Empty navigation section')
        entries.extend(item['path'] for item in section['pages'] if item['title'])
    if len(set(entries)) != len(entries):
        raise ValueError('Duplicate navigation page')
    errors, pages = [], {}
    for name in entries:
        path = (manual / name).resolve()
        if not path.is_relative_to(manual.resolve()) or path.suffix != '.md' or not path.is_file():
            errors.append(f'Invalid or missing manual page: {name}')
            continue
        pages[path] = path.read_text(encoding='utf-8')
    actual = {path.resolve() for path in manual.rglob('*.md')}
    guide_outputs = {'index.html' if name == navigation['home'] else str(Path(name).with_suffix('.html')).replace('\\', '/')
                     for name in entries}
    if profile == 'full':
        for path in sorted(actual - set(pages)):
            errors.append(f'Page absent from navigation: {path.relative_to(root)}')
    for path, content in pages.items():
        if not content.startswith('# '):
            errors.append(f'Page lacks title: {path.relative_to(root)}')
        for number, reason in english_prose_issues(content):
            errors.append(f'{path.relative_to(root)}:{number}: {reason}; review the English guide prose')
        for match in LINK.finditer(prose(content)):
            target = urlsplit(match[1].strip('<>'))
            if target.scheme or target.netloc:
                continue
            resolved = (path.parent / unquote(target.path)).resolve() if target.path else path
            user_target = resolved in pages or resolved.is_relative_to(root.resolve()) and resolved.relative_to(root.resolve()).as_posix() in USER_DOWNLOADS
            if profile == 'user' and not user_target:
                errors.append(f'{path.relative_to(root)}: link is outside user manual {match[1]}')
                continue
            if not resolved.is_relative_to(root.resolve()) or not resolved.exists():
                errors.append(f'{path.relative_to(root)}: missing local link {match[1]}')
                continue
            name = resolved.relative_to(root.resolve()).as_posix()
            generated = next((root.resolve() / directory for directory in ('docs/site', 'docs/user-site')
                              if resolved.is_relative_to(root.resolve() / directory)), None)
            if generated:
                output = resolved.relative_to(generated).as_posix()
                if output not in guide_outputs:
                    errors.append(f'{path.relative_to(root)}: generated link is not a selected current guide {match[1]}')
                    continue
            elif resolved not in pages and name not in USER_DOWNLOADS:
                if resolved.is_dir() or resolved.suffix.lower() in {'.md', '.markdown', '.rst'}:
                    errors.append(f'{path.relative_to(root)}: link is not a selected current guide or technical download {match[1]}')
                    continue
                if resolved.is_relative_to(root.resolve() / 'docs') and name not in GUIDE_METADATA | CURRENT_TECHNICAL_DOCUMENTS:
                    errors.append(f'{path.relative_to(root)}: documentation record is outside current publication {match[1]}')
                    continue
                if resolved.suffix.lower() not in TECHNICAL_SOURCE_SUFFIXES:
                    errors.append(f'{path.relative_to(root)}: link is not a technical source download {match[1]}')
                    continue
                if target.fragment:
                    errors.append(f'{path.relative_to(root)}: technical download cannot use document anchors {match[1]}')
                    continue
            if target.fragment and resolved.suffix == '.md':
                ids = heading_ids(resolved.read_text(encoding='utf-8'))
                if unquote(target.fragment) not in ids:
                    errors.append(f'{path.relative_to(root)}: missing heading {match[1]}')
    if errors:
        raise ValueError('\n'.join(errors))
    return entries


def validate_documentation(root=ROOT):
    """Check editable first-party Markdown, including archived developer records.

    Archives and generated HTML are deliberately outside this editable-source
    scope. This validates links, not the truth or language quality of prose.
    """
    root = root.resolve()
    paths = {path for path in (root / 'docs').rglob('*.md')
             if not {'site', 'user-site'} & set(path.relative_to(root / 'docs').parts)}
    paths.update(root / name for name in ('README.md', 'CONTRIBUTING.md', 'SOURCE.txt')
                 if (root / name).is_file())
    for directory in ('plugins', 'examples', 'appearance', 'locales'):
        paths.update((root / directory).rglob('README.md'))
    errors, count = [], 0
    for path in sorted(paths, key=lambda item: item.relative_to(root).as_posix()):
        if not path.resolve().is_relative_to(root):
            errors.append(f'Outside documentation root: {path}')
            continue
        content = path.read_text(encoding='utf-8-sig')
        for match in LINK.finditer(prose(content)):
            target = urlsplit(match[1].strip('<>'))
            if target.scheme or target.netloc:
                continue
            count += 1
            resolved = (path.parent / unquote(target.path)).resolve() if target.path else path.resolve()
            label = path.relative_to(root)
            if not resolved.is_relative_to(root) or not resolved.exists():
                errors.append(f'{label}: missing or outside local link {match[1]}')
            elif target.fragment and resolved.suffix == '.md':
                if unquote(target.fragment) not in heading_ids(resolved.read_text(encoding='utf-8-sig')):
                    errors.append(f'{label}: missing heading {match[1]}')
    if errors:
        raise ValueError('\n'.join(errors))
    return {'files': len(paths), 'local_links': count}


def topic(name):
    """Deterministic longest-purpose mapping; not a per-line review assertion."""
    lower = name.lower()
    if lower.startswith(('plugins/vn_', 'plugins/resource_', 'plugins/profile_', 'plugins/games/',
                         'plugins/engines/', 'plugins/resources/', 'examples/game_plugins/')):
        return 'development/game-plugins.md'
    if lower.startswith(('plugins/', 'examples/plugins/')):
        return 'administration/plugins.md'
    groups = (
        (('game_patches', 'game_application', 'editor-game-apply', 'editor-game-launch', 'editor-download'), 'features/export-and-patch.md'),
        (('ai_assistant', 'ai-assistant', 'ai-chat'), 'features/ai-assistant.md'),
        (('mcp',), 'features/mcp.md'),
        (('ai_team', 'ai-team', 'graphic_workflow'), 'features/ai-teams.md'),
        (('graphic',), 'features/graphics.md'),
        (('game_library', 'game-library', 'wizard', 'project-intake', 'project_import'), 'getting-started/first-project.md'),
        (('game_assets', 'game-assets', 'game-plugin-rewrite', 'game_profile', 'game-profile'), 'development/game-plugins.md'),
        (('native_overlay', 'native-overlay', 'overlay', 'editor-hook', 'desktop/', 'luna'), 'features/luna-and-overlay.md'),
        (('support_diagnostic', 'support-diagnostic'), 'operations/diagnostics.md'),
        (('task',), 'features/tasks.md'),
        (('glossary', 'speaker', 'character', 'dialogue_tag', 'dialogue-tag'), 'features/terminology-and-context.md'),
        (('statistic',), 'features/statistics.md'),
        (('module_access', 'module-access', 'account', 'guest', 'project-role', 'project_member', 'project-share', 'access_policy'), 'administration/users-and-sharing.md'),
        (('personal-note', 'chat', 'notification', 'presence'), 'features/collaboration.md'),
        (('global-setting', 'global_setting', 'appearance', 'theme', 'locales/'), 'administration/settings.md'),
        (('format', 'recipe', 'spreadsheet'), 'features/formats-and-recipes.md'),
        (('translation', 'translator', 'queue', 'jobs', 'job_'), 'features/translation.md'),
        (('plugin', 'sdk/'), 'development/plugin-sdk.md'),
    )
    for needles, page in groups:
        if any(item in lower for item in needles):
            return page
    if lower.startswith(('static/', 'templates/')):
        return 'features/dialogue-editor.md'
    if lower.startswith('schemas/'):
        return 'reference/api.md'
    if lower.startswith(('src/scriptneko/bootstrap/', 'app.py', 'start.ps1', 'install.ps1', '.python-version')):
        return 'getting-started/installation.md'
    if lower.startswith('src/') or lower.endswith(('.py', '.json')) and '/' not in lower:
        return 'development/architecture.md'
    if lower.startswith(('tests/', 'tools/', '.github/', 'docs/', 'examples/')):
        return 'development/contributing.md'
    if lower.startswith(('license', 'licensing', 'third_party')):
        return 'reference/licenses.md'
    return 'reference/source-map.md'


def inspect(path, raw):
    if path.suffix in {'.png', '.jpg', '.jpeg', '.woff2', '.exe'}:
        return {'kind': 'binary', 'check': 'complete-byte-read-and-sha256'}
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError:
        return {'kind': 'other-encoding-or-binary', 'check': 'complete-byte-read-and-sha256'}
    result = {'kind': path.suffix.lstrip('.') or 'notice-or-config', 'lines': len(text.splitlines())}
    if path.suffix == '.py':
        try:
            tree = ast.parse(text, filename=path.name)
            nodes = tuple(ast.walk(tree))
            result.update(check='python-ast', functions=sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for node in nodes),
                          classes=sum(isinstance(node, ast.ClassDef) for node in nodes),
                          imports=sum(isinstance(node, (ast.Import, ast.ImportFrom)) for node in nodes))
        except SyntaxError as error:
            result.update(check='python-ast-error', error_line=error.lineno)
    elif path.suffix == '.json':
        try:
            value = json.loads(text)
            result.update(check='json-parse', root_type=type(value).__name__)
        except ValueError:
            result.update(check='json-parse-error')
    else:
        result['check'] = 'complete-text-read-and-classification'
    return result


def inventory(root=ROOT):
    rows = []
    for path in source_files(root):
        name = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        page = topic(name)
        if not (root / 'docs/en' / page).is_file():
            raise ValueError(f'Missing topic for source file {name}: {page}')
        rows.append({'path': name, 'bytes': len(raw), 'sha256': sha256(raw).hexdigest(),
                     'topic': page, 'analysis': inspect(path, raw)})
    return {'format': 1, 'scope': 'release-allowlisted source only; no installation or game data',
            'meaning': 'exhaustive static inventory and topic mapping, not manual, functional or legal clearance',
            'file_count': len(rows), 'bytes': sum(row['bytes'] for row in rows),
            'topic_counts': dict(sorted(Counter(row['topic'] for row in rows).items())), 'files': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', type=Path, help='Write a new private JSON ledger below .artifacts/')
    parser.add_argument('--all-docs', action='store_true', help='Also check local links in all first-party documentation sources')
    parser.add_argument('--profile', choices=('full', 'user'), default='full')
    args = parser.parse_args()
    try:
        entries = validate_manual(profile=args.profile)
        if args.all_docs:
            documentation = validate_documentation()
            print(f'Documentation sources: {documentation["files"]} files; {documentation["local_links"]} local links valid')
        if args.profile == 'user':
            if args.inventory:
                raise ValueError('User manual checks do not export a source inventory')
            print(f'User manual: {len(entries)} pages; selected navigation/local links valid')
            return
        report = inventory()
        if args.inventory:
            target = args.inventory.resolve()
            if not target.is_relative_to((ROOT / '.artifacts').resolve()):
                raise ValueError('Source inventory must remain below .artifacts/')
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('x', encoding='utf-8', newline='\n') as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
        print(f'Manual: {len(entries)} pages; navigation/local links valid; {report["file_count"]} source files fully read, inspected and mapped')
        problems = [row['path'] for row in report['files'] if row['analysis']['check'].endswith('-error')]
        if problems:
            raise ValueError('Static parse errors require review: ' + ', '.join(problems))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    main()
