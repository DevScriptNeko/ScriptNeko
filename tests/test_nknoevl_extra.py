"""Owned added literals: frozen commands/font, placeholders and CUR metadata."""
from codecs import BOM_UTF8
from io import BytesIO
from struct import pack
import pytest

from plugins.vn_nknoevl.dialogue import NKDialogue, VARIANT as DIALOGUE
from plugins.vn_nknoevl_extra.scene_plus import NKScenePlus, VARIANT as SCENE
from plugins.vn_nknoevl_extra.localization_xml import NKLocalizationXML, VARIANT as XML
from plugins.vn_nknoevl_extra.cursor import NKCursorImage, VARIANT as CUR
from scriptneko.sdk import FormatError, GameAssetError, SingleFileArchiveCodec, decode_png_rgba, encode_rgba_png
from tests.test_profile_literal_canonical_guards import verify_guard

SCENE_CONFIG = {'variant':SCENE,'actors':{'앨리스':'alice'},'display_keys':['CHOICE']}
RAW = BOM_UTF8 + ('변수 CHOICE = "Owned choice"\r\n스크립트 이름.txt 앨리스\r\n'
                  '대사 Owned dialogue {{player}}\r\n북마크 frozen\r\n').encode()


def xml():
    values = [('SystemDefaultFont','OwnedFont')] + [(f'Label{i}', f'Owned string {i} %s\\n') for i in range(14)]
    return ('<NekoNovel_Localizations>'+''.join(f'<String Key="{key}">{text}</String>' for key,text in values)+'</NekoNovel_Localizations>').encode()


def test_scene_label_dialogue_and_source_actor_remain_native():
    codec = NKScenePlus()
    doc = codec.parse(RAW, SCENE_CONFIG)
    assert [u.speaker for u in doc.units] == [None,'alice']
    assert codec.render(doc, {}, SCENE_CONFIG) == RAW
    changed = codec.render(doc, {u.key:u.source.replace('Owned','Verified') for u in doc.units}, SCENE_CONFIG)
    assert b'\xef\xbb\xbf' == changed[:3]
    assert '북마크 frozen'.encode() in changed
    assert [u.speaker for u in codec.parse(changed, SCENE_CONFIG).units] == [None,'alice']
    with pytest.raises(FormatError):
        codec.validate_config(dict(SCENE_CONFIG, display_keys=[[]]))
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key:'Injected " command'}, SCENE_CONFIG)


@pytest.mark.parametrize('codec,cfg', [(NKScenePlus(),SCENE_CONFIG),
                                    (NKDialogue(),{'variant':DIALOGUE,'actors':{'앨리스':'alice'}})])
def test_sdk_scene_ignored_branch_commands_are_immutable(tmp_path,codec,cfg):
    changed = RAW.replace(b'frozen',b'altered')
    verify_guard(tmp_path,SingleFileArchiveCodec('owned:native'),{'member_name':'owned.txt'},codec,cfg,RAW,changed,RAW)


def test_xml_font_control_sequences_and_entities_are_immutable(tmp_path):
    codec, cfg, raw = NKLocalizationXML(), {'variant':XML}, xml()
    doc = codec.parse(raw,cfg)
    assert len(doc.units) == 14 and codec.render(doc,{},cfg) == raw
    key = doc.units[0].key
    for text in ('New %s', 'New %s\\n %d', 'New %s\\n \\x41'):
        with pytest.raises(FormatError):
            codec.render(doc,{key:text},cfg)
    with pytest.raises(FormatError):
        codec.parse(b'<!DOCTYPE owned []>'+raw,cfg)
    changed = raw.replace(b'OwnedFont',b'OtherFont')
    verify_guard(tmp_path,SingleFileArchiveCodec('owned:native'),{'member_name':'owned.xml'},codec,cfg,raw,changed,raw)


def test_cursor_pixels_preserve_hotspot_alpha_and_and_mask():
    header = pack('<HHHBBBBHHII',0,2,1,32,32,0,0,3,4,40+4096+128,22)
    dib = pack('<IiiHHIIiiII',40,32,64,1,32,0,4224,0,0,0,0)
    raw = header+dib+bytes((4,5,6,255))*1024+bytes(128)
    codec, cfg = NKCursorImage(), {'variant':CUR}
    document = codec.decode(raw,cfg)
    assert codec.encode(document,{},cfg) == raw
    width,height,rgba = decode_png_rgba(document.frames[0].png)
    changed = encode_rgba_png(width,height,bytes((73,41,99,255))+rgba[4:])
    output = codec.encode(document,{'cursor':changed},cfg)
    assert output[:62] == raw[:62] and output[-128:] == raw[-128:]
    assert decode_png_rgba(codec.decode(output,cfg).frames[0].png)[2][:4] == bytes((73,41,99,255))
    with pytest.raises(GameAssetError):
        codec.encode(document,{'cursor':encode_rgba_png(width,height,bytes((73,41,99,0))+rgba[4:])},cfg)


@pytest.mark.parametrize('kind',['message','gallery'])
def test_added_native_system_labels_preserve_other_commands(tmp_path,kind):
    from plugins.vn_nknoevl_extra.message_box import NKMessageBox, VARIANT as MESSAGE
    from plugins.vn_nknoevl_extra.direct_counter import NKGalleryPageLabel, VARIANT as GALLERY
    if kind == 'message':
        codec,cfg,text = NKMessageBox(),{'variant':MESSAGE},'메세지박스 Owned question?'
    else:
        codec,cfg,text = NKGalleryPageLabel(),{'variant':GALLERY},'라벨 페이지번호 938 658 255 255 255 255 Owned page'
    raw = BOM_UTF8+(text+'\r\n북마크 frozen\r\n').encode()
    changed = raw.replace(b'frozen',b'altered')
    verify_guard(tmp_path,SingleFileArchiveCodec('owned:native'),{'member_name':'owned.txt'},codec,cfg,raw,changed,raw)
    with pytest.raises(FormatError):
        codec.parse(raw.replace(b'\r\n',b'\n'),cfg)
