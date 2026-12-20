# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered, exact-edition display-copy lookup; never executes game code.

Native instructions being moved are read from the user's local file. Only the
new existing-function CALL and changed branch offsets are independently encoded.
The inverse is a private inspection projection, not an exported game downgrade.
"""
from hashlib import sha256
from pathlib import Path
import json
import struct
from ._native_txtr.prefix_wire import require
from .caption_group_growth import guard as native_guard
from .native_four_caption_archive import SCOPE as NATIVE_SCOPE

SCOPE_SHA256='ece81f7c87d5c914e96e916e110647dcd155e2f40eaf860ca92c7b126e6d398b'


def reviewed_scope():
    with Path(__file__).with_name('reviewed_name_display_hook_scope.json').open('rb') as source:
        raw=source.read(131073)
    canonical=raw.replace(b'\r\n',b'\n')
    require(len(raw)<=131072 and b'\r' not in canonical and sha256(canonical).hexdigest()==SCOPE_SHA256,
            'scope','Name-display hook numeric scope differs from its pinned edition')
    return json.loads(canonical)


def _branch(opcode,at,target):
    require((target-at)%4==0 and -(1<<22)<=(target-at)//4<(1<<22),'branch','Invalid reviewed branch displacement')
    return struct.pack('<I',(opcode<<24)|(((target-at)//4)&0x7fffff))


class NativeNameDisplayHook:
    def __init__(self,scope=None,original_validator=None):
        # Custom scopes exist only for owned synthetic tests; no public codec
        # configuration accepts a scope or arbitrary program offsets.
        self.scope=reviewed_scope() if scope is None else scope
        self.original_validator=original_validator or (lambda raw:native_guard(raw,NATIVE_SCOPE))

    def _nodes(self,chain,hooked):
        moves=dict(self.scope['moves']);nodes=[]
        for original in chain['nodes']:
            node=dict(original)
            if hooked:node['at']=moves.get(node['at'],node['at'])
            nodes.append(node)
        if hooked and chain['kind']=='FUNC' and chain['name']=='translate':
            node={'at':self.scope['new_translate_at'],'opcode':0xd9,'kind':2,'low16':1,
                  'reference_flags':chain['nodes'][0]['reference_flags']}
            nodes.append(node)
        return sorted(nodes,key=lambda n:n['at'])

    @staticmethod
    def _fields(chain):
        return (chain['entry']+4,chain['entry']+8) if chain['kind']=='FUNC' else (chain['entry']+12,chain['entry']+16)

    @staticmethod
    def _reference(nodes,index,name_id):
        node=nodes[index]
        tail=nodes[index+1]['at']-node['at'] if index+1<len(nodes) else name_id
        require(0<=tail<=0xffffff,'reference','Reviewed native reference distance exceeds24bits')
        return (node['reference_flags']<<24)|tail

    def _verify_chains(self,raw,hooked):
        for chain in self.scope['chains']:
            nodes=self._nodes(chain,hooked);count,first=self._fields(chain)
            require(struct.unpack_from('<I',raw,count)[0]==len(nodes)
                    and struct.unpack_from('<I',raw,first)[0]==nodes[0]['at'],
                    'reference','Native FUNC/VARI count or first reference changed')
            for index,node in enumerate(nodes):
                word,reference=struct.unpack_from('<II',raw,node['at'])
                require((word>>24,(word>>16)&255,word&65535)==(node['opcode'],node['kind'],node['low16'])
                        and reference==self._reference(nodes,index,chain['name_id']),
                        'reference','Native typed instruction/reference chain differs from reviewed state')

    def _write_chains(self,raw,hooked):
        for chain in self.scope['chains']:
            nodes=self._nodes(chain,hooked);count,first=self._fields(chain)
            struct.pack_into('<I',raw,count,len(nodes));struct.pack_into('<I',raw,first,nodes[0]['at'])
            for index,node in enumerate(nodes):struct.pack_into('<I',raw,node['at']+4,self._reference(nodes,index,chain['name_id']))

    def _forward(self,raw):
        a=self.scope['routine_start'];value=bytearray(raw)
        # Original caller bytes are retained locally and moved in typed units.
        # The new call references the already existing native translate script.
        region=(raw[a+580:a+596]+struct.pack('<II',0xd9020001,0)
                +raw[a+596:a+624]+_branch(0xb8,632,756)
                +raw[a+628:a+656]+raw[a+664:a+668])
        require(len(region)==88,'scope','Name-display rewrite changed native code-entry size')
        value[a+580:a+668]=region;self._write_chains(value,True)
        return bytes(value)

    def _inverse(self,raw):
        a=self.scope['routine_start'];value=bytearray(raw)
        region=(raw[a+580:a+596]+raw[a+604:a+632]+_branch(0xb8,624,660)
                +raw[a+636:a+664]+_branch(0xb6,656,664)
                +struct.pack('<I',0xc00f0000)+raw[a+664:a+668])
        require(len(region)==88,'scope','Private name-display projection changed native size')
        value[a+580:a+668]=region;self._write_chains(value,False)
        return bytes(value)

    def normalize(self,raw):
        require(type(raw) is bytes,'source','Expected immutable native program bytes')
        required=max(self.scope['region'][1],*(c['entry']+(12 if c['kind']=='FUNC' else 20) for c in self.scope['chains']),
                     *(n['at']+8 for c in self.scope['chains'] for n in c['nodes']))
        require(required<=len(raw)<=512*1024**2,'bounds','Native name-display source is truncated or exceeds512MiB')
        translate=next(c for c in self.scope['chains'] if c['kind']=='FUNC' and c['name']=='translate')
        count=struct.unpack_from('<I',raw,translate['entry']+4)[0]
        require(count in (translate['count'],translate['count']+1),'reference','Unrecognized native translate call count')
        hooked=count==translate['count']+1;self._verify_chains(raw,hooked)
        original=self._inverse(raw) if hooked else raw
        start,end=self.scope['region']
        require(sha256(original[start:end]).hexdigest()==self.scope['original_region_sha256'],
                'source','Name-display source instructions differ from the reviewed local edition')
        self._verify_chains(original,False);self.original_validator(original)
        if hooked:require(self._forward(original)==raw,'source','Native hook contains unapproved instruction or metadata changes')
        return original,hooked

    def apply(self,raw):
        original,hooked=self.normalize(raw)
        if hooked:return raw
        result=self._forward(original);fresh,state=self.normalize(result)
        require(state and fresh==original and len(result)==len(raw),'source','Native hook inverse/fresh closure failed')
        return result
