# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import pytest
from plugins.vn_nosleep_msgpack.somnium2_mixed import Somnium2MixedPackage, Somnium2MixedText, VARIANT, CONFIG
from plugins.vn_nosleep_msgpack.somnium2 import ASSETS, CODE
from plugins.vn_nosleep_msgpack.projection_cache import PrimitiveProjectionCache, LIMIT
from scriptneko.sdk import GameAssetError, NativePackageContext
from tests.test_somnium2_native_links import sample, packed


class Reads(BytesIO):
    calls = 0
    def read(self, count=-1):
        self.calls += 1
        return super().read(count)


def fixture(language='en'):
    prefix = ASSETS + 'Text/' + language + '/'
    return {prefix + 'Scene': Reads(packed({'001_001': 'Owned first'})),
            prefix + 'Other': Reads(packed({'001_002': 'Owned second'})),
            CODE + 'Scene.code': Reads(sample())}


def counted(codec):
    original = codec.format.base.parse
    calls = []
    def parse(*args):
        calls.append(None)
        return original(*args)
    codec.format.base.parse = parse
    return calls


def test_repeated_reads_hash_every_source_but_parse_maps_once():
    codec = Somnium2MixedPackage()
    calls = counted(codec)
    sources = fixture()
    config = dict(variant=VARIANT, language='en')
    context = NativePackageContext('en', 'pl')
    index = codec.inspect(sources, config, context=context)
    assert len(calls) == 2
    reads = {name: source.calls for name, source in sources.items()}
    for _ in range(5):
        out = BytesIO()
        codec.read_member(sources, index, index.members[0].key, out, config, context=context)
        assert Somnium2MixedText().parse(out.getvalue(), CONFIG).units
    assert len(calls) == 2
    assert all(source.calls >= reads[name] + 5 for name, source in sources.items())
    assert 0 < codec._projection_cache.held_bytes <= LIMIT
    def primitive(value):
        assert type(value) in (tuple, str, bytes, int, bool, type(None))
        if type(value) is tuple:
            for child in value:
                primitive(child)
    primitive(codec._projection_cache._entry)


def test_changed_text_or_native_code_invalidates_the_cache_and_guards():
    codec = Somnium2MixedPackage()
    calls = counted(codec)
    sources = fixture()
    config = dict(variant=VARIANT, language='en')
    context = NativePackageContext('en', 'pl')
    original = codec.inspect(sources, config, context=context)
    key = ASSETS + 'Text/en/Scene'
    sources[key] = Reads(packed({'001_001': 'Owned changed'}))
    changed = codec.inspect(sources, config, context=context)
    assert len(calls) == 4
    with pytest.raises(GameAssetError):
        codec.read_member(sources, original, original.members[0].key, BytesIO(), config, context=context)
    sources[CODE + 'Scene.code'] = Reads(sample(actor='Bo'))
    fresh = codec.inspect(sources, config, context=context)
    assert len(calls) == 6
    member = next(m for m in fresh.members if m.name == 'Scene')
    out = BytesIO()
    codec.read_member(sources, fresh, member.key, out, config, context=context)
    assert Somnium2MixedText().parse(out.getvalue(), CONFIG).units[0].speaker == 'Bo'
    sources[CODE + 'Scene.code'] = Reads(sample(version=47))
    with pytest.raises(GameAssetError):
        codec.inspect(sources, config, context=context)


def test_returned_indices_and_bindings_cannot_poison_cached_projections():
    codec = Somnium2MixedPackage()
    calls = counted(codec)
    sources = fixture()
    cfg, context = dict(variant=VARIANT, language='en'), NativePackageContext('en', 'pl')
    index = codec.inspect(sources, cfg, context=context)
    member = index.members[0]
    name, physical = member.name, member.state.source
    object.__setattr__(member.state, 'source', 'forged-source')
    object.__setattr__(member, 'name', 'forged-name')
    fresh = codec.inspect(sources, cfg, context=context)
    assert len(calls) == 2
    assert fresh is not index and fresh.members[0] is not member
    assert fresh.members[0].state is not member.state
    assert (fresh.members[0].name, fresh.members[0].state.source) == (name, physical)
    with pytest.raises(GameAssetError):
        codec.read_member(sources, index, index.members[0].key, BytesIO(), cfg, context=context)


def test_config_context_and_budget_misses_preserve_native_format_validation():
    codec = Somnium2MixedPackage()
    calls = counted(codec)
    cfg = dict(variant=VARIANT, language='en')
    sources = fixture()
    codec.inspect(sources, cfg, context=NativePackageContext('en', 'pl'))
    codec.inspect(sources, cfg, context=NativePackageContext('en', 'de'))
    assert len(calls) == 4
    codec.inspect(fixture('ja'), dict(variant=VARIANT, language='ja'), context=NativePackageContext('ja', 'pl'))
    assert len(calls) == 6
    with pytest.raises(GameAssetError):
        codec.inspect(sources, dict(cfg, variant='wrong'), context=NativePackageContext('en', 'pl'))
    forged = NativePackageContext('en', 'pl')
    object.__setattr__(forged, 'target_locale', 'INVALID_LOCALE')
    with pytest.raises(GameAssetError):
        codec.inspect(sources, cfg, context=forged)
    codec._projection_cache = PrimitiveProjectionCache(0)
    codec.inspect(sources, cfg, context=NativePackageContext('en', 'pl'))
    codec.inspect(sources, cfg, context=NativePackageContext('en', 'pl'))
    assert len(calls) == 10 and codec._projection_cache.held_bytes == 0
    malformed = fixture()
    malformed[ASSETS + 'Text/en/Scene'] = Reads(b'not-a-native-map')
    with pytest.raises(GameAssetError):
        codec.inspect(malformed, cfg, context=NativePackageContext('en', 'pl'))


def test_cache_rejects_mutable_objects_and_accounts_names_and_containers():
    cache = PrimitiveProjectionCache(2048)
    assert cache.put(('key',), (('member', 'scene', 'native-name', b'payload'),))
    assert 0 < cache.held_bytes <= 2048
    assert not cache.put(('other',), (('member', []),))
    assert cache.get(('key',)) is None and cache.held_bytes == 0
    assert not cache.put(('key',), (('name' * 1000, b'x'),))
    assert cache.held_bytes == 0
