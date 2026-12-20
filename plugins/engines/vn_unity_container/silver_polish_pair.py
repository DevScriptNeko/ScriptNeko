# SPDX-License-Identifier: GPL-3.0-only
"""Exact Silver Case MaruGo authoring projection with one fixed native label."""

from hashlib import sha256
from io import BytesIO
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, encode_rgba_png, decode_png_rgba, native_context_to_dict

from .archive import _aliases, _size, _write
from .freeze import mapping, configuration
from .grasshopper_native import GrasshopperSerialized, V15_VARIANT
from .silver_case_ui_text import CONFIG as UI_CONFIG, SilverCaseUiText


ID = "vn_unity_container:silver-polish-ui-font-pair"
IMAGE_ID = "vn_unity_container:silver-polish-author-atlas"
CONFIG = {"variant": "silver-windows-541p4-font2021-fixed-label-v1"}
NATIVE = {"variant": V15_VARIANT, "unity_version": "5.4.1p4"}
ROOT = "TheSilverCase_Data/"
ASSET, STREAM, LEVEL = (ROOT + leaf for leaf in ("resources.assets", "resources.assets.resS", "level1"))
ASSET_SIZE, STREAM_SIZE, LEVEL_SIZE = 1669901012, 1863299632, 100892
PINS = {
    ASSET: "259bba03121c9be5f2a01501edf4bca975533d70602d3d173ea1b8a800f0a875",
    STREAM: "beaacfb9dd305d5c450394431ca11026724b5f103724fa94a306341ecd81aab5",
    LEVEL: "6cfb473fc3923832fd39ff723af5c5d40535fbfb23b595d9f779941d50f714d8",
}
FONT_SHA = "8662fb662a76945bc09b8e753ccaca14e3185fab4b00a83b3f3ea8c0da6f24fd"
NEW_FONT_SHA = "501a14eeee8d9e7a88ba5af8671de6272b29181d89b26ae5fe1b2a3cd1c81477"
NEW_ASSET_SHA = "78a7a0811bded2fe18e1d3d824f701b244122989bd5335a18c0d89d248d84cd8"
ATLAS_SHA = "b8c8700110afac30758f56097af69297b522858da7fadfebffe964933f38f28c"
ATLAS_PIXELS_SHA = "6a3e50cdee91820cf01eed08dc784dc163a11e9479a036141b6d211dd89d1dde"
LEVEL_OUTSIDE_SHA = "13f94c9500eb025bb5f7a351c3b524ce349f7bf39498f901372d3a73f19dbf80"
LEVEL_BODY_SHA = "1620d24243d56e63f37da76cddb8895b3518677638ce3227b6dd3d2b3d244c0e"
FONT_COUNT_AT, LEVEL_AT, LEVEL_END = 48, 95728, 96024
OLD_ATLAS_AT, STREAM_PTR_AT = 388420556, 76
WIDTH, HEIGHT = 1024, 2048
PIXELS = WIDTH * HEIGHT
LABEL, SHEET = "fixed-label", "owned-alpha-sheet"
MISSING = frozenset("ĄĆĘŁŃŚŹŻąćęłńśźż")

# Unicode scalar, half-open native atlas rectangle, native bearings.
# Values are geometry only. No glyph outline or game resource is bundled.
SLOTS = (
    (260, 972, 2, 1017, 92, 0.0, 73.0), (261, 679, 437, 721, 512, 1.0, 57.0),
    (262, 393, 432, 436, 527, 2.0, 90.0), (263, 142, 926, 181, 1005, 3.0, 73.0),
    (280, 951, 558, 989, 647, 4.0, 73.0), (281, 638, 926, 679, 1000, 2.0, 56.0),
    (321, 974, 737, 1012, 814, 5.0, 73.0), (322, 993, 258, 1021, 338, 8.5, 75.0),
    (323, 974, 818, 1014, 912, 2.0, 89.0), (324, 185, 927, 224, 1005, 3.0, 73.0),
    (346, 973, 916, 1013, 1011, 3.0, 90.0), (347, 305, 942, 344, 1020, 3.0, 73.0),
    (377, 50, 920, 92, 1013, 1.0, 89.0), (378, 683, 943, 726, 1018, 0.0, 71.0),
    (379, 96, 920, 138, 1013, 1.0, 89.0), (380, 730, 943, 773, 1018, 0.0, 71.0),
)


def fail(code, message):
    raise GameAssetError(code, message)


def digest(raw):
    return sha256(raw).hexdigest()


def unavailable_alpha(before, after):
    if len(before) != PIXELS or len(after) != PIXELS:
        fail("geometry", "Alpha8 atlas extent differs")
    allowed = bytearray(PIXELS)
    for _, x, y, right, top, _, _ in SLOTS:
        changed = False
        for row in range(y, top):
            start, end = row * WIDTH + x, row * WIDTH + right
            if any(before[start:end]):
                fail("geometry", "A qualified glyph cell is occupied in stock")
            allowed[start:end] = after[start:end]
            changed |= any(after[start:end])
        if not changed:
            fail("geometry", "Provide a nonempty owned shape for every proposed glyph")
    return bytes(allowed)


def validate_alpha(before, after):
    if before == after:
        return
    owned = unavailable_alpha(before, after)
    if after != bytes(a | b for a, b in zip(before, owned, strict=True)):
        fail("geometry", "Atlas contains changes outside the exact glyph cells")


def rgba_preview(alpha):
    rgba = bytearray(b"\xff" * PIXELS * 4)
    # Native Alpha8 rows are bottom-up. Display rows follow image PNG order.
    rgba[3::4] = b"".join(alpha[i:i + WIDTH] for i in range(PIXELS - WIDTH, -1, -WIDTH))
    return encode_rgba_png(WIDTH, HEIGHT, bytes(rgba))


def alpha_from_png(raw):
    w, h, rgba = decode_png_rgba(raw)
    if (w, h) != (WIDTH, HEIGHT):
        fail("geometry", "Keep exact 1024 by 2048 atlas geometry")
    if any(rgba[channel::4] != b"\xff" * PIXELS for channel in range(3)):
        fail("image", "Use white RGB and draw the owned glyphs in the alpha channel")
    alpha = rgba[3::4]
    return b"".join(alpha[i:i + WIDTH] for i in range(PIXELS - WIDTH, -1, -WIDTH))


def build_font(raw):
    if digest(raw) != FONT_SHA or struct.unpack_from("<I", raw, FONT_COUNT_AT) != (323,):
        fail("source", "Exact Font 2021 native object differs")
    start = FONT_COUNT_AT + 4
    old = dict((struct.unpack_from("<i", raw, i)[0], raw[i:i + 44]) for i in range(start, start + 323 * 44, 44))
    additions = {}
    for codepoint, x, y, right, top, left_metric, top_metric in SLOTS:
        w, h = right - x, top - y
        additions[codepoint] = struct.pack("<i9f?3x", codepoint, x / WIDTH, top / HEIGHT, w / WIDTH, -h / HEIGHT,
                                          left_metric, top_metric, float(w), -float(h), 45.0, False)
    assert len(old) == 323 and not set(old) & set(additions)
    rows = old | additions
    output = raw[:FONT_COUNT_AT] + struct.pack("<I", len(rows)) + b"".join(rows[k] for k in sorted(rows)) + raw[start + 323 * 44:]
    if digest(output) != NEW_FONT_SHA:
        fail("verify", "Generated glyph map does not match the qualified native rows")
    return output


class SilverPolishPair:
    codec_id = ID
    version = "1.0.0"
    api_version = 2
    can_write = True

    def __init__(self, cancellation=None):
        self.native = GrasshopperSerialized(cancellation)

    @staticmethod
    def validate_config(config):
        if configuration(config) != CONFIG:
            fail("config", "Select the exact Silver Case Polish font package")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if native_context_to_dict(context) != {"source_locale": "en", "target_locale": "pl"}:
            fail("context", "This exact package requires English to Polish")

    def source_digest(self, stream, count):
        check = sha256()
        for raw in self.native.blocks(stream, 0, count):
            check.update(raw)
        return check.hexdigest()

    def snapshot(self, source, config, context):
        self.validate_context(config, context=context)
        streams = mapping(source, 3)
        if set(streams) != set(PINS):
            fail("sources", "The exact Silver Case files must be paired")
        assets, sidecar, level = (streams[name] for name in (ASSET, STREAM, LEVEL))
        if any(_aliases(a, b) for a, b in ((assets, sidecar), (assets, level), (sidecar, level))):
            fail("sources", "Physical Silver Case files must be independent")
        sizes = _size(assets), _size(sidecar), _size(level)
        modes = ((ASSET_SIZE, STREAM_SIZE, LEVEL_SIZE), (1669916176, STREAM_SIZE + PIXELS, LEVEL_SIZE))
        if sizes not in modes:
            fail("source", "Exact Silver Case source lengths differ")
        font_added = sizes == modes[1]
        asset_pin = self.source_digest(assets, sizes[0])
        if asset_pin != (NEW_ASSET_SHA if font_added else PINS[ASSET]) or self.source_digest(sidecar, STREAM_SIZE) != PINS[STREAM]:
            fail("source", "Stock Silver Case resource prefixes differ")
        original = self.native.read(sidecar, OLD_ATLAS_AT, PIXELS)
        if digest(original) != ATLAS_PIXELS_SHA:
            fail("source", "Original Alpha8 atlas differs")
        current = self.native.read(sidecar, STREAM_SIZE, PIXELS) if font_added else original
        validate_alpha(original, current)
        if font_added and current == original:
            fail("geometry", "A new font object requires its matching new atlas")
        scene = self.native.read(level, 0, LEVEL_SIZE)
        label = scene[LEVEL_AT:LEVEL_END]
        if digest(scene[:LEVEL_AT] + scene[LEVEL_END:]) != LEVEL_OUTSIDE_SHA:
            fail("source", "Unselected level1 bytes differ")
        document = SilverCaseUiText().parse(label, UI_CONFIG)
        if MISSING.intersection(document.units[0].source) and not font_added:
            fail("source", "The edited text requires its paired atlas")
        preview = rgba_preview(current)
        return streams, asset_pin, font_added, original, current, scene, label, preview

    def index_from(self, snapshot):
        _, asset_pin, changed, _, alpha, scene, label, preview = snapshot
        state = (asset_pin, changed, digest(alpha), digest(scene))
        return ArchiveIndex(ID, (ArchiveMember(LABEL, "author-ui/fixed.text", len(label)),
                                 ArchiveMember(SHEET, "font/marugo-alpha.png", len(preview))), state)

    def inspect(self, sources, config, *, context):
        return self.index_from(self.snapshot(sources, config, context))

    def checked(self, sources, index, config, context):
        snap = self.snapshot(sources, config, context)
        fresh = self.index_from(snap)
        if type(index) is not ArchiveIndex or (index.codec_id, index.members, index.state) != (ID, fresh.members, fresh.state):
            fail("index", "Exact coupled font package snapshot changed")
        return snap

    def read_member(self, sources, index, member_key, output, config, *, context):
        snap = self.checked(sources, index, config, context)
        self.project(snap, member_key, output)

    def project(self, snapshot, member_key, output):
        if member_key not in (LABEL, SHEET) or any(_aliases(stream, output) for stream in snapshot[0].values()):
            fail("stream", "Invalid Silver Case projection key or output alias")
        _write(output, snapshot[-2 if member_key == LABEL else -1])

    batch_read_api_version = 1

    def read_members(self, sources, index, keys, open_output, config, *, context):
        snap = self.checked(sources, index, config, context)
        if type(keys) is not tuple or len(keys) > 2 or len(keys) != len(set(keys)):
            fail("stream", "Expected unique Silver Case member keys")
        for key in keys:
            with open_output(key) as output:
                self.project(snap, key, output)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, asset_pin, changed, alpha, _, scene, label, preview = self.checked(sources, index, config, context)
        if changed or asset_pin != PINS[ASSET] or digest(label) != LEVEL_BODY_SHA:
            fail("source", "Start from the original coupled resources and level1")
        pending = mapping(replacements, 2)
        outputs = mapping(outputs, 3)
        values = list(outputs.values())
        inputs = [*streams.values(), *pending.values()]
        if (set(outputs) != set(PINS) or not set(pending) <= {LABEL, SHEET}
                or any(_size(out) or _aliases(out, inp) for out in values for inp in inputs)
                or any(_aliases(a, b) for i, a in enumerate(values) for b in values[i + 1:])):
            fail("stream", "Expected independent complete Silver Case streams")
        if LABEL in pending:
            stream = pending[LABEL]
            if _size(stream) != len(label):
                fail("geometry", "Keep the existing 38-byte UTF-8 label extent")
            new = self.native.read(stream, 0, len(label))
        else:
            new = label
        parser = SilverCaseUiText()
        before = parser.parse(label, UI_CONFIG)
        after = parser.parse(new, UI_CONFIG)
        new_text = after.units[0].source
        if len(new_text.encode("utf8")) != 38 or parser.render(before, {"m_Text": new_text}, UI_CONFIG) != new:
            fail("geometry", "Keep the fixed label prefix, controls, and UTF-8 extent")
        atlas = alpha
        if SHEET in pending:
            png_stream = pending[SHEET]
            count = _size(png_stream)
            if not 1 <= count <= 12 * 1024**2:
                fail("limit", "A prepared PNG exceeds its exact slot limit")
            uploaded = self.native.read(png_stream, 0, count)
            atlas = alpha_from_png(uploaded) if uploaded != preview else alpha
            validate_alpha(alpha, atlas)
        if new != label and atlas == alpha:
            fail("geometry", "The fixed label edit requires its paired owned glyph sheet")
        source = streams[ASSET]
        old = self.native.inspect(source, NATIVE)
        edits = {}
        if atlas != alpha:
            font, texture = (next(m for m in old.members if (m.state.class_id, m.state.path_id) == identity)
                             for identity in ((128, 2021), (28, 228)))
            start = old.state.data_offset
            font_raw = self.native.read(source, start + font.state.relative_offset, font.size)
            texture_raw = self.native.read(source, start + texture.state.relative_offset, texture.size)
            if digest(texture_raw) != ATLAS_SHA:
                fail("source", "Exact Texture2D 228 stream record differs")
            texture_bytes = bytearray(texture_raw)
            struct.pack_into("<I", texture_bytes, STREAM_PTR_AT, STREAM_SIZE)
            edits = {font.key: BytesIO(build_font(font_raw)), texture.key: BytesIO(texture_bytes)}
        self.native.rebuild(source, old, edits, outputs[ASSET], NATIVE)
        for raw in self.native.blocks(streams[STREAM], 0, STREAM_SIZE):
            _write(outputs[STREAM], raw)
        if atlas != alpha:
            _write(outputs[STREAM], atlas)
        _write(outputs[LEVEL], scene[:LEVEL_AT] + new + scene[LEVEL_END:])
