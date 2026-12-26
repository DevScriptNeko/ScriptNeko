# SPDX-License-Identifier: GPL-3.0-only
"""Route previously edited Seven Days archives, keeping the language explicit."""
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.game_assets.contracts import GameAssetError, GameAssetRule, GameSource
from . import kiri_reopen, kiri_stock
from .model import Binding


_FILE = 'data.xp3'
_STOCK = kiri_stock._SEVEN
_SIZE = _STOCK[_FILE][0]
_JPEG = 'vn_kirikiri:seven-days-jpeg-metadata'
_DIRECTORY = 'a4c26ee9a660fd21f0e18845c8f98ad2cd966d1262f53e47a4c0992df64d8d79'
VARIANTS = {'seven-days-local-en-v1': 'en', 'seven-days-local-ja-v1': 'ja'}
# Existing plans keep their original projections and exact layout checks.
_MESSAGE_LAYOUT = {
    'en': 'db086761473c752f9b92868e73563631a9d3c12f616ade8548c5f51bb09e84a0',
    'ja': 'c9941e92d21ae44d3bbc0fbb864f2042c64b089d373c36ed3be9ebff1e6089cb',
}
_LAYOUT = {
    'en': '8455b3d6e589184bd1b4300ce0d0852f9be73c6c69368bdd5dcd5f18cdd38e34',
    'ja': 'f368cdd6d0786a752ba3125a749e1b88346da2f99542f3d802af3ee6f529c79b',
}


def _require(ok):
    if not ok:
        raise GameAssetError('lineage', 'Expected the complete Seven Days language-specific archive layout')


def directory(path, index, stream):
    """Routing only. A matching original index is not proof of intact contents."""
    if path != _FILE or index.state.size <= _SIZE:
        return None
    if len(index.members) == 3408 and sha256(kiri_reopen._json([m.name for m in index.members])).hexdigest() == _DIRECTORY:
        return _DIRECTORY
    # Also refuse a renamed member or a missing peer in a recognizable
    # export, rather than retrying that archive as unrelated loose KAG.
    stream.seek(0)
    header = stream.read(11) + (23).to_bytes(8, 'little')
    stream.seek(23)
    marker = stream.read(17)
    if len(marker) == 17 and int.from_bytes(marker[9:], 'little') == 1_256_644_839:
        stream.seek(1_256_644_839)
        if sha256(header + marker + stream.read(_SIZE - 1_256_644_839)).hexdigest() == _STOCK[_FILE][1]:
            return _DIRECTORY
    return None


def choose(archives, paths, source_locale, result):
    if result.xp3_layouts.get(_FILE) != _DIRECTORY:
        return None
    observed = {p: (i['size'], result.xp3_signatures.get(p)) for p, i, _, _ in archives}
    if (len(archives) != len(_STOCK) or set(observed) != set(_STOCK)
            or not _SIZE < observed[_FILE][0] <= _SIZE + 192 * 1024**2
            or any(observed[p] != v[:2] for p, v in _STOCK.items() if p != _FILE)
            or any(s.codec_id != 'vn_kirikiri:xp3' for _, _, s, _ in archives)
            or result.conflicts or any(result.issues.values())
            or {p for p in paths.values() if p.casefold().endswith('.xp3')} != _STOCK.keys()
            or any(p.casefold().endswith(('.ks', '.tjs')) for p in paths.values())):
        result.issues['ambiguous'] += 1
        return 'refused'
    result.languages.update(VARIANTS.values())
    if source_locale not in VARIANTS.values():
        result.issues['language_variant' if source_locale else 'source_language'] += 1
        return 'refused'
    variant = next(key for key, lang in VARIANTS.items() if lang == source_locale)
    archives[:] = [(p, i, replace(s, config={'variant': variant}) if p == _FILE else s, d)
                   for p, i, s, d in archives]
    return 'seven-' + source_locale


def ui(variant, member):
    # The archive codec already replayed the exact text diff on the stock
    # member. The original, unchanged archive still requires its usual pins.
    lang = VARIANTS[variant]
    stock = 'seven-' + lang
    choices = kiri_stock._SEVEN_FIELDS.get(member)
    dialect = kiri_stock.save_dialect(stock, member) or (choices and choices[1].get(stock))
    if dialect:
        return Binding('dialogue', 'vn_kirikiri:kag', dict(variant=kiri_stock._SEVEN_DISPLAY, dialect=dialect))
    return None


def exact_rules(members, accepted, rules):
    # Originally identical JPEGs may now differ. Pin each source separately.
    fixed = tuple(r for r in rules if r.codec.codec_id != _JPEG)
    return fixed + tuple(GameAssetRule(m.name, *accepted[m.name]) for m in members
                         if m.name in accepted and accepted[m.name][1].codec_id == _JPEG)


def language(sources):
    _require(len(sources) == 1 and type(sources[0]) is GameSource)
    source, = sources
    lang = VARIANTS.get(source.archive.config.get('variant'))
    _require(lang and source.name == _FILE and source.archive.codec_id == 'vn_kirikiri:xp3'
             and source.archive.version == '1.0.0' and set(source.archive.config) == {'variant'}
             and source.sha256 and source.sha256 != _STOCK[_FILE][2])
    fixed = []
    for rule in source.rules:
        _require(rule.codec)
        if rule.codec.codec_id == _JPEG:
            digest = rule.codec.config.get('stock_sha256')
            _require(type(digest) is str and re.fullmatch('[a-f0-9]{64}', digest))
            # The input file digest is sealed by the plan. The native JPEG
            # writer also checks the actual slot digest before any change.
            config = dict(rule.codec.config, stock_sha256='0' * 64)
            rule = replace(rule, codec=replace(rule.codec, config=config))
        fixed.append(rule)
    layout = _MESSAGE_LAYOUT if any(r.pattern in kiri_stock._SEVEN_MESSAGES for r in fixed) else _LAYOUT
    _require(kiri_reopen.layout(source.name, fixed) == layout[lang])
    return lang
