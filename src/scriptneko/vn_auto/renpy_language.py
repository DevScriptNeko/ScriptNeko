"""Build an additive Ren'Py language ZIP. All game inputs are inert data.

The documented string fallback applies to menu choices and untranslated say
statements. It is global, so a partially translated repeat is a conflict too.
See tools/renpy-language.md for the two upstream revisions and limitations.
"""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO, StringIO
import json
import re
import tokenize
from zipfile import ZipFile, ZipInfo

from scriptneko.formats import FormatError
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.inventory import list_relative_files
from scriptneko.game_library.paths import (
    GameLibraryPathError, assert_unchanged, directory_entries, file_identity, open_readonly, validated_local_root,
)
from scriptneko.languages import locale
from . import renpy
from .scan import Result


FORMAT = 'vn_renpy_container:rpy'
VERSIONS = {'7.4.1.1270', '8.0.3.22090809'}
MAX_SCRIPT = 16 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_LINES = 100000
_RESERVED = re.compile(rb'(?i)\bscriptneko_(?:language|[a-z]{2,3}(?:_|\b))')
_PREFERENCES = re.compile(r'screen +preferences *\( *\) *: *(?:#.*)?')
_CONTEXT = re.compile(r'\{#.*?\}')
# 1513120 has one unpaired, reviewed animation-only module. The existing
# inert RPC2 reader found ATL transforms and no language, screen or say nodes.
_TRANSFORMS = '7b1e28df2a618731728732ebe74622fff18506502573a6e827e8bddb2c587f51'


@dataclass(frozen=True)
class LanguagePack:
    data: bytes
    language: str
    strings: int
    lines: int
    engine: str
    warnings: tuple[str, ...]


def _unsupported():
    raise GameAssetError('renpy_unsupported', 'Use a supported loose base script and a standard Preferences screen.')


def _conflict():
    raise GameAssetError('renpy_conflict', 'Another language add-on or a conflicting screen is already present.')


def _repeat():
    raise GameAssetError('renpy_repeated', 'The same source has different translations or an untranslated occurrence.')


def _read(root, name, identities, limit):
    with open_readonly(root, name, prevent_changes=True) as stream:
        identity = dict(file_identity(stream))
        if identity['size'] > limit:
            raise GameAssetError('limit', 'Ren’Py script budget exceeded.')
        raw = stream.read(identity['size'] + 1)
        if (len(raw) != identity['size'] or dict(file_identity(stream)) != identity
                or identities.setdefault(name, identity) != identity):
            raise GameAssetError('source_changed', 'Game source changed during language export.')
        return raw


def _preferences(raw):
    """Require one real top-level screen declaration, outside strings/comments."""
    count = 0
    try:
        stream = StringIO(raw.decode('utf-8-sig'))
        for token in tokenize.generate_tokens(stream.readline):
            if token.type == tokenize.NAME and token.start[1] == 0 and token.string == 'screen':
                line = token.line.rstrip()
                if re.match(r'screen\s+preferences\b', line):
                    if not _PREFERENCES.fullmatch(line):
                        _unsupported()
                    count += 1
    except (UnicodeError, tokenize.TokenError, SyntaxError):
        _unsupported()
    if count != 1:
        _unsupported()


def _quoted(text):
    # Ren'Py parses old/new as Python string expressions, *not* say literals.
    # Emit only JSON-compatible single string literals. Never interpolate a
    # source expression. Escaped whitespace also survives the RPY codec.
    escapes = {'"': '\\"', '\\': '\\\\', '\n': '\\n'}
    value = '"' + ''.join(escapes[c] if c in escapes else
                          f'\\u{ord(c):04x}' if c.isspace() and c != ' ' else c for c in text) + '"'
    value = re.sub(' {2,}', lambda m: '\\u0020' * len(m[0]), value)
    if json.loads(value) != text:
        _unsupported()
    return value


def _selector(language, caption):
    # On 7.4 ordinary overlay_screens are suppressed by the game menu. Both
    # pinned branches run interact_callbacks before composing the scene.
    return f'''# ScriptNeko language add-on. The original screens stay intact.
screen scriptneko_language_choice():
    zorder 190
    if renpy.get_screen("preferences") is not None:
        frame:
            xalign 0.98
            yalign 0.02
            hbox:
                spacing 12
                textbutton "Original" action Language(None)
                textbutton "{caption}" action Language("{language}")

init 100 python:
    def scriptneko_language_menu():
        if renpy.get_screen("preferences") is not None and renpy.get_screen("scriptneko_language_choice") is None:
            renpy.show_screen("scriptneko_language_choice", _transient=True)
    config.interact_callbacks.append(scriptneko_language_menu)
'''.encode('utf-8')


def _package(codec, language, caption, pairs):
    output = BytesIO()
    output.write(f'translate {language} strings:\n'.encode('ascii'))
    for source, target in pairs.items():
        output.write(f'    old {_quoted(source)}\n    new {_quoted(target)}\n'.encode('utf-8'))
        if output.tell() > MAX_SCRIPT:
            raise GameAssetError('limit', 'Ren’Py language table exceeds 16 MiB.')
    script = output.getvalue()
    path = f'game/tl/{language}/scriptneko_strings.rpy'
    menu = 'game/scriptneko_language.rpy'
    selector = _selector(language, caption)
    bundle = BytesIO()
    with ZipFile(bundle, 'w') as archive:
        for name, data in ((path, script), (menu, selector)):
            archive.writestr(ZipInfo(name), data)
    bundle.seek(0)
    with ZipFile(bundle) as archive:
        raw = archive.read(path)
        if archive.namelist() != [path, menu] or archive.read(menu) != selector or raw != script:
            raise GameAssetError('roundtrip', 'The Ren’Py language archive could not be verified.')
    # Fresh read through ScriptNeko's non-executing source codec.
    binding = renpy.binding('game/script.rpy', 'script.rpy', raw, frozenset())
    parsed = codec.parse(raw, binding.config)
    if ([unit.source for unit in parsed.units] != list(pairs.values())
            or codec.render(parsed, {}, binding.config) != raw):
        raise GameAssetError('roundtrip', 'The Ren’Py language table could not be verified.')
    return bundle.getvalue()


def _collect(root, paths, scripts, codec, identities, check):
    result = Result()
    tracks = renpy.prepare(root, paths, None, result, check)
    renpy.finalize(tracks, set(), result)
    identities.update(result.dependencies)
    pairs, unchanged, pending = {}, set(), set(scripts)
    lines = total = count = 0
    for key, name in paths.items():
        if not key.startswith('game/') or not key.endswith(('.rpy', '.rpym')):
            continue
        check()
        count += 1
        if count > renpy.MAX_TRACK_FILES:
            raise GameAssetError('limit', 'Too many Ren’Py scripts.')
        raw = _read(root, name, identities, min(MAX_SCRIPT, MAX_TOTAL - total))
        total += len(raw)
        if _RESERVED.search(raw):
            _conflict()
        if key == 'game/screens.rpy':
            _preferences(raw)
        elif re.search(rb'(?m)^screen\s+preferences\b', raw):
            _conflict()
        if re.search(rb'(?m)^[ \t]*(?:define +|\$ *)?config\.(?:tl_directory|language|translate_strings|force_archives) *=', raw):
            _unsupported()
        if not renpy.dependency_path(name):
            continue
        binding = renpy.binding(name, name[5:], raw, frozenset(), tracks=tracks)
        if not binding:
            continue
        if re.search(rb'(?m)^translate\s+', raw.removeprefix(b'\xef\xbb\xbf')):
            _unsupported()
        original = codec.parse(raw, binding.config)
        replacements = {}
        if name in scripts:
            pending.remove(name)
            edited = scripts[name]
            if edited != raw:
                after = codec.parse(edited, binding.config)
                if [u.key for u in original.units] != [u.key for u in after.units]:
                    _unsupported()
                replacements = {a.key: b.source for a, b in zip(original.units, after.units) if a.source != b.source}
                if codec.render(original, replacements, binding.config) != edited:
                    raise GameAssetError('lineage', 'Only translations saved by the original RPY codec are supported.')
        for unit in original.units:
            source = unit.source
            if unit.key in replacements:
                target = replacements[unit.key]
                if source in unchanged or pairs.setdefault(source, target) != target:
                    _repeat()
                lines += 1
            else:
                if source in pairs:
                    _repeat()
                unchanged.add(source)
            if len(pairs) + len(unchanged) > MAX_LINES or lines > MAX_LINES:
                raise GameAssetError('limit', 'Too many Ren’Py strings.')
    if pending:
        _unsupported()
    if not pairs:
        raise GameAssetError('renpy_empty', 'Translate a line and prepare a new native export first.')
    # StringTranslator also retries a miss after removing {#context} tags.
    if any(_CONTEXT.sub('', source) in pairs for source in unchanged):
        _repeat()
    return pairs, lines


def _layout(root, paths, identities):
    if not {'renpy/__init__.py', 'renpy/vc_version.py', 'game/screens.rpy'} <= paths.keys():
        _unsupported()
    if 'lock.txt' in paths or 'game/lock.txt' in paths:
        _unsupported()
    for name, directory in directory_entries(root / 'game'):
        if name.casefold().startswith('scriptneko_language.'):
            _conflict()
        if name.casefold() == 'tl' and (not directory or name != 'tl' or any(
                child.casefold().startswith('scriptneko_') for child, _ in directory_entries(root / 'game' / 'tl'))):
            _conflict()
    for key, name in paths.items():
        if not key.startswith('game/'):
            continue
        if key.endswith(('.rpa', '.rpe')):
            _unsupported()
        if key.endswith(('.rpyc', '.rpymc')) and key[:-1] not in paths:
            if (key != 'game/transforms.rpyc'
                    or sha256(_read(root, name, identities, MAX_SCRIPT)).hexdigest() != _TRANSFORMS):
                _unsupported()


def build_language_pack(root, scripts, target_locale, *, codec, caption=None, check=lambda: None):
    """Create two new files in memory from verified native RPY outputs only.

    The caller owns authorization, delivery hashes and detection witnesses.
    No input paths or arbitrary names are ever copied into the ZIP.
    """
    try:
        tag = locale(target_locale)
    except ValueError:
        _unsupported()
    if (not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}', tag)
            or codec.format_id != FORMAT or not scripts or len(scripts) > renpy.MAX_TRACK_FILES):
        _unsupported()
    language = 'scriptneko_' + tag.lower().replace('-', '_')
    if not isinstance(caption, str) or not re.fullmatch(r'[\w -]{1,26}', caption):
        caption = tag
    if (any(type(name) is not str or not name.startswith('game/') or not name.endswith('.rpy')
            or type(raw) is not bytes or not 0 < len(raw) <= MAX_SCRIPT for name, raw in scripts.items())
            or sum(map(len, scripts.values())) > MAX_TOTAL):
        _unsupported()
    try:
        root = validated_local_root(root)
        paths = {name.casefold(): name for name in list_relative_files(root, check=check)}
        identities = {}
        _layout(root, paths, identities)
        metadata = {k: _read(root, paths[k], identities, 65536)
                    for k in ('renpy/__init__.py', 'renpy/vc_version.py')}
        version = renpy.runtime(paths, metadata)
        if version not in VERSIONS:
            _unsupported()
        pairs, lines = _collect(root, paths, scripts, codec, identities, check)
        output = _package(codec, language, caption, pairs)
        for name, snapshot in identities.items():
            check()
            assert_unchanged(root, name, snapshot)
        if tuple(paths.values()) != list_relative_files(root, check=check):
            raise GameAssetError('source_changed', 'Game layout changed during language export.')
        _layout(root, paths, identities)
    except (OSError, GameLibraryPathError):
        raise GameAssetError('source_changed', 'Game sources are missing, linked or changed.') from None
    except FormatError:
        raise GameAssetError('renpy_unsupported', 'Cannot verify these script literals and their controls.') from None
    return LanguagePack(output, language, len(pairs), lines, version,
                        ('global_string_lookup', 'loose_text_only', 'display_unverified'))
