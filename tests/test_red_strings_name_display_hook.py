# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from struct import pack,pack_into,unpack_from
import pytest
from scriptneko.sdk import GameAssetError
from plugins.vn_gamemaker_red_strings.native_name_display_hook import NativeNameDisplayHook,_branch


def fixture():
    # Owned sparse native-layout fixture, not copied game instructions.
    a=100;raw=bytearray(1700)
    def instruction(at,op,kind,low=0,payload=None):
        pack_into('<I',raw,at,(op<<24)|(kind<<16)|(low&65535))
        if payload is not None:pack_into('<I',raw,at+4,payload)
    for at,value in [(580,-7),(584,0),(604,103),(628,-7),(632,0)]:instruction(a+at,0x84,15,value)
    instruction(a+588,0xc0,5,0,0);instruction(a+596,0x45,0x55,130,0)
    instruction(a+608,7,0x52);instruction(a+612,0xd9,2,1,0);instruction(a+620,7,0x45)
    raw[a+624:a+628]=_branch(0xb8,624,660)
    instruction(a+636,0xc0,5,0,0);instruction(a+644,0xc0,6,0,7);instruction(a+652,0x15,0x56)
    raw[a+656:a+660]=_branch(0xb6,656,664);instruction(a+660,0xc0,15,0)
    raw[a+664:a+668]=_branch(0xb8,664,756)
    for at in (1120,1140,1360):instruction(at,0xd9,2,1,0)
    instruction(1300,0xc0,5,-1,0);instruction(1320,0xc1,5,-7,0)
    chains=[]
    for kind,name,entry,positions,name_id in [
        ('FUNC','translate',1400,[1120,1140],11),
        ('FUNC','instance_exists',1420,[a+612,1360],12),
        ('VARI','text',1500,[a+596,1300],13),
        ('VARI','args',1540,[a+588,a+636,1320],14)]:
        nodes=[]
        for at in positions:
            word=unpack_from('<I',raw,at)[0]
            nodes.append({'at':at,'opcode':word>>24,'kind':(word>>16)&255,'low16':word&65535,
                          'reference_flags':0xa0 if kind=='VARI' and at in (a+596,1300,1320) else 0})
        chains.append({'kind':kind,'name':name,'entry':entry,'count':len(nodes),'name_id':name_id,'nodes':nodes})
    scope={'routine_start':a,'region':[a+580,a+668],'moves':[[a+596,a+604],[a+612,a+620],[a+636,a+644]],
           'new_translate_at':a+596,'chains':chains,'original_region_sha256':''}
    hook=NativeNameDisplayHook(scope,lambda raw:None);hook._write_chains(raw,False)
    source=bytes(raw);scope['original_region_sha256']=sha256(source[a+580:a+668]).hexdigest()
    def validate(candidate):
        if sha256(candidate).digest()!=sha256(source).digest():raise GameAssetError('source','Owned original state changed')
    return source,NativeNameDisplayHook(scope,validate)


def test_owned_hook_moves_only_typed_references_and_new_call_inverse_is_exact():
    raw,hook=fixture();assert hook.normalize(raw)==(raw,False)
    changed=hook.apply(raw);normalized,active=hook.normalize(changed)
    assert active and normalized==raw and hook.apply(changed)==changed and len(changed)==len(raw)
    a=hook.scope['routine_start'];assert unpack_from('<II',changed,a+652)==unpack_from('<II',raw,a+644)
    assert changed[a+664:a+668]==raw[a+664:a+668]
    for chain in hook.scope['chains']:
        count,first=hook._fields(chain)
        assert unpack_from('<I',changed,count)[0]==chain['count']+(chain['name']=='translate')
    assert changed[:a+580]==raw[:a+580]


def test_tampered_branch_reference_flags_metadata_or_control_string_refuse():
    raw,hook=fixture();changed=hook.apply(raw);a=hook.scope['routine_start']
    for at in (a+632,a+600,a+648,a+656,1404,1516,32):
        bad=bytearray(changed);bad[at]^=1
        with pytest.raises(GameAssetError):hook.normalize(bytes(bad))
    bad=bytearray(raw);bad[a+648]^=1
    with pytest.raises(GameAssetError):hook.apply(bytes(bad))
