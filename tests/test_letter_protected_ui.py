# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import sqlite3
import pytest
from plugins.vn_letter_sqlite import format as base
from plugins.vn_letter_sqlite.protected_ui import LetterProtectedUI,CONFIG
from scriptneko.sdk import FormatError,CodecRef,GameSource,GameAssetRule,GameProfile,NativePackageContext,GameAssetError
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.single_file import SingleFileArchiveCodec
from scriptneko.game_assets.workspace import create_workspace,export_workspace
from scriptneko.formats import FormatRegistry


def fixture():
    db=sqlite3.connect(':memory:');db.execute(base.DDL['ui'])
    db.executemany('INSERT INTO localized_texts VALUES(?,?,?,?,?)',[
        ('plain','Plain text','cn-one','ru-one','zh-one'),
        ('journal','<b>A journal title</b>\nA second line.','cn-two','ru-two','zh-two'),
        ('letter','A letter\n\nSigned, Alice','cn-three','ru-three','zh-three'),
        ('contact','Contact help@example.invalid.','cn-four','ru-four','zh-four')])
    db.commit();raw=db.serialize();db.close();return raw


def rows(raw):
    db=sqlite3.connect(':memory:');db.deserialize(raw)
    try:return db.execute('SELECT rowid,* FROM localized_texts ORDER BY TOKEN').fetchall()
    finally:db.close()


def test_all_ui_fields_and_native_noops_keep_other_languages_and_row_identity():
    raw=fixture();codec=LetterProtectedUI();doc=codec.parse(raw,CONFIG)
    assert len(doc.units)==4
    assert len(base.LetterSQLiteFormat().parse(raw,dict(CONFIG,variant=base.VARIANT)).units)==1
    assert codec.render(doc,{},CONFIG)==raw
    assert codec.render(doc,{u.key:u.source for u in doc.units},CONFIG)==raw
    changed=codec.render(doc,{u.key:'QA '+u.source for u in doc.units},CONFIG)
    assert [(r[0],r[1],r[3:]) for r in rows(changed)]==[(r[0],r[1],r[3:]) for r in rows(raw)]
    assert [u.source for u in codec.parse(changed,CONFIG).units]==['QA '+u.source for u in doc.units]


@pytest.mark.parametrize('before,after',[
    ('<b>A journal title</b>\nA second line.','A journal title\nA second line.'),
    ('<b>A journal title</b>\nA second line.','</b>A journal title<b>\nA second line.'),
    ('A letter\n\nSigned, Alice','A letter\nSigned, Alice'),
    ('Contact help@example.invalid.','Contact other@example.invalid.'),
    ('Plain text','<b>Plain text</b>')])
def test_format_email_and_newline_packets_cannot_be_added_removed_or_changed(before,after):
    codec=LetterProtectedUI();doc=codec.parse(fixture(),CONFIG)
    unit=next(u for u in doc.units if u.source==before)
    with pytest.raises(FormatError):codec.render(doc,{unit.key:after},CONFIG)


def test_unreviewed_language_and_legacy_document_refused():
    codec=LetterProtectedUI()
    with pytest.raises(FormatError):codec.parse(fixture(),dict(CONFIG,column='ru'))
    legacy=base.LetterSQLiteFormat().parse(fixture(),dict(CONFIG,variant=base.VARIANT))
    with pytest.raises(FormatError):codec.render(legacy,{},CONFIG)


def test_host_logical_guard_refuses_unselected_foreign_language_changes(tmp_path):
    raw=fixture();codec=LetterProtectedUI();formats=FormatRegistry();formats.register(codec)
    archive=SingleFileArchiveCodec('owned:protected-ui');assets=GameAssetRegistry();assets.register_archive_codec(archive)
    source=GameSource('ui.sq',CodecRef(archive.codec_id,archive.version,{'member_name':'ui.sq'}),
        (GameAssetRule('ui.sq','dialogue',CodecRef(codec.format_id,codec.version,CONFIG)),))
    profile=GameProfile('owned:protected-ui-test','1.0.0','Owned','Owned','Owned',(source,))
    work=create_workspace({'ui.sq':BytesIO(raw)},profile,tmp_path/'work',assets,formats,
        context=NativePackageContext('en','pl'),reserve_bytes=0)
    item=work.manifest['assets'][0];doc=codec.parse(raw,CONFIG)
    updated=codec.render(doc,{u.key:'QA '+u.source for u in doc.units},CONFIG)
    out=export_workspace(work.root,tmp_path/'valid',assets,formats,
        document_replacements={item['document_path']:updated},reserve_bytes=0)
    assert [u.source for u in codec.parse((out.root/'ui.sq').read_bytes(),CONFIG).units]==['QA '+u.source for u in doc.units]
    db=sqlite3.connect(':memory:');db.deserialize(updated)
    db.execute("UPDATE localized_texts SET ru='tampered' WHERE TOKEN='plain'");db.commit();forged=db.serialize();db.close()
    with pytest.raises(GameAssetError):
        export_workspace(work.root,tmp_path/'forged',assets,formats,
            document_replacements={item['document_path']:forged},reserve_bytes=0)
    assert not (tmp_path/'forged').exists()
