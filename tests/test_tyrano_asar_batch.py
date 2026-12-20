"""Owned ASAR ordered batches freeze selections and retain fresh source guards."""

from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO

import pytest

from plugins.vn_tyrano_electron.archive import AsarArchiveCodec
from tests.test_rewrite_tyrano_asar import fixture, CONFIG, Bounded
from scriptneko.sdk import Cancellation, GameAssetError, PluginError


def owned(codec=None, count=3):
    codec = codec or AsarArchiveCodec()
    bodies = [(f"owned/{n}", f"Owned value {n}".encode()) for n in range(count)]
    source = Bounded(bytes(fixture(bodies)))
    return codec, source, codec.inspect(source, CONFIG), bodies


def test_all_members_use_two_full_public_index_checks_and_ordered_non_nested_outputs():
    class Counted(AsarArchiveCodec):
        checks = 0

        def checked(self, *args, **kwargs):
            self.checks += 1
            return super().checked(*args, **kwargs)

    codec, source, index, bodies = owned(Counted(), 120)
    keys = tuple(member.key for member in reversed(index.members))
    seen = []
    values = {}
    active = []

    @contextmanager
    def opened(key):
        assert not active
        active.append(key)
        seen.append(key)
        output = BytesIO()
        yield output
        values[key] = output.getvalue()
        active.clear()

    codec.read_members(source, index, keys, opened, CONFIG)
    assert tuple(seen) == keys and codec.checks == 2
    assert values == {member.key: dict(bodies)[member.name] for member in index.members}


@pytest.mark.parametrize("when", ["open", "close"])
def test_complete_literal_header_changes_are_rejected_at_callback_boundaries(when):
    codec, source, index, _ = owned()
    key = index.members[0].key

    def change():
        raw = source.getvalue()
        at = raw.index(b'"offset": "0"') + 11
        source.seek(at)
        source.write(b"1")

    @contextmanager
    def opened(_key):
        if when == "open":
            change()
        yield BytesIO()
        if when == "close":
            change()

    with pytest.raises(GameAssetError):
        codec.read_members(source, index, (key,), opened, CONFIG)


def test_public_index_cannot_redirect_captured_member_bytes():
    codec, source, index, bodies = owned()
    outputs = {}
    keys = [m.key for m in index.members]

    @contextmanager
    def opened(key):
        if key == keys[0]:
            victim = index.members[-1]
            object.__setattr__(
                victim,
                "state",
                replace(victim.state, offset=index.members[0].state.offset),
            )
        output = BytesIO()
        yield output
        outputs[key] = output.getvalue()

    with pytest.raises(GameAssetError):
        codec.read_members(source, index, keys, opened, CONFIG)
    assert outputs[index.members[-1].key] == bodies[-1][1]


def test_mutable_requested_sequence_is_frozen_and_duplicates_unknown_keys_refused():
    codec, source, index, _ = owned()
    keys = [m.key for m in index.members]
    expected = tuple(keys)
    seen = []

    @contextmanager
    def opened(key):
        seen.append(key)
        keys[:] = []
        yield BytesIO()

    codec.read_members(source, index, keys, opened, CONFIG)
    assert tuple(seen) == expected
    for bad in [(expected[0], expected[0]), ("member-999999",), [True]]:
        with pytest.raises(GameAssetError):
            codec.read_members(source, index, bad, opened, CONFIG)


def test_callback_cancellation_and_reentrancy_release_the_operation_guard():
    stop = [False]
    codec, source, index, _ = owned(AsarArchiveCodec(Cancellation(lambda: stop[0])))
    keys = tuple(m.key for m in index.members)

    @contextmanager
    def cancelled(_key):
        yield BytesIO()
        stop[0] = True

    with pytest.raises(PluginError):
        codec.read_members(source, index, keys, cancelled, CONFIG)
    stop[0] = False

    @contextmanager
    def nested(_key):
        codec.read_members(source, index, (), nested, CONFIG)
        yield BytesIO()

    with pytest.raises(GameAssetError):
        codec.read_members(source, index, keys, nested, CONFIG)

    @contextmanager
    def valid(_key):
        yield BytesIO()

    codec.read_members(source, index, keys, valid, CONFIG)


def test_batch_output_cannot_alias_source():
    codec, source, index, _ = owned()

    @contextmanager
    def opened(_key):
        yield source

    with pytest.raises(GameAssetError):
        codec.read_members(source, index, (index.members[0].key,), opened, CONFIG)
