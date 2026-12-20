"""Owned complete-batch archive policy, streamed source/replacement integrity."""
from io import BytesIO
from random import Random
import pytest

from plugins.vn_nknoevl import archive as legacy
from plugins.vn_nknoevl_extra.spooled_archive import NKSpooledArchive, CONFIG
from scriptneko.sdk import GameAssetError
from tests.test_rewrite_nknoevl import fixture


def test_large_batch_uses_spool_and_legacy_budget_stays_independent(monkeypatch):
    raw = fixture([('a.bin',b'first'),('b.bin',b'second')])
    bodies = [Random(73).randbytes(2048),Random(91).randbytes(2048)]
    monkeypatch.setattr(legacy,'MAX_PREPARED',3000)
    old = legacy.NKArchiveCodec()
    with pytest.raises(GameAssetError) as error:
        old.rebuild(BytesIO(raw),old.inspect(BytesIO(raw),legacy.CONFIG),
                    {f'member-{i:06d}':BytesIO(body) for i,body in enumerate(bodies)},BytesIO(),legacy.CONFIG)
    assert error.value.code == 'limit'
    codec = NKSpooledArchive()
    index = codec.inspect(BytesIO(raw),CONFIG)
    output = BytesIO()
    codec.rebuild(BytesIO(raw),index,{m.key:BytesIO(body) for m,body in zip(index.members,bodies)},output,CONFIG)
    assert output.getvalue().startswith(raw)
    fresh = codec.inspect(BytesIO(output.getvalue()),CONFIG)
    for member,expected in zip(fresh.members,bodies):
        result = BytesIO()
        codec.read_member(BytesIO(output.getvalue()),fresh,member.key,result,CONFIG)
        assert result.getvalue() == expected
    assert legacy.MAX_PREPARED == 3000


def test_noop_exact_and_spool_budget_rejects_before_native_write():
    raw, codec = fixture(), NKSpooledArchive()
    index = codec.inspect(BytesIO(raw),CONFIG)
    output = BytesIO()
    codec.rebuild(BytesIO(raw),index,{},output,CONFIG)
    assert output.getvalue() == raw
    codec.max_spooled = 64
    output = BytesIO()
    with pytest.raises(GameAssetError) as error:
        codec.rebuild(BytesIO(raw),index,{index.members[0].key:BytesIO(Random(73).randbytes(2048))},output,CONFIG)
    assert error.value.code == 'limit' and output.getvalue() == b''
    with pytest.raises(GameAssetError):
        codec.validate_config(legacy.CONFIG)


def test_payload_only_source_mutation_is_detected_by_full_copy_hash():
    raw, codec = fixture(), NKSpooledArchive()
    source = BytesIO(raw)
    index = codec.inspect(source,CONFIG)
    offset = index.members[0].state.offset
    class MutatingOutput(BytesIO):
        changed = False
        def write(self,value):
            if value and not self.changed:
                self.changed = True
                source.getbuffer()[offset] ^= 1
            return super().write(value)
    with pytest.raises(GameAssetError) as error:
        codec.rebuild(source,index,{index.members[0].key:BytesIO(b'new native payload')},MutatingOutput(),CONFIG)
    assert error.value.code == 'conflict'


def test_source_alias_and_cancelled_operations_refuse_without_native_output():
    raw, codec = fixture(), NKSpooledArchive()
    source = BytesIO(raw)
    index = codec.inspect(source,CONFIG)
    output = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild(source,index,{index.members[0].key:source},output,CONFIG)
    assert output.getvalue() == b''
    class Stop:
        def check(self):
            raise GameAssetError('cancelled','Owned cancelled operation')
    codec.cancellation = Stop()
    with pytest.raises(GameAssetError) as error:
        codec.rebuild(source,index,{},output,CONFIG)
    assert error.value.code == 'cancelled' and output.getvalue() == b''
