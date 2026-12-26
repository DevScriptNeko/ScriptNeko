# SPDX-License-Identifier: GPL-3.0-only
"""Positive format checks for XP3 entries already readable as ordinary data."""
import re

from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba, parse_png_chunks

from .scenario import KagScenario
from . import tlg5

PLAIN_MEMBER_LIMIT = 4096


def _reject():
    raise GameAssetError('protected', 'Marked XP3 member has no verified plain representation')


def check_plain_size(name, size):
    if not name.casefold().endswith(('.ks', '.png', '.tlg')) or not size:
        _reject()
    if size > (4 if name.casefold().endswith('.ks') else 32) * 1024**2:
        raise GameAssetError('limit', 'Marked XP3 member exceeds its validation budget')


def check_plain_shape(index, lengths, *, all_entries=False):
    """Bound the whole transaction before reading any member body."""
    if index.state.unknown or not (all_entries or any(m.state.flags for m in index.members)):
        _reject()
    if len(index.members) > PLAIN_MEMBER_LIMIT:
        raise GameAssetError('limit', 'Marked XP3 directory exceeds the member budget')
    expanded = stored = 0
    for m in index.members:
        length = lengths.get(m.key, m.size)
        expanded += max(m.size, length)
        stored += max(m.state.stored, lengths.get(m.key, 0))
        if all_entries or m.state.flags:
            check_plain_size(m.name, m.size)
            check_plain_size(m.name, length)
    if max(expanded, stored) > 128 * 1024**2:
        raise GameAssetError('limit', 'Marked XP3 archive exceeds the validation budget')


def _scenario(raw):
    # Parse complete text and real KAG controls. No script evaluation.
    if raw.startswith((b'\xff\xfe\x00\x00', b'\x00\x00\xfe\xff')):
        _reject()
    for prefix, encoding in ((b'\xef\xbb\xbf', 'utf-8-sig'), (b'\xff\xfe', 'utf-16-le'),
                             (b'\xfe\xff', 'utf-16-be')):
        if raw.startswith(prefix):
            break
    else:
        encoding = 'utf-8'
        try:
            raw.decode('utf-8')
        except UnicodeDecodeError:
            encoding = 'cp932'
    try:
        reader = KagScenario()
        doc = reader._parse_scenario(raw, {'variant': 'kag-text-v1', 'encoding': encoding},
                                     require_display=True)
        text = doc.state.text
        if not doc.units or re.search(r'[\x7f-\x9f\ue000-\uf8ff]', text):
            _reject()
        if encoding == 'cp932' and (not re.search(r'[ぁ-ゖァ-ヺ一-龠]', text) or text.encode(encoding) != raw):
            _reject()
    except (FormatError, UnicodeError) as error:
        raise GameAssetError('protected', 'Marked XP3 script is not supported plain KAG') from error


def check_plain_member(name, raw):
    """Return decoded pixels charged against the transaction budget."""
    check_plain_size(name, len(raw))
    if name.casefold().endswith('.ks'):
        _scenario(raw)
        return 0
    if name.casefold().endswith('.png'):
        width, height, _, _, tail = parse_png_chunks(raw)
        if tail or width * height > 4 * 1024**2:
            _reject()
        decode_png_rgba(raw)
        return width * height
    native = tlg5.decode(raw, additive=raw.startswith(tlg5.WRAPPED) and raw.endswith(tlg5.ADDALPHA))
    return native.width * native.height
