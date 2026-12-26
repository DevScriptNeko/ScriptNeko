# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed KAG2 scripts with a native UTF-16LE BOM output when CP932 cannot
represent an edit. No code-page guessing in the generic KAG reader.

The source is either canonical CP932 or UTF-16LE with a BOM. A no-op keeps
the exact original bytes. Promote only after matching the complete visible
unit sequence in both encodings and preserve the original command text.
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError


from . import kag_menus

VARIANT = 'kag-unicode-v1'
LOCAL = 'kag-unicode-local-v1'
LOCAL_PAIR = 'kag-unicode-local-pair-v1'
AUTO = 'kag-unicode-auto-v1'
_BOM = b'\xff\xfe'
_LIMIT = 4 * 1024**2
_DIALECTS = {'plain': 'kag-text-v1', 'wrap': 'insani-wrap-v1',
             'collage-ui': 'collage-ui-literals-v1',
             'labels': 'kag-bracket-label-v1', 'roles': 'kag-literal-roles-v1',
             'cicadas': 'kag-literal-roles-v1', 'remembrance': 'insani-wrap-v1',
             'remembrance-plus': 'insani-wrap-v1', 'cicadas-en': 'insani-wrap-v1'}

_IO_INLINE = ('io-ja-about', 'io-en-about', 'io-ja-eve')
_DIALECTS.update(dict.fromkeys(_IO_INLINE, 'kag-text-v1'))
_DIALECTS.update(dict.fromkeys(('ui-' + d for d in kag_menus.LAYOUTS), 'insani-wrap-v1'))
_DIALECTS.update(dict.fromkeys((
    'ui-haze-ja-prompts', 'ui-haze-en-prompts', 'haze-en-quoted',
    'ui-collage-en-first', 'ui-remembrance-en-controls', 'remembrance-quoted',
    'io-ja-afterinit', 'io-ja-first', 'io-ja-gvolume2', 'io-ja-historylayer', 'io-ja-mainwindow',
    'io-ja-menus', 'io-ja-yesnodialog', 'io-en-first', 'io-en-mainwindow', 'io-en-menus',
    'io-en-yesnodialog', 'io-en-postscript',
), 'insani-wrap-v1'))

_DIALECTS['haze-ja-quoted'] = 'kag-bracket-label-v1'


@dataclass(frozen=True)
class _State:
    digest: str
    encoding: str
    dialect: str


def validate_config(config):
    if (not isinstance(config, Mapping) or set(config) != {'variant', 'dialect'}
            or any(type(k) is not str for k in config)
            or type(config['variant']) is not str or config['variant'] not in (VARIANT, LOCAL, LOCAL_PAIR, AUTO)
            or type(config['dialect']) is not str or config['dialect'] not in _DIALECTS
            or (config['variant'] == AUTO and config['dialect'] not in ('plain', 'wrap'))):
        raise FormatError('config', 'Choose a known Unicode KAG dialect')


def _interleave(raw, dialogue):
    """Keep ruby text and reading adjacent at the position of their tag."""
    from . import kag_attributes

    fields, plain = kag_attributes._inspect(raw)
    offsets = {key: left for key, left, _, _ in plain.state.spans}
    tags = {key: left for left, _, key in fields.state.spans}
    for field in fields.state.fields:
        if field.reading_key:
            tags[field.key] = tags[field.reading_key]
    if offsets.keys() & tags.keys() or {u.key for u in dialogue} != offsets.keys():
        raise FormatError('structure', 'Dialogue and attribute views disagree')
    offsets.update(tags)
    ordered = sorted(dialogue + fields.units, key=lambda u: offsets[u.key])
    return tuple(replace(u, order=i) for i, u in enumerate(ordered))


def _inspect(raw, dialect):
    from .scenario import KagScenario

    if type(raw) is not bytes or not 0 < len(raw) <= _LIMIT:
        raise FormatError('limit', 'Expected a bounded KAG script')
    if raw.startswith((b'\xfe\xff', b'\xef\xbb\xbf', b'\xff\xfe\x00\x00', b'\xfe\xfe')):
        raise FormatError('encoding', 'Expected plain CP932 or BOM-marked UTF-16LE')
    wide = raw.startswith(_BOM)
    enc = 'utf-16-le' if wide else 'cp932'
    body = raw[2:] if wide else raw
    try:
        text = body.decode(enc)
        if text.encode(enc) != body or '\ufeff' in text or '\x00' in text:
            raise ValueError()
    except ValueError as exc:
        raise FormatError('encoding', 'Expected reversible native KAG text') from exc
    cfg = {'variant': _DIALECTS[dialect], 'encoding': enc}
    if dialect in _IO_INLINE:
        from . import kag_io_inline

        base = kag_io_inline.parse(raw, cfg, dialect)
    elif dialect == 'cicadas-en':
        from . import kag_cicadas_en

        base = kag_cicadas_en.parse(raw, cfg)
    elif dialect in ('ui-remembrance-en-controls', 'remembrance-quoted'):
        from . import kag_remembrance

        base = kag_remembrance.parse(raw, cfg, dialect)
    elif dialect in ('ui-haze-en-prompts', 'ui-haze-ja-prompts'):
        from . import kag_haze

        base = kag_haze.parse(raw, cfg, dialect)
    elif dialect == 'ui-collage-en-first':
        from . import kag_collage_first

        base = kag_collage_first.parse(raw, cfg)
    elif dialect.startswith(('io-', 'ui-')):
        from . import kag_ioce

        base = kag_ioce.parse(raw, cfg, dialect)
    elif dialect in ('remembrance', 'remembrance-plus'):
        from . import kag_wrap

        parse_text = kag_wrap.parse_extended if dialect == 'remembrance-plus' else kag_wrap.parse_labeled
        base = parse_text(raw, cfg)
    elif dialect == 'collage-ui':
        from . import kag_collage_ui

        base = kag_collage_ui.parse(raw, cfg)
    else:
        base = KagScenario().parse(raw, cfg)
    units = base.units
    if dialect in ('haze-ja-quoted', 'haze-en-quoted'):
        from . import kag_haze

        units = kag_haze.quoted(base, cfg, dialect)
    if dialect == 'cicadas':
        units = _interleave(raw, units)
    if dialect == 'plain':
        # The old JP io scripts use an isolated backslash for a line control.
        # Keep it and any ambiguous adjacent text in the source, outside edits.
        units = tuple(replace(u, order=i) for i, u in enumerate(
            u for u in base.units if '\\' not in u.source))
    doc = Document(base.format_id, raw, units, _State(sha256(raw).hexdigest(), enc, dialect))
    return doc, base, cfg, text


def parse(raw, config):
    validate_config(config)
    return _inspect(raw, config['dialect'])[0]


def render(document, translations, config):
    from .scenario import KagScenario

    validate_config(config)
    dialect = config['dialect']
    if type(document) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected an inspected KAG document')
    checked, base, cfg, text = _inspect(document.raw, dialect)
    def verify():
        if (type(document.raw) is not bytes or type(document.api_version) is not int
                or document != checked or type(document.state) is not _State or document.state != checked.state):
            raise FormatError('snapshot', 'The inspected KAG document changed')
    verify()
    known = {u.key: u.source for u in checked.units}
    captured = KagScenario._capture_targets(translations, known)
    verify()
    edits = {k: v for k, v in captured.items() if v != known[k]}
    if not edits:
        return checked.raw
    if sum(map(len, edits.values())) > _LIMIT:
        raise FormatError('limit', 'KAG changes exceed the text budget')
    if any(not v or '\\' in v or '\ufeff' in v for v in edits.values()):
        raise FormatError('structure', 'Keep the original KAG text and line-control positions')
    try:
        if cfg['encoding'] == 'cp932':
            try:
                wide = any(v.encode('cp932').decode('cp932') != v for v in edits.values())
            except UnicodeEncodeError:
                wide = True
            if wide:
                peer, base, cfg, _ = _inspect(_BOM + text.encode('utf-16-le'), dialect)
                if peer.units != checked.units:
                    raise FormatError('structure', 'Encoding change altered a KAG unit or speaker')
        if dialect == 'cicadas':
            from . import kag_attributes

            keys = {u.key for u in base.units}
            rows = {k: v for k, v in edits.items() if k in keys}
            attrs = {k: v for k, v in edits.items() if k not in keys}
            result = KagScenario().render(base, rows, cfg) if rows else base.raw
            if attrs:
                # Recompute attribute offsets on the translated dialogue. A
                # second render against the input snapshot would lose edits.
                settings = kag_attributes.config()
                fresh = kag_attributes.parse(result, settings)
                result = kag_attributes.render(fresh, attrs, settings)
        elif dialect in _IO_INLINE:
            from . import kag_io_inline

            result = kag_io_inline.render(base, edits, cfg, dialect)
        elif dialect == 'cicadas-en':
            from . import kag_cicadas_en

            result = kag_cicadas_en.render(base, edits, cfg)
        elif dialect in ('ui-remembrance-en-controls', 'remembrance-quoted'):
            from . import kag_remembrance

            result = kag_remembrance.render(base, edits, cfg, dialect)
        elif dialect in ('ui-haze-en-prompts', 'ui-haze-ja-prompts'):
            from . import kag_haze

            result = kag_haze.render(base, edits, cfg, dialect)
        elif dialect == 'haze-en-quoted':
            from . import kag_haze

            result = kag_haze.restore_wraps(KagScenario().render(base, edits, cfg), edits, cfg)
        elif dialect == 'ui-collage-en-first':
            from . import kag_collage_first

            result = kag_collage_first.render(base, edits, cfg)
        elif dialect.startswith(('io-', 'ui-')):
            from . import kag_ioce

            result = kag_ioce.render(base, edits, cfg, dialect)
        elif dialect in ('remembrance', 'remembrance-plus'):
            from . import kag_wrap

            write_text = kag_wrap.render_extended if dialect == 'remembrance-plus' else kag_wrap.render_labeled
            result = write_text(base, edits, cfg)
        elif dialect == 'collage-ui':
            from . import kag_collage_ui

            result = kag_collage_ui.render(base, edits, cfg)
        else:
            result = KagScenario().render(base, edits, cfg)
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Unicode text') from exc
    after = _inspect(result, dialect)[0]
    expected = tuple(replace(u, source=edits.get(u.key, u.source)) for u in checked.units)
    if after.units != expected or after.state.encoding != cfg['encoding']:
        raise FormatError('structure', 'Encoding or edits changed the KAG text layout')
    return result
