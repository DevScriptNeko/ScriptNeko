# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_gamemaker_red_strings.native_dialogue_choices import RawDialogueChoices,CachedDialogueChoices,loader_view
from plugins.vn_gamemaker_red_strings.native_literal_views import NativeUteLiterals


def test_multiline_question_text_is_editable_but_routing_controls_and_comments_are_not():
    raw = (b'\xef\xbb\xbf[NAME:Native actor]Hello\r\n world.[CONTINUE]\r\n'
           b'[QUESTION:\r\nFirst option?|\r\nKEEP_A|// unchanged comment\r\n'
           b'Second %REF% option $Q%?|\r\nTRIGGER\xc2\xbfKEEP_B\r\n]\r\n'
           b'[SETMARKER:KEEP_A][NAME:Native actor]After.\r\n')
    codec=RawDialogueChoices();cfg={'variant':codec.variant};doc=codec.parse(raw,cfg)
    assert doc.units[0].source=='Hello world.' and doc.units[0].speaker=='Native actor'
    choices=[u for u in doc.units if u.key.startswith('choice-')]
    assert choices and all(u.speaker is None for u in choices)
    assert not any('KEEP_' in u.source or 'TRIGGER' in u.source or 'QUESTION:' in u.source for u in doc.units)
    assert codec.render(doc,{},cfg)==raw
    changes={u.key:u.source+' longer owned target' for u in doc.units};result=codec.render(doc,changes,cfg)
    assert result.startswith(b'\xef\xbb\xbf') and b'KEEP_A' in result and b'TRIGGER\xc2\xbfKEEP_B' in result
    assert b'// unchanged comment\r\n' in result and result.count(b'\r\n')==raw.count(b'\r\n')
    assert tuple((u.key,u.source,u.speaker) for u in codec.parse(result,cfg).units)==tuple((u.key,changes[u.key],u.speaker) for u in doc.units)
    assert codec.template(codec.parse(result,cfg))==codec.template(doc)
    for bad in ('new|label','[SETMARKER:OTHER]','new//comment'):
        with pytest.raises(FormatError):codec.render(doc,{choices[0].key:bad},cfg)


def test_old_raw_subset_freezes_whole_multiline_commands_instead_of_exposing_labels():
    codec=NativeUteLiterals();cfg={'variant':codec.variant}
    raw=b'\xef\xbb\xbf[QUESTION:\r\nVisible text|\r\nDO_NOT_TRANSLATE\r\n]\r\n[CLEAR]Ordinary prose.'
    doc=codec.parse(raw,cfg)
    assert [u.source for u in doc.units]==['Ordinary prose.']
    assert codec.render(doc,{},cfg)==raw
    result=codec.render(doc,{doc.units[0].key:'Owned changed prose.'},cfg)
    assert result.split(b'[CLEAR]')[0]==raw.split(b'[CLEAR]')[0]


def test_native_effective_tag_lexing_ignores_comment_brackets_and_rejects_unknown_pairs():
    codec=CachedDialogueChoices();cfg={'variant':codec.variant}
    raw=b'[QUESTION:Choice// comment containing ] and [TOKEN]\r\n text|KEEP][CONTINUE]'
    doc=codec.parse(raw,cfg);assert [u.source for u in doc.units]==['Choice text']
    edited=codec.render(doc,{doc.units[0].key:'Owned replacement'},cfg)
    assert b'// comment containing ] and [TOKEN]\r\n' in edited
    assert loader_view(edited.decode(),False)[0]=='[QUESTION:Owned replacement|KEEP][CONTINUE]'
    for bad in (b'[QUESTION:Text|KEEP|Unpaired]',b'[QUESTION:Text|]',b'[QUESTION:Open',b'[NAME:Nested[bad]]'):
        with pytest.raises(FormatError):codec.parse(bad,cfg)


def test_choice_aware_native_group_rebuilds_paired_marker_cells_without_changing_routes():
    from test_red_strings_native_group import sources
    from test_red_strings_preformat import markers
    from scriptneko.sdk import NativePackageContext
    from plugins.vn_gamemaker_red_strings.native_text_group import NativeDialogueChoiceGroup
    from plugins.vn_gamemaker_red_strings.preformat_markers import verify,parse as parse_markers
    codec=NativeDialogueChoiceGroup();cfg={'variant':codec.variant,'source_locale':'en'};ctx=NativePackageContext('en','pl');src=sources()
    name='text_en/Club/owned000.ute.preformat';raw=b'[SETMARKER:start][NAME:Native actor]Prose.[QUESTION:Choice one|start|Choice two|end][CLEAR][SETMARKER:end]'
    marker=name.removesuffix('.preformat')+'_markers.ini';src[name]=BytesIO(raw);src[marker]=BytesIO(markers(raw))
    index=codec.inspect(src,cfg,context=ctx);fmt=CachedDialogueChoices();fc={'variant':fmt.variant};doc=fmt.parse(raw,fc)
    assert len([u for u in doc.units if u.key.startswith('choice-')])==2
    edited=fmt.render(doc,{u.key:u.source+' owned extended' for u in doc.units},fc)
    out={n:BytesIO() for n in src};codec.rebuild(src,index,{name:BytesIO(edited)},out,cfg,context=ctx)
    assert out[name].getvalue()==edited and b'|start|' in edited and b'|end]' in edited
    verify(edited,parse_markers(out[marker].getvalue()))
    codec.inspect(out,cfg,context=ctx)
