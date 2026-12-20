# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import pytest
from plugins.vn_unity_container.letter_graphics_package import LetterGraphicsPackage,VARIANT
from scriptneko.sdk import GameAssetError,NativePackageContext

CONFIG={'variant':VARIANT}
CONTEXT=NativePackageContext('en','pl')


def test_unknown_loader_is_rejected_before_any_image_source_is_interpreted():
    codec=LetterGraphicsPackage()
    class UnreadableImage(BytesIO):
        def read(self,*args):raise AssertionError('Image bytes were read before loader qualification')
    sources={name:UnreadableImage(b'owned synthetic image source') for name in codec.required}
    for name,_ in codec.readonly:sources[name]=BytesIO(b'owned unknown loader')
    with pytest.raises(GameAssetError,match='fingerprint'):
        codec.inspect(sources,CONFIG,context=CONTEXT)


def test_incomplete_graph_alias_and_foreign_context_are_refused():
    codec=LetterGraphicsPackage()
    sources={name:BytesIO(b'owned synthetic source') for name in codec.required}
    first=next(iter(sources))
    incomplete=dict(sources);incomplete.pop(first)
    with pytest.raises(GameAssetError,match='closure'):
        codec.inspect(incomplete,CONFIG,context=CONTEXT)
    with pytest.raises(GameAssetError,match='context'):
        codec.inspect(sources,CONFIG,context=None)
    shared=BytesIO(b'owned alias')
    with pytest.raises(GameAssetError,match='share'):
        codec.inspect({name:shared for name in sources},CONFIG,context=CONTEXT)
