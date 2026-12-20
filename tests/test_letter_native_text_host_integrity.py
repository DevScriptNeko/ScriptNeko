# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from io import BytesIO
import pytest
from plugins.vn_unity_container.letter_native_text import LetterNativeText, CONFIG
from plugins.vn_unity_container.letter_xml_dialogue import LetterXmlDialogue, VARIANT
from plugins.vn_unity_container.simple_textasset import decode, encode
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.single_file import SingleFileArchiveCodec
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.formats import FormatRegistry
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GameSource, GameProfile, NativePackageContext
from test_letter_native_text import fixture


@pytest.mark.parametrize('native', [False, True])
def test_host_accepts_unit_edits_and_rejects_changed_branch_or_opaque_fields(tmp_path, native):
    raw = fixture()
    codec = LetterNativeText() if native else LetterXmlDialogue()
    config = CONFIG if native else {'variant': VARIANT}
    archive = SingleFileArchiveCodec('owned:letter-source')
    assets, formats = GameAssetRegistry(), FormatRegistry()
    assets.register_archive_codec(archive)
    formats.register(codec)
    source = GameSource('native.bin', CodecRef(archive.codec_id, archive.version, {'member_name': 'native.bin'}),
        (GameAssetRule('native.bin', 'dialogue', CodecRef(codec.format_id, codec.version, config)),), sha256(raw).hexdigest())
    profile = GameProfile('owned:letter-native-test', '1.0.0', 'Owned', 'Owned', 'Owned', (source,))
    work = create_workspace({'native.bin': BytesIO(raw)}, profile, tmp_path/'work', assets, formats,
        context=NativePackageContext('en','pl'), reserve_bytes=0)
    asset = work.manifest['assets'][0]
    doc = codec.parse(raw, config)
    target = 'QA ' + doc.units[0].source
    edited = codec.render(doc, {doc.units[0].key: target}, config)
    out = export_workspace(work.root, tmp_path/'valid', assets, formats,
        document_replacements={asset['document_path']: edited}, reserve_bytes=0)
    assert codec.parse((out.root/'native.bin').read_bytes(), config).units[0].source == target
    for n, mutation in enumerate((('branch_7','branch_8'), ('localization-key','another-key'))):
        before = decode(edited)
        forged = encode(before, before.text.replace(*mutation))
        with pytest.raises(GameAssetError, match='outside selected literals'):
            export_workspace(work.root, tmp_path/f'forged-{n}', assets, formats,
                document_replacements={asset['document_path']: forged}, reserve_bytes=0)
        assert not (tmp_path/f'forged-{n}').exists()
