# SPDX-License-Identifier: GPL-3.0-only
"""A character label table changes the projection of all its related documents."""
from dataclasses import replace
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri.kunado_display_tables import DisplayTable
from plugins.vn_kirikiri.kunado_named_display import (
    LinkedNativeDisplayNameDictionary, LinkedNativeDisplayNamePackage,
)
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets import workspace
from scriptneko.sdk import GameAssetError, GameProfile, NativeFile, NativePackageContext
from scriptneko.vn_auto import kunado
from tests.test_rewrite_xp3 import fixture


DATA, MARKER = kunado.DATA, kunado.MARKER
TAG = b'synthetic marker only'
CTX = NativePackageContext('en', 'pl')
NAMES = b'@iscript\ntf._nameLang=%["hero"=>"Alice", "guest"=>"Mira"];\n@endscript\n@return'
STORY = b'tf.nowMessageLang="a"; tf.langScenario=%["k"=>"One"];'


def _archive():
    return fixture([
        ('lang/lang_en/a_lang.tjs', [(1, STORY)]),
        ('lang/lang_en/b_lang.tjs', [(1, STORY.replace(b'"a"', b'"b"'))]),
        ('lang/lang_en/_nameLang.ks', [(1, NAMES)]),
        ('scenario/main/a.ks', [(1, b'@api_message_code_out sc="a" mes_no="k" name_no="hero"\n'
                                     b'@api_message_code_out sc="b" mes_no="k" name_no="hero"\n')]),
        ('hidden.ks', [(1, b'opaque')]),
    ], zipped_index=True)


def _members(raw):
    return {DATA: BytesIO(raw), MARKER: BytesIO(TAG)}


@pytest.fixture
def owned(tmp_path):
    raw = _archive()
    cfg = kunado.package('en')
    group = replace(cfg, files=(NativeFile(DATA, sha256(raw).hexdigest()), NativeFile(MARKER, sha256(TAG).hexdigest())),
                    rules=(cfg.rules[0], cfg.rules[4]))
    profile = GameProfile('owned:kunado', '1.0.0', 'Owned', 'Owned', 'Edition', (group,))
    registry = GameAssetRegistry()
    registry.register_package_codec(LinkedNativeDisplayNamePackage())
    formats = FormatRegistry()
    formats.register(LinkedNativeDisplayNameDictionary())
    formats.register(DisplayTable())
    project = workspace.create_workspace(_members(raw), profile, tmp_path/'project', registry, formats,
                                         context=CTX, reserve_bytes=0)
    docs = {a['member_name'].split('/')[-1]: a['document_path'] for a in project.manifest['assets']}
    return registry, formats, project, docs


@pytest.mark.parametrize('joint', [False, True])
def test_export_with_changed_derived_labels(owned, tmp_path, joint):
    registry, formats, project, docs = owned
    edits = {docs['_nameLang.ks']: NAMES.replace(b'Alice', b'Lena')}
    if joint:
        doc = docs['a_lang.tjs']
        edits[doc] = (project.root/doc).read_bytes().replace(b'One', b'Three')
    result = workspace.export_workspace(project.root, tmp_path/'out', registry, formats,
                                        document_replacements=edits, reserve_bytes=0)
    cfg = kunado.package('en')
    output = _members((result.root/DATA).read_bytes())
    ref = cfg.archive
    idx = registry.inspect_package(ref.codec_id, output, ref.config, context=CTX)
    for i, member in enumerate(idx.members[:2]):
        sink = BytesIO()
        registry.read_package_member(ref.codec_id, output, idx, member.key, sink, ref.config, context=CTX)
        story = cfg.rules[0].codec
        unit = formats.parse(story.codec_id, sink.getvalue(), story.config).units[0]
        assert unit.speaker == 'Lena'
        assert unit.source == ('Three' if joint and i == 0 else 'One')


@pytest.mark.parametrize('field', [b'One', b'Lena', b'hero', b'opaque'])
def test_tampering_with_other_members_or_derived_metadata_still_fails(owned, tmp_path, monkeypatch, field):
    registry, formats, project, docs = owned
    edits = {docs['_nameLang.ks']: NAMES.replace(b'Alice', b'Lena')}
    original = workspace._read_container_members
    tampered = []

    def change(*args, **kwargs):
        if args[5].__name__ != 'verify':
            return original(*args, **kwargs)
        def alter(member, raw):
            if not tampered and field in raw:
                tampered.append(member.key)
                raw = raw.replace(field, b'x'*len(field), 1)
            args[5](member, raw)
        return original(*args[:5], alter, *args[6:], **kwargs)

    monkeypatch.setattr(workspace, '_read_container_members', change)
    with pytest.raises(GameAssetError) as error:
        workspace.export_workspace(project.root, tmp_path/'out', registry, formats,
                                   document_replacements=edits, reserve_bytes=0)
    assert error.value.code == 'export_verify' and len(tampered) == 1
    assert not (tmp_path/'out').exists()
