# SPDX-License-Identifier: GPL-3.0-only
"""Circus loose MES and CRXG. Verify the shared writer before adding choices."""
from dataclasses import dataclass
import re
from struct import unpack_from

from scriptneko.game_assets.contracts import GameAssetError

from .model import Binding, Container

ENGINE = 'Circus (MES / CRXG)'
PLUGIN_IDS = ('vn_circus_crx',)
TRIAL_ENCODING = 'cp932'
NEEDS_SOURCE = True
CHECK_WRITERS = True
_NIGHT = b'\x71\x08\0'
_DAL = b'\x9a\xa2\0'
_MES = re.compile(r'advdata/mes/[^/]+\.mes')
_WRITERS = {
    _NIGHT: (
        ('vn_circus_crx:nightshade-mes', 'nightshade-mes-0871-v1'),
        ('vn_circus_crx:nightshade-mes-choices', 'nightshade-mes-0871-story-and-choices-v2'),
    ),
    _DAL: (
        ('vn_circus_crx:dal-segno-mes', 'dal-segno-mes-a29a-v1'),
        ('vn_circus_crx:dal-segno-source-ui-and-choices', 'dal-segno-mes-a29a-source-ui-v1'),
    ),
}
_CRX = {
    (2, 1, 0, 0): 'crxg-comp2-flags1-direct-mode0-v1',
    (2, 1, 1, 0): 'crxg-comp2-flags1-direct-mode0-v1',
    (2, 1, 256, 0): 'crxg-comp2-flags1-index256-mode0-v1',
    (3, 17, 0, 0): 'crxg-comp3-flags17-count1-opaque-compressed-direct-mode0-v1',
    (3, 17, 1, 0): 'crxg-comp3-flags17-count1-opaque-compressed-direct-mode0-v1',
    (3, 17, 258, 0): 'crxg-comp3-flags17-count1-opaque-compressed-index258-mode0-v1',
}


@dataclass(frozen=True)
class _Loose(Container):
    signature: bytes = b''


def matches(paths):
    return ('advdata/voice.dat' in paths and any(_MES.fullmatch(p) for p in paths)
            and any(p.startswith('advdata/grp/') and p.endswith('.crx') for p in paths))


def interested(path):
    key = path.casefold()
    return bool(_MES.fullmatch(key)) or (key.startswith('advdata/grp/') and key.endswith('.crx'))


def layout_marker(key):
    return key == 'advdata/voice.dat' or interested(key)


def _signature(data):
    count = int.from_bytes(data[:4], 'little')
    offset = 4 + 6 * count
    return data[offset:offset + 3] if 0 < count <= 65535 else b''


def _image(data):
    if len(data) >= 20 and data[:4] == b'CRXG':
        return _CRX.get(unpack_from('<HHhH', data, 12))
    return None


def candidates(path, header, paths, *, formats, source_locale):
    if not interested(path):
        return ()
    if path.casefold().endswith('.mes'):
        signature = _signature(header)
        if signature not in _WRITERS:
            return ()
    elif _image(header):
        signature = b''
    else:
        return ()
    return (_Loose('vn_circus_crx:loose', {'member_name': path}, signature),)


def checked_archives(archives):
    signatures = {spec.signature for _, _, spec, script in archives if script}
    if len(signatures) != 1:
        return []
    if signatures == {_NIGHT}:
        # Only paired sources have positive locale evidence. Include neither
        # shared unlabelled UI files nor a branch lacking its counterpart.
        names = {path.casefold() for path, _, _, script in archives if script}
        paired = {n for n in names if not n.endswith('_eng.mes') and n[:-4] + '_eng.mes' in names}
        paired.update(n[:-4] + '_eng.mes' for n in tuple(paired))
        return [a for a in archives if not a[3] or a[0].casefold() in paired]
    return archives


def selected_member(path, member, *, formats, source_locale):
    # Do not count the deliberately unselected language branch as damaged.
    return not path.casefold().endswith('_eng.mes') or source_locale == 'en'


def dialogue(path, member):
    return path == member and path.casefold().endswith('.mes')


def member_candidate(path, member):
    return path == member and interested(path)


def source_locales(sources):
    ids = {identity for identity, _ in _WRITERS[_NIGHT]}
    langs = {('ja' if rule.codec.codec_id in ids and not source.name.casefold().endswith('_eng.mes')
              else 'en') for source in sources for rule in source.rules if rule.kind == 'dialogue'}
    if len(langs) != 1:
        raise GameAssetError('lineage', 'Expected one source locale for a Circus MES project')
    return tuple(langs)


def _shared(doc):
    return [(u.key, u.source, u.speaker, span) for u, span in zip(doc.units, doc.state.spans, strict=True)
            if u.key.startswith('line-')]


def _agree(formats, before, expanded, configs):
    # Matching counts cannot prove that two projections edit the same bytes.
    # Prove identical line identities, native spans and writes across the file.
    lines = _shared(before)
    if lines != _shared(expanded):
        return False
    if not lines:
        return False
    edits = {key: 'X' + text for key, text, _, _ in (lines[0], lines[-1])}
    outputs = []
    for doc, cfg in zip((before, expanded), configs, strict=True):
        if formats.render(doc, {u.key: u.source for u in doc.units}, cfg) != doc.raw:
            return False
        edited = formats.render(doc, edits, cfg)
        fresh = formats.parse(doc.format_id, edited, cfg)
        if (edited == doc.raw or [(u.key, u.source, u.speaker) for u in fresh.units]
                != [(u.key, edits.get(u.key, u.source), u.speaker) for u in doc.units]):
            return False
        outputs.append(edited)
    return outputs[0] == outputs[1]


def binding(path, member, data, names, *, formats, source_locale):
    if not member_candidate(path, member):
        return None
    if not dialogue(path, member):
        variant = _image(data)
        return Binding('image', 'vn_circus_crx:crxg', {'variant': variant}) if variant else None
    sig = _signature(data)
    if sig not in _WRITERS:
        return None
    expected = 'ja' if sig == _NIGHT and not path.casefold().endswith('_eng.mes') else 'en'
    if source_locale != expected:
        return None
    writers = _WRITERS[sig]
    configs = [{'variant': variant} for _, variant in writers]
    base, extended = [formats.parse(identity, data, cfg)
                      for (identity, _), cfg in zip(writers, configs, strict=True)]
    # The shipped profiles substitute edition-specific protagonist names for
    # dynamic name slots. Never inherit such guesses in an unknown game.
    if any((u.speaker or '').strip() in ('Enju', 'Protagonist', '$n', '&n') for u in extended.units):
        return None
    if not base.units:
        return None
    if not _agree(formats, base, extended, configs):
        raise GameAssetError('ambiguous', 'Circus MES dialogue writers disagree')
    if len(extended.units) == len(base.units):
        return Binding('dialogue', writers[0][0], configs[0])
    for prefix in ('choice-', 'menu-'):
        extra = next((u for u in extended.units if u.key.startswith(prefix)), None)
        if not extra:
            continue
        edited = formats.render(extended, {extra.key: 'X' + extra.source}, configs[1])
        fresh = formats.parse(base.format_id, edited, configs[0])
        expanded = formats.parse(extended.format_id, edited, configs[1])
        expected_units = [(u.key, 'X' + u.source if u == extra else u.source, u.speaker) for u in extended.units]
        if [(u.key, u.source, u.speaker) for u in expanded.units] != expected_units:
            raise GameAssetError('ambiguous', 'A Circus choice failed fresh read')
        if (edited == data or [(u.key, u.source, u.speaker) for u in fresh.units]
                != [(u.key, u.source, u.speaker) for u in base.units]):
            raise GameAssetError('ambiguous', 'A Circus choice changed dialogue')
    return Binding('dialogue', writers[1][0], configs[1])
