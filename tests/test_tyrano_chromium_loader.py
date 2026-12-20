"""Owned inert runtime fixtures; no Electron or game executable is run."""

from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_tyrano_electron import loader_package as module
from plugins.vn_tyrano_electron.jpeg_png import CONFIG
from scriptneko.sdk import GameAssetError, NativePackageContext
from tests.test_rewrite_tyrano_asar import fixture, independent


@pytest.fixture
def owned(monkeypatch):
    loaders = {
        "MAMIYA.exe": b"Owned inert executable bytes",
        "version": b"Owned version",
    }
    monkeypatch.setattr(
        module, "LOADERS", {k: sha256(v).hexdigest() for k, v in loaders.items()}
    )
    bodies = {"owned/a": b"First owned member", "owned/b": b"Second owned member"}
    raw = {"resources/app.asar": bytes(fixture(bodies.items())), **loaders}
    streams = {name: BytesIO(body) for name, body in raw.items()}
    codec = module.QualifiedChromiumLoaderPackage()
    config = dict(CONFIG, archive_file="resources/app.asar")
    context = NativePackageContext("en", "pl")
    return codec, streams, config, context, raw


def test_missing_or_changed_runtime_refused_and_noop_exact(owned):
    codec, streams, cfg, ctx, raw = owned
    with pytest.raises(GameAssetError):
        codec.inspect(
            {"resources/app.asar": streams["resources/app.asar"]}, cfg, context=ctx
        )
    index = codec.inspect(streams, cfg, context=ctx)
    outputs = {name: BytesIO() for name in streams}
    codec.rebuild(streams, index, {}, outputs, cfg, context=ctx)
    assert {name: out.getvalue() for name, out in outputs.items()} == raw
    streams["MAMIYA.exe"].seek(0)
    streams["MAMIYA.exe"].write(b"!")
    with pytest.raises(GameAssetError):
        codec.inspect(streams, cfg, context=ctx)


def test_batch_order_callback_and_forged_index_guards(owned):
    codec, streams, cfg, ctx, _ = owned
    index = codec.inspect(streams, cfg, context=ctx)
    keys = tuple(member.key for member in reversed(index.members))
    seen = []

    @contextmanager
    def opened(key):
        seen.append(key)
        yield BytesIO()

    codec.read_members(streams, index, keys, opened, cfg, context=ctx)
    assert tuple(seen) == keys
    with pytest.raises(GameAssetError):
        codec.read_member(
            streams,
            replace(index, codec_id="owned:foreign"),
            keys[0],
            BytesIO(),
            cfg,
            context=ctx,
        )

    @contextmanager
    def mutating(key):
        yield BytesIO()
        streams["version"].seek(0)
        streams["version"].write(b"!")

    with pytest.raises(GameAssetError):
        codec.read_members(streams, index, keys, mutating, cfg, context=ctx)


def test_native_rebuild_keeps_runtime_and_opaque_members(owned):
    codec, streams, cfg, ctx, raw = owned
    index = codec.inspect(streams, cfg, context=ctx)
    outputs = {name: BytesIO() for name in streams}
    first = index.members[0]
    codec.rebuild(
        streams,
        index,
        {first.key: BytesIO(b"Owned changed literal payload")},
        outputs,
        cfg,
        context=ctx,
    )
    bodies, _ = independent(outputs["resources/app.asar"].getvalue())
    assert bodies[first.name] == b"Owned changed literal payload"
    assert bodies[index.members[1].name] == b"Second owned member"
    assert all(outputs[name].getvalue() == raw[name] for name in module.LOADERS)
