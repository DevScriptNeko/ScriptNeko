"""Synthetic STCM controls and real SDK rejection of opaque native changes."""
from hashlib import sha256
from io import BytesIO
from struct import pack

import pytest

from hakuoki_owned_fixture import fixture
from plugins.vn_hakuoki_fixed_controls.dialogue import FixedControlDialogue, VARIANT
from scriptneko.formats import FormatRegistry, FormatError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile,
                           GameSource, NativePackageContext, SingleFileArchiveCodec)


def test_fixed_controls_preserve_plain_prose_and_do_not_invent_actor_names():
    codec, config = FixedControlDialogue(), {'variant': VARIANT}
    raw = fixture()
    document = codec.parse(raw, config)
    assert [u.source for u in document.units] == ['Owned words', 'n', 'Words', 'text']
    assert all(u.speaker is None for u in document.units)
    assert codec.render(document, {}, config) == raw
    changed = codec.render(document, {u.key: 'Changed' for u in document.units}, config)
    assert [u.source for u in codec.parse(changed, config).units] == ['Changed'] * 4
    for value in ('#IT injected', '@ command', '#Unknown[1]', r'Owned\nline'):
        with pytest.raises(FormatError):
            codec.render(document, {document.units[0].key: value}, config)


def test_host_reconstructs_original_instead_of_accepting_forged_native_envelopes(tmp_path):
    raw, codec, config = fixture(), FixedControlDialogue(), {'variant': VARIANT}
    assets = GameAssetRegistry()
    assets.register_archive_codec(SingleFileArchiveCodec('owned:stcm'))
    formats = FormatRegistry()
    formats.register(codec)
    profile = GameProfile('owned:stcm', '1.0.0', 'Owned', 'Owned', 'Owned', (
        GameSource('owned.stcm', CodecRef('owned:stcm', '1.0.0', {'member_name': 'owned.stcm'}),
                   (GameAssetRule('owned.stcm', 'dialogue', CodecRef(codec.format_id, codec.version, config)),),
                   sha256(raw).hexdigest()),))
    workspace = create_workspace({'owned.stcm': BytesIO(raw)}, profile, tmp_path/'work',
        assets, formats, context=NativePackageContext('en', 'pl'), import_kinds=['dialogue'], reserve_bytes=0)
    path = workspace.manifest['assets'][0]['document_path']
    document = codec.parse(raw, config)
    changed = codec.render(document, {u.key: 'Changed' for u in document.units}, config)
    result = export_workspace(workspace.root, tmp_path/'valid', assets, formats,
        document_replacements={path: changed}, reserve_bytes=0)
    assert (result.root/'owned.stcm').read_bytes() == changed
    forged = (changed+b'OWNED OPAQUE TRAILER', changed[:40]+pack('<I', 7)+changed[44:],
              changed.replace(b'Owned Actor', b'Wrong Actor'))
    for number, bad in enumerate(forged):
        assert [(u.key, u.source, u.speaker) for u in codec.parse(bad, config).units] == [
            (u.key, u.source, u.speaker) for u in codec.parse(changed, config).units]
        destination = tmp_path/f'refused-{number}'
        with pytest.raises(GameAssetError) as error:
            export_workspace(workspace.root, destination, assets, formats,
                document_replacements={path: bad}, reserve_bytes=0)
        assert error.value.code == 'document_integrity'
        assert not destination.exists()
