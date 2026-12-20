# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
import pytest
from scriptneko.sdk import FormatError,GameAssetError,NativePackageContext
from plugins.vn_gamemaker_red_strings.native_name_protected_table import NativeNameProtectedTable,VARIANT as TABLE,header,split
from plugins.vn_gamemaker_red_strings.native_name_raw_dialogue import NativeNameRawDialogue
from plugins.vn_gamemaker_red_strings.native_name_display_package import NativeNameDisplayPackage,VARIANT
from plugins.vn_gamemaker_red_strings.native_name_display_hook import NativeNameDisplayHook


def test_name_control_rows_are_hidden_readonly_while23rd_source_actor_is_explicit():
    raw=header({'owned':'Brandeis','voice':'Radhika?'})+b'%name_brandeis%\tOwned control name\r\n%owned%\tOwned dialogue\r\n%voice%\tOwned quiet dialogue'
    codec=NativeNameProtectedTable();cfg={'variant':TABLE};doc=codec.parse(raw,cfg)
    assert len(doc.units)==2 and [u.speaker for u in doc.units]==['Brandeis','Radhika?']
    changed=codec.render(doc,{u.key:u.source+' longer' for u in doc.units},cfg)
    assert b'%name_brandeis%\tOwned control name\r\n' in split(changed)[2]
    forged=raw.replace(b'Owned control name',b'Changed control name')
    with pytest.raises(GameAssetError):NativeNameDisplayPackage.verify_view(codec,raw,forged,cfg)
    with pytest.raises(FormatError):codec.render(doc,{'name_brandeis/literal-00000':'Changed'},cfg)
    with pytest.raises(FormatError):codec.parse(header({'owned':'UnreviewedActor'})+split(raw)[2],cfg)


def test_raw_known_macro_uses_source_code_identity_and_choices_never_guess_actor():
    raw=b'[VAR:NF_Radhika?]Owned raw text[QUESTION:Owned choice|route][VAR:unknown]Unlabelled text[VAR:NF_Donovan]Known text[CLEAR]No actor'
    codec=NativeNameRawDialogue();cfg={'variant':codec.variant};doc=codec.parse(raw,cfg)
    assert [(u.source,u.speaker) for u in doc.units]==[('Owned raw text','Radhika?'),('Owned choice',None),('Unlabelled text',None),('Known text','Donovan'),('No actor',None)]
    changed=codec.render(doc,{u.key:u.source+' translated' for u in doc.units},cfg)
    assert [u.speaker for u in codec.parse(changed,cfg).units]==[u.speaker for u in doc.units]
    with pytest.raises(FormatError):codec.render(replace(doc,units=()),{},cfg)


def test_invalid_config_or_incomplete_source_graph_never_reads_client_stream():
    class NeverRead:
        def seek(self,*args):raise AssertionError('Unqualified source was read')
    codec=NativeNameDisplayPackage();sources={'data.win':NeverRead()};context=NativePackageContext('en','pl')
    for cfg in ({'variant':VARIANT,'source_locale':[]},{'variant':'wrong','source_locale':'en'}):
        with pytest.raises(GameAssetError):codec.inspect(sources,cfg,context=context)
    with pytest.raises(GameAssetError):codec.inspect(sources,{'variant':VARIANT,'source_locale':'en'},context=context)
    with pytest.raises(GameAssetError):NativeNameDisplayHook().normalize(b'')
