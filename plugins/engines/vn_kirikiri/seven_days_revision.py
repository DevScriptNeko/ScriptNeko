# SPDX-License-Identifier: GPL-3.0-only
"""Strict replay of one language's Seven Days edits against the complete original."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec, decode_png_rgba, encode_rgba_png

from .archive import CHAIN_VARIANT, SEVEN_REVISIONS, _aliases, _empty_output, _fail, _size
from .locale_xp3 import _Stock
from .scenario import KagScenario
from .seven_days_japanese_ruby_context import SevenDaysJapaneseRubyContextExactAnchors
from .seven_days_jpeg import SevenDaysJpeg, header
from .seven_days_messages import ROUTES
from .seven_days_layer_codec import SevenDaysLayers, CONFIG as LAYERS
from .seven_days_layer_rgba import scan as scan_layers
from .seven_days_speaker_captions import SevenDaysSpeakerCaptions
from .seven_days_violet_guard import SevenDaysVoicedGameplayLines
from .seven_days_window_ui import SevenDaysWindowUi
from .tlg5 import Tlg5Rgba
from .wee3_revision import _Span, verified_png


SIZE = 1_256_727_277
POINTER = 23
SHA256 = '743027e7084e2ad402a03f9b5bdbb35377a6a36af0c443191b73f28f137a4f75'
SIGNATURE = 'bf19ed646bd3994b898e20c89f309d187677c7771d4fe91d26d63067fc156a81'
MAX_SIZE = SIZE + 192 * 1024**2
STOCK_CONFIG = {'variant': CHAIN_VARIANT}
_LANGUAGES = dict(zip(SEVEN_REVISIONS, ('en', 'ja'), strict=True))


def _require(ok):
    if not ok:
        _fail('variant', 'Expected a Seven Days export retaining its full original and selected text branch')


def _limit(name):
    if name.endswith(('.png', '.tlg', '.psd', '.psb', '.jpg')):
        return 32 * 1024**2
    if name.endswith(('.ks', '.tjs')):
        return 4 * 1024**2
    return 0


def _text(ordinal, language):
    # These are physical ordinals within the complete, digest-pinned original.
    if surface := ROUTES.get((ordinal, language)):
        return KagScenario(), {'variant': 'seven-days-stock-ui-v1', 'dialect': surface}
    if 3165 <= ordinal <= 3203 and ordinal != 3194:
        parser = SevenDaysVoicedGameplayLines() if language == 'en' else SevenDaysJapaneseRubyContextExactAnchors()
        return parser, parser.marks_config
    if language == 'en':
        if ordinal == 2295:
            return SevenDaysSpeakerCaptions(), {'variant': 'speaker-captions'}
        if ordinal == 2321:
            return SevenDaysWindowUi(), {'variant': 'history-close-hint'}
    field = {2292: 'choice', 2319: 'bookmark', 2321: 'history', 2330: 'options'}.get(ordinal)
    _require(field)
    return KagScenario(), {'variant': 'seven-days-stock-ui-v1', 'dialect': language + '-' + field}


def _verify_text(provider, config, before, raw):
    try:
        base = provider.parse(before, config)
        edited = provider.parse(raw, config)
        _require([(u.key, u.speaker, u.gender) for u in base.units] ==
                 [(u.key, u.speaker, u.gender) for u in edited.units])
        edits = {b.key: e.source for b, e in zip(base.units, edited.units, strict=True) if b.source != e.source}
        _require(edits and provider.render(base, edits, config) == raw)
    except FormatError as error:
        raise GameAssetError('document_integrity', 'Invalid text edits for this Seven Days language') from error


def _restored_planes(image, direct, edited):
    """Prove that a restored pixel left only the writer's raw channel encoding.

    Replaying just the net pixel edits preserves the compression of an unchanged
    plane. Touch one pixel in each formerly compressed plane now stored raw,
    undo it and still require an exact native match, including non-pixel bytes.
    """
    base = image.decode(direct, LAYERS)
    _require(base.frames == edited.frames)
    left = scan_layers(direct)[0]
    right = scan_layers(edited.raw)[0]
    _require(len(left) == len(right) == len(base.frames))
    touch, undo = {}, {}
    for a, b, frame in zip(left, right, base.frames, strict=True):
        _require(a.index == b.index and len(a.channels) == len(b.channels))
        indices = []
        for x, y in zip(a.channels, b.channels, strict=True):
            _require(x.identity == y.identity)
            if direct[x.offset:x.offset+2] != edited.raw[y.offset:y.offset+2]:
                _require(edited.raw[y.offset:y.offset+2] == bytes(2))
                indices.append(3 if y.identity == -1 else y.identity)
        if indices:
            w, h, pixels = decode_png_rgba(frame.png)
            pixel = bytearray(pixels[:4])
            for i in indices:
                pixel[i] ^= 1
            touch[frame.frame_id] = encode_rgba_png(w, h, bytes(pixel) + pixels[4:])
            undo[frame.frame_id] = frame.png
    _require(touch)
    middle = image.decode(image.encode(base, touch, LAYERS), LAYERS)
    _require(image.encode(middle, undo, LAYERS) == edited.raw)


def _check_edit(codec, stock, old, raw, ordinal, language, *, allow_undo=False):
    name = old.name
    _require(0 < len(raw) <= _limit(name))
    before = b''.join(codec._decoded_blocks(stock, old))
    if raw == before:
        _require(allow_undo)
        return
    if name.endswith(('.ks', '.tjs')):
        _verify_text(*_text(ordinal, language), before, raw)
    elif name.endswith('.jpg'):
        # JPEG is lossy. Validate a fresh decode and exact slot geometry,
        # coding mode, orientation and application markers, never re-encode.
        _require(raw.endswith(b'\xff\xd9') and header(raw)[1].count(b'\xff\xd9') == 1)
        _require(SevenDaysJpeg.stock_config(before)['layout_sha256'] ==
                 SevenDaysJpeg.stock_config(raw)['layout_sha256'])
    elif name.endswith(('.psd', '.psb')):
        image = SevenDaysLayers()
        original = image.decode(before, LAYERS)
        edited = image.decode(raw, LAYERS)
        _require(len(original.frames) == len(edited.frames))
        edits = {e.frame_id: e.png for b, e in zip(original.frames, edited.frames, strict=True) if b.png != e.png}
        direct = image.encode(original, edits, LAYERS)
        if direct != raw:
            _restored_planes(image, direct, edited)
    else:
        if name.endswith('.png'):
            _require(len(raw) >= 33 and raw[:24] == before[:24])
            image, config = RasterImageCodec('vn_kirikiri:png'), {'format': 'png'}
        else:
            _require(name.endswith('.tlg'))
            image = Tlg5Rgba()
            config = {'variant': image.variant}
        verified_png(image, config, image.decode(before, config), image.decode(raw, config))


def _records(codec, source, state, stock, base):
    """The writer retains all records in order, appending one raw span per edit."""
    _require(not state.unknown and len(base.records) == len(state.records) and len(base.blocks) == len(state.blocks))
    cursor = SIZE
    pending = {}
    for ordinal, (old, new) in enumerate(zip(base.records, state.records, strict=True)):
        codec._check()
        if old.raw == new.raw:
            continue
        _require(old.name == new.name and old.flags == new.flags == 0
                 and 0 < new.original == new.stored <= _limit(old.name)
                 and tuple(c[0] for c in new.chunks) == tuple(c[0] for c in old.chunks)
                 and all(a[1][20:] == b[1][20:] for a, b in zip(old.chunks, new.chunks) if a[0] == b'info')
                 and len(new.segments) == 1 and new.segments[0].method == 0
                 and new.segments[0].offset == cursor and cursor + new.stored <= state.index_offset)
        raw = b''.join(codec._decoded_blocks(source, new))
        _check_edit(codec, stock, old, raw, ordinal, _LANGUAGES[state.variant])
        pending[f'member-{ordinal:06d}'] = _Span(source, cursor, new.stored, sha256(raw).digest())
        cursor += new.stored
    _require(cursor > SIZE and cursor == state.index_offset)
    for old, new in zip(base.blocks, state.blocks, strict=True):
        _require(new.offset == cursor and new.flag == old.flag and len(new.chunks) == len(old.chunks))
        cursor = new.end
    _require(cursor == state.size)
    return pending


def verify(codec, source, index):
    state = index.state
    _require(SIZE <= state.size <= MAX_SIZE)
    stock = _Stock(source, SIZE, POINTER)
    base = codec.inspect(stock, STOCK_CONFIG)
    _require(base.state.signature.hex() == SIGNATURE)
    digest = sha256()
    for block in codec._blocks(stock, 0, SIZE):
        digest.update(block)
    _require(digest.hexdigest() == SHA256)
    if state.size == SIZE:
        # A complete undo can emit the original. Only the original detector
        # can issue a new stock plan, never the local detector.
        _require(state.signature.hex() == SIGNATURE)
        return stock, base, {}
    return stock, base, _records(codec, source, state, stock, base.state)


class _VerifiedOutput:
    """Check that the stock body emitted during the writer pass still matches."""
    def __init__(self, output):
        self.output = output
        self.digest = sha256()
        self.pos = 0

    def seek(self, pos, whence=0):
        return self.output.seek(pos, whence)

    def tell(self):
        return self.output.tell()

    def write(self, data):
        lo, hi = self.pos, self.pos + len(data)
        _require(lo == self.tell() and hi <= MAX_SIZE)
        if lo < SIZE:
            body = data[:SIZE-lo]
            left, right = max(lo, 11), min(hi, 19)
            if right > left:
                body = body[:left-lo] + POINTER.to_bytes(8, 'little')[left-11:right-11] + body[right-lo:]
            self.digest.update(body)
        self.pos = hi
        return self.output.write(data)


def rebuild(codec, source, index, replacements, output, config):
    """Fold old and new edits into one stock-based export, retaining every other member."""
    proof = codec._checked(source, index, config)
    _empty_output(source, output)
    _require(isinstance(replacements, Mapping))
    stock, base, pending = verify(codec, source, codec._index_from_facts(proof))
    changed = False
    seen = set()
    for key in replacements:
        member = codec._selected_record(proof, key)
        _require(key not in seen)
        seen.add(key)
        stream = replacements[key]
        _require(not _aliases(source, stream) and not _aliases(output, stream))
        size = _size(stream)
        _require(0 < size <= _limit(member.name))
        raw = codec._read(stream, 0, size)
        if raw == b''.join(codec._decoded_blocks(source, member)):
            continue
        _check_edit(codec, stock, base.member(key).state, raw, int(key[7:]),
                    _LANGUAGES[config['variant']], allow_undo=True)
        pending[key] = _Span(stream, 0, size, sha256(raw).digest())
        changed = True
    codec._checked(source, index, config)
    verified = _VerifiedOutput(output)
    if changed:
        # Upper bound on the compressed stock index and its two headers.
        if SIZE + sum(span.size for span in pending.values()) + 1024**2 > MAX_SIZE:
            _fail('limit', 'Revised Seven Days archive would exceed its local import budget')
        codec._rebuild(stock, base, pending, verified, STOCK_CONFIG, MAX_SIZE)
    else:
        codec._rebuild(source, index, {}, verified, config, MAX_SIZE)
    _require(verified.pos >= SIZE and verified.digest.hexdigest() == SHA256)
    codec._checked(source, index, config)
