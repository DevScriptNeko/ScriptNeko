# SPDX-License-Identifier: GPL-3.0-only
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import pytest
from scriptneko.sdk import NativePackageContext, GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.opus_native_package import OpusNativePackage, VARIANT
from plugins.vn_unity_container.opus_graphics_package import VARIANT as GRAPHICS
from plugins.vn_unity_container.opus_rgba import OpusPhysical, OpusRgbaImage, UNITY
from plugins.vn_unity_container.opus_localization import OpusLocalizationEnglish, TABLES, VARIANT as TEXT
from plugins.vn_unity_container.opus_story import split_projection
from plugins.vn_unity_container.simple_textasset import decode, encode
from plugins.vn_unity_container.somnium2_rgba_package import Somnium2RgbaPackage
from plugins.vn_unity_container.texture_package import VARIANT as PHYSICAL
from tests.test_rewrite_unity_serialized import fixture as serialized, texture
from tests.test_opus_story import field, UID

CFG = {'variant': VARIANT}
CONTEXT = NativePackageContext('en', 'pl')


class TinyGraphics(Somnium2RgbaPackage):
    codec_id = 'vn_unity_container:owned-private-opus-graphics'
    def __init__(self):
        self.cancellation = None
        self.groups = ({'kind': 'physical', 'name': 'owned.assets', 'files': ['owned.assets'],
                        'config': {'variant': PHYSICAL, 'unity_version': UNITY,
                                   'asset_file': 'owned.assets', 'resource_files': []}},)
        self.readonly = (('owned.loader', sha256(b'owned loader').hexdigest()),)
        self.children = (OpusPhysical(),)
        self.required = frozenset(('owned.assets', 'owned.loader'))
        self.scene_files = ('owned.assets',)
        self.primary_text_file = 'owned.assets'
    @staticmethod
    def validate_config(config):
        assert dict(config) == {'variant': GRAPHICS}


class Owned(OpusNativePackage):
    def __init__(self):
        from plugins.vn_unity_container.serialized import SerializedArchiveCodec
        self.graphics = TinyGraphics()
        self.serialized = SerializedArchiveCodec()
        self.required = self.graphics.required
        self.primary = self.graphics.primary_text_file


def fixture():
    objects = [(1, 28, texture(unity_version=UNITY) + bytes(16)), (2, 49, b'owned opaque native payload')]
    for i, (table, (identity, fields)) in enumerate(TABLES.items(), 3):
        key = UID if identity == 'uid' else 'OwnedKey' if identity == 'locKey' else 17
        cells = {f: 'Owned <b>literal</b> [nativeValue]' for f in fields}
        cells['Other_JP'] = 'unchanged native locale'
        body = json.dumps([{identity: key, 'fields': cells}], ensure_ascii=False).encode()
        objects.append((i, 49, field(table.encode()) + field(body)))
    raw, _, offset = serialized(objects, version=22, unity_version=UNITY)
    return Owned(), {'owned.assets': BytesIO(raw), 'owned.loader': BytesIO(b'owned loader')}, offset


def member_bytes(codec, sources, index, key):
    output = BytesIO()
    codec.read_member(sources, index, key, output, CFG, context=CONTEXT)
    return output.getvalue()


def test_mixed_batch_order_noop_and_same_asset_text_image_native_export():
    codec, sources, start = fixture()
    original = sources['owned.assets'].getvalue()
    index = codec.inspect(sources, CFG, context=CONTEXT)
    assert len(index.members) == 11
    image_member = next(m for m in index.members if m.state.kind == 'image')
    story = next(m for m in index.members if m.state.key == 'StoryLocalization')
    other = next(m for m in index.members if m.state.key == 'SheetItemsLocalization')
    order = []
    @contextmanager
    def output(key):
        sink = BytesIO()
        yield sink
        order.append(key)
    requested = (story.key, image_member.key, other.key)
    codec.read_members(sources, index, requested, output, CFG, context=CONTEXT)
    assert order == list(requested)
    for malformed in (([],), (story.key, story.key), ['wrong container']):
        with pytest.raises(GameAssetError):
            codec.read_members(sources, index, malformed, output, CFG, context=CONTEXT)
    noop = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {}, noop, CFG, context=CONTEXT)
    assert {n: o.getvalue() for n, o in noop.items()} == {n: s.getvalue() for n, s in sources.items()}
    text_raw = member_bytes(codec, sources, index, story.key)
    formatter = OpusLocalizationEnglish()
    config = {'variant': TEXT, 'table': 'StoryLocalization'}
    document = formatter.parse(text_raw, config)
    text_changed = formatter.render(document, {u.key: u.source + ' changed' for u in document.units}, config)
    image = OpusRgbaImage()
    image_doc = image.decode(member_bytes(codec, sources, index, image_member.key), image.image_config())
    frame = image_doc.frames[0]
    w, h, pixels = decode_png_rgba(frame.png)
    target = bytes((31, 79, 137, 193)) + pixels[4:]
    image_changed = image.encode(image_doc, {frame.frame_id: encode_rgba_png(w, h, target)}, image.image_config())
    class WriteOnly:
        def __init__(self): self.inner = BytesIO()
        def write(self, value): return self.inner.write(value)
        def seek(self, *args): return self.inner.seek(*args)
        def tell(self): return self.inner.tell()
        def truncate(self, *args): return self.inner.truncate(*args)
    outputs = {n: WriteOnly() for n in sources}
    codec.rebuild(sources, index, {story.key: BytesIO(text_changed), image_member.key: BytesIO(image_changed)}, outputs, CFG, context=CONTEXT)
    built = {n: BytesIO(o.inner.getvalue()) for n, o in outputs.items()}
    assert built['owned.loader'].getvalue() == b'owned loader'
    assert built['owned.assets'].getvalue()[start:len(original)] == original[start:]
    fresh = codec.inspect(built, CFG, context=CONTEXT)
    assert member_bytes(codec, built, fresh, story.key) == text_changed
    assert member_bytes(codec, built, fresh, other.key) == member_bytes(codec, sources, index, other.key)
    assert decode_png_rgba(image.decode(member_bytes(codec, built, fresh, image_member.key), image.image_config()).frames[0].png)[2] == target


def test_other_locale_actor_controls_and_source_context_cannot_be_replaced():
    codec, sources, _ = fixture()
    index = codec.inspect(sources, CFG, context=CONTEXT)
    story = next(m for m in index.members if m.state.key == 'StoryLocalization')
    raw = member_bytes(codec, sources, index, story.key)
    envelope, body, _ = split_projection(raw)
    native = decode(body, max_script=4 * 1024**2)
    changed = envelope + encode(native, native.text.replace('unchanged native locale', 'not allowed'), max_script=4 * 1024**2)
    outputs = {n: BytesIO() for n in sources}
    with pytest.raises(GameAssetError):
        codec.rebuild(sources, index, {story.key: BytesIO(changed)}, outputs, CFG, context=CONTEXT)
    assert all(not o.getvalue() for o in outputs.values())
    with pytest.raises(GameAssetError):
        codec.inspect(sources, CFG, context=NativePackageContext('ja', 'pl'))
