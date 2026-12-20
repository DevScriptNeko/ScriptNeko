# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from contextlib import contextmanager
from hashlib import sha256
from struct import pack
import pytest
from scriptneko.sdk import NativePackageContext, GameAssetError, decode_png_rgba, encode_rgba_png
from plugins.vn_unity_container.corpse_factory_native_package import CorpseFactoryNativePackage, TextBinding, VARIANT
from plugins.vn_unity_container.corpse_factory_rgba import CorpseFactoryRgbaImage, UNITY
from plugins.vn_unity_container.corpse_factory_literals import CorpseFactoryLiterals
from plugins.vn_unity_container.corpse_factory_ui import CorpseFactoryUi
from plugins.vn_unity_container.serialized import SerializedArchiveCodec
from tests.test_corpse_factory_rgba import OwnedGraphics
from tests.test_corpse_factory_literals import script, command
from tests.test_rewrite_unity_serialized import texture, fixture as serialized


class OwnedNative(CorpseFactoryNativePackage):
    def __init__(self):
        self.graphics = OwnedGraphics()
        self.serialized = SerializedArchiveCodec()
        self.required = self.graphics.required
        self.primary = 'owned.assets'

    def texts(self, sources, graphics):
        native = graphics.state.children[0].state.asset_index
        result = []
        for m in native.members:
            if m.state.class_id != 114:
                continue
            at = native.state.data_offset + m.state.relative_offset
            raw = self.serialized.read(sources[self.primary], at, m.size)
            CorpseFactoryLiterals().parse(raw, {'variant': CorpseFactoryLiterals.variant})
            result.append(TextBinding('script:' + str(m.state.path_id), m.key, at, m.size, sha256(raw).digest(), b''))
        return tuple(result)


def test_mixed_dialogue_graphic_export_order_writeonly_and_fresh_native():
    image = texture(native_format=10, width=4, height=4,
                    pixels=pack('<HHI', 0xf800, 0x07e0, 0), unity_version=UNITY) + bytes(16)
    text = script(command('PrintText', 'Owned <b>words</b>.', actor='HERO'))
    source, _, start = serialized([(1, 28, image), (2, 114, text), (3, 49, b'owned opaque')],
                                  version=22, unity_version=UNITY)
    sources = {'owned.assets': BytesIO(source), 'owned.player': BytesIO(b'owned player')}
    codec = OwnedNative(); config = {'variant': VARIANT}; context = NativePackageContext('en', 'pl')
    index = codec.inspect(sources, config, context=context)
    picture = next(m for m in index.members if m.state.kind == 'image')
    dialogue = next(m for m in index.members if m.state.kind == 'text')
    seen, captured = [], {}
    @contextmanager
    def output(key):
        seen.append(key); sink = BytesIO(); yield sink; captured[key] = sink.getvalue()
    codec.read_members(sources, index, (dialogue.key, picture.key), output, config, context=context)
    assert seen == [dialogue.key, picture.key]
    fmt = CorpseFactoryLiterals(); doc = fmt.parse(captured[dialogue.key], {'variant': fmt.variant})
    changed_text = fmt.render(doc, {doc.units[1].key: 'translated owned words'}, {'variant': fmt.variant})
    art = CorpseFactoryRgbaImage(); document = art.decode(captured[picture.key], art.image_config())
    desired = bytes((31, 79, 137, 193)) * 16; frame = document.frames[0]
    changed_image = art.encode(document, {frame.frame_id: encode_rgba_png(4, 4, desired)}, art.image_config())
    class WriteOnly:
        def __init__(self): self.inner = BytesIO()
        def write(self, value): return self.inner.write(value)
        def seek(self, *args): return self.inner.seek(*args)
        def tell(self): return self.inner.tell()
        def truncate(self, *args): return self.inner.truncate(*args)
    sinks = {n: WriteOnly() for n in sources}
    codec.rebuild(sources, index, {dialogue.key: BytesIO(changed_text), picture.key: BytesIO(changed_image)}, sinks, config, context=context)
    built = {n: BytesIO(v.inner.getvalue()) for n, v in sinks.items()}
    assert built['owned.assets'].getvalue()[start:len(source)] == source[start:]
    assert built['owned.player'].getvalue() == b'owned player'
    fresh = codec.inspect(built, config, context=context); seen.clear(); captured.clear()
    codec.read_members(built, fresh, (picture.key, dialogue.key), output, config, context=context)
    assert seen == [picture.key, dialogue.key]
    assert captured[dialogue.key] == changed_text
    assert decode_png_rgba(art.decode(captured[picture.key], art.image_config()).frames[0].png)[2] == desired
    bad = changed_text.replace(b'HERO', b'EVIL')
    outputs = {n: BytesIO() for n in sources}
    with pytest.raises(GameAssetError):
        codec.rebuild(sources, index, {dialogue.key: BytesIO(bad)}, outputs, config, context=context)
    assert all(not f.getvalue() for f in outputs.values())
