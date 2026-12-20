# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_gamemaker_red_strings.native_name_aliases import NativeNameAliases,VARIANT,project,native_value


def fixture():
    raw=project({'%name_one%':'Owned one','%name_shared%':'Shared name'},
                {'Owned one':3,'Shared name':4,'Cache-only label':2},{},locale='en',
                control_digest=sha256(b'owned controls').hexdigest(),cached_digest=sha256(b'owned names').hexdigest())
    return raw,NativeNameAliases(),{'variant':VARIANT}


def test_source_alias_ids_and_speakers_stay_fixed_native_escapes_are_exact():
    raw,codec,cfg=fixture();doc=codec.parse(raw,cfg);assert codec.render(doc,{},cfg)==raw and codec.native_rows(raw,cfg)==b''
    targets={u.key:'Owned "caption"; Brandeis' for u in doc.units};changed=codec.render(doc,targets,cfg);fresh=codec.parse(changed,cfg)
    assert [(u.key,u.source,u.speaker) for u in fresh.units]==[(u.key,targets[u.key],None) for u in doc.units]
    assert fresh.state==doc.state
    for line in codec.native_rows(changed,cfg).decode().splitlines():
        key,value=line.split('\t');assert native_value(value)=='Owned "caption"; Brandeis'
    for value in ('bad[END]','bad\nline','bad¬22','bad’quote'):
        with pytest.raises(FormatError):codec.render(doc,{doc.units[0].key:value},cfg)
    with pytest.raises(FormatError):codec.render(replace(doc,units=()),{},cfg)


def test_different_source_spellings_are_not_merged_and_case_conflicts_refuse():
    raw=project({'%name_a%':'GosT'},{'Gost':3},{},locale='en',control_digest='a'*64,cached_digest='b'*64)
    codec=NativeNameAliases();cfg={'variant':VARIANT};doc=codec.parse(raw,cfg);assert len(doc.units)==2 and doc.units[0].key!=doc.units[1].key
    with pytest.raises(FormatError):codec.render(doc,{doc.units[0].key:'One translated name'},cfg)
    changed=codec.render(doc,{u.key:'One explicit translated name' for u in doc.units},cfg)
    assert len(codec.aliases(changed,cfg))==2
