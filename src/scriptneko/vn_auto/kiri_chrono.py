# SPDX-License-Identifier: GPL-3.0-only
"""Strict, four-file reimport of the verified Chrono Jotter XP3 installation."""
from dataclasses import replace
from hashlib import sha256

from scriptneko.game_assets.contracts import GameAssetError

from . import kiri_reopen, kiri_stock
from .model import Binding


_CHAIN = 'standard-unprotected-chain-v1'
_DATA = 'Data.xp3'
# Negative identification only. A partial set of already-edited archives must
# not fall through to generic KAG recognition when the stock digests change.
_ANCHORS = {
    'Data.xp3': 'ab5333db47a317566acc75b63e3c00eca802d2d07b5a35e48f08abbc5de408d6',
    'face.xp3': '2216fbafe783533de1852b56fb0b8bbbc46c68b8cc61ebbe4983bc1b7d482b96',
    'others.xp3': '3154207d6b47cc5ab41faa26a0f42b24fbb696c9c81bdc0e89a9a36a76982c5b',
    'rule.xp3': '9cbcd18848f43fc0b8dcd66d1a1965cd02826fb721946cc9d41b4581d0761cd7',
}

_LANGUAGES = {'en': 'chrono', 'zh-CN': 'chrono-zh'}
_DATA_LAYOUT = {
    'chrono': ('888a23920812e75642423a013818b2c0094c6e05ec93bfc49efda8e0247c8726',
               '6d633fe801c07380ff982e0e62fd81e3425e661fd167b352becd1eed31b7f812'),
    'chrono-zh': ('7b62667a9386965469df14efe29fc830530d320d064757f2b6a7f89b8741efe6',
                  'a6b0353d4b191f1dc3f66002f47937e1e15ff0b3564c24654457b599303004ae'),
}
_LITERAL_FLAGS = (
    'ac20ce6ddcccfb11fc67b47d51bf98354373cce382d98ce6f354dae566c34d56',
    '0d4a0b8270c6776381be6d68209b4b30956b003fb7ad90cdd1bea2022c7804b4',
)
_PICTURES = {
    'face.xp3': 'fbc89b32094e67a65c521dee24900559fb9ac54227fe8086b15964a48263bd76',
    'others.xp3': '553ce39d2c70da18c8d9eab80793b2711276640810cbb7478dff83aabe2e4843',
    'rule.xp3': '71c6af8d8fade3bae4028d77ef7a95c4a67a857b881a004aec6c28a528c08092',
}


def directory(path, index):
    if path in _ANCHORS:
        digest = sha256()
        for i, member in enumerate(index.members):
            if i:
                digest.update(b'\x00')
            digest.update(member.name.encode('utf-8'))
        if digest.hexdigest() == _ANCHORS[path]:
            return 'chrono-verified-paths'
    return None


def _variant(path, source):
    stem = 'data-' + source if path == _DATA else path[:-4]
    return 'chrono-local-' + stem + '-v1'


def local(variant):
    return type(variant) is str and variant.startswith('chrono-local-')


def route(archives, paths, source, result):
    """Use only the original file set. The native codec proves each changed prefix."""
    stock = kiri_stock._CHRONO
    if {p for p in paths.values() if p.casefold().endswith('.xp3')} != stock.keys():
        if 'chrono-verified-paths' in result.xp3_layouts.values():
            result.issues['ambiguous'] += 1
            return 'refused'
        return None
    if not any(path in stock and ident['size'] != stock[path][0] for path, ident, _, _ in archives):
        return None
    if (len(archives) != len(stock) or {a[0] for a in archives} != stock.keys() or result.conflicts
            or any(result.issues.values()) or any(p.casefold().endswith(('.ks', '.tjs')) for p in paths.values())):
        result.issues['ambiguous'] += 1
        return 'refused'
    selected = []
    for path, identity, spec, dialogue in archives:
        size, signature, _ = stock[path]
        edited = identity['size'] != size
        if (spec.codec_id != 'vn_kirikiri:xp3' or spec.config != {'variant': _CHAIN}
                or not size <= identity['size'] <= size + 128 * 1024**2
                or (result.xp3_signatures.get(path) == signature) == edited):
            result.issues['ambiguous'] += 1
            return 'refused'
        if edited and source in _LANGUAGES:
            spec = replace(spec, config={'variant': _variant(path, source)})
        selected.append((path, identity, spec, dialogue))
    result.languages.update(_LANGUAGES)
    if source not in _LANGUAGES:
        result.issues['language_variant' if source else 'source_language'] += 1
        return 'refused'
    archives[:] = selected
    return _LANGUAGES[source]


def binding(stock, path, member):
    # Only for a successfully verified revision. The codec always evaluates
    # edits against the exact original ordinal and language, never a guess.
    if path != _DATA:
        return None
    if member.endswith('.jpg'):
        return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata',
                       {'format': 'jpeg', 'variant': 'kag-native-jpeg-v1'})
    if stock == 'chrono-zh':
        return kiri_stock.chrono_zh_binding(member)
    if member in kiri_stock.CHRONO_PAGES or member == kiri_stock.CHRONO_NAMES:
        return kiri_stock.chrono_display(member, chapters=True)
    if member == 'macro/systemstring.tjs':
        return Binding('dialogue', kiri_stock._UI, {'encoding': 'utf-16-le',
                       'variant': 'chrono-direct-interface-literals-v1', 'mode': 'system-string-en', 'body': 'none'})
    return None


def _check(ok):
    if not ok:
        raise GameAssetError('lineage', 'Expected the reviewed Chrono Jotter archive and rule set')


def check_source(stock, path, digest, variant, rules):
    _check(stock in _DATA_LAYOUT and path in kiri_stock._CHRONO and digest and all(r.codec for r in rules))
    changed = digest != kiri_stock._CHRONO[path][2]
    expected = _variant(path, 'en' if stock == 'chrono' else 'zh-CN') if changed else _CHAIN
    layout = _DATA_LAYOUT[stock][changed] if path == _DATA else _PICTURES[path]
    if path == _DATA and stock == 'chrono' and any(r.codec.config.get('mode') == 'script-flags' for r in rules):
        layout = _LITERAL_FLAGS[changed]
    _check(variant == expected and kiri_reopen.layout(path, rules) == layout)


def language(sources):
    _check(len(sources) == 4 and {s.name for s in sources} == kiri_stock._CHRONO.keys())
    data = next(s for s in sources if s.name == _DATA)
    chinese = any(r.codec and r.codec.config.get('mode') == 'system-string-zh-cn' for r in data.rules)
    source = 'zh-CN' if chinese else 'en'
    for s in sources:
        _check(s.archive.codec_id == 'vn_kirikiri:xp3' and s.archive.version == '1.0.0'
               and set(s.archive.config) == {'variant'})
        check_source(_LANGUAGES[source], s.name, s.sha256, s.archive.config['variant'], s.rules)
    return source
