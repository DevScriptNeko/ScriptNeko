# SPDX-License-Identifier: GPL-3.0-only
"""Scoped Addressables1.18.19 mixed-hash options; preserve enabled local CRC.

Only the one reviewed nonzero graphics CRC/size may change. Original binary
metadata stays intact; new options append and relocate one location pointer.
"""
from hashlib import sha256
from struct import unpack_from,pack_into,pack
import base64,json,re
from .investigations_catalog import Catalog as WireCatalog,ASSEMBLY,OPTIONS,PROVIDER,PREFIX,FIELDS,MAX_CATALOG,parsed,replaced,number,fail


def digest(value):return sha256(value).hexdigest()
def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')
def invariant(value):return digest(canonical({k:v for k,v in value.items() if k not in('m_Crc','m_BundleSize')}))


def record(extra,offset):
    position=offset
    def take(n):
        nonlocal position
        if type(n) is not int or not 0<=position<=len(extra)-n:fail('Truncated Coffee2 native option record')
        raw=extra[position:position+n];position+=n;return raw
    if take(1)!=b'\x07':fail('Expected the reviewed native JSON option tag')
    try:assembly=take(take(1)[0]).decode('ascii');kind=take(take(1)[0]).decode('ascii')
    except UnicodeError as error:raise ValueError('Invalid native option identity') from error
    if (assembly,kind)!=(ASSEMBLY,OPTIONS):fail('Coffee2 native option type identity changed')
    length_offset=position;length=unpack_from('<i',take(4))[0]
    if not 2<=length<=32768 or length%2:fail('Coffee2 option exceeds its UTF16 byte bound')
    start=position
    try:value=parsed(take(length).decode('utf-16le').encode('utf8'))
    except UnicodeError as error:raise ValueError('Invalid native UTF16 options') from error
    if type(value) is not dict or set(value)!=FIELDS or type(value['m_Hash']) is not str or not re.fullmatch('(?:[0-9a-f]{32})?',value['m_Hash']) or value['m_UseUWRForLocalBundles'] is not False:fail('Select the exact local Coffee2 option schema')
    if type(value['m_Crc']) is not int or not 0<=value['m_Crc']<=0xffffffff or type(value['m_BundleSize']) is not int or not 0<=value['m_BundleSize']<=16*1024**3:fail('Invalid Coffee2 native CRC or byte size')
    if type(value['m_BundleName']) is not str or not re.fullmatch('[A-Za-z0-9_.-]{1,512}',value['m_BundleName']):fail('Invalid Coffee2 native bundle name')
    for key in('m_ChunkedTransfer','m_UseCrcForCachedBundles','m_ClearOtherCachedVersionsWhenLoaded'):
        if type(value[key]) is not bool:fail('Invalid Coffee2 native request boolean')
    for key in('m_Timeout','m_RedirectLimit','m_RetryCount','m_AssetLoadMode'):
        if type(value[key]) is not int or not -1<=value[key]<=65535:fail('Invalid Coffee2 native request integer')
    return {'offset':offset,'length_offset':length_offset,'json_offset':start,'end':position,'options':value}


def locations(wire):
    providers=wire.value.get('m_ResourceProviderData')
    if type(providers) is not list:fail('Missing native Coffee2 provider declarations')
    matches=[p for p in providers if type(p) is dict and p.get('m_Id')==PROVIDER]
    if len(matches)!=1 or matches[0].get('m_Data')!='' or matches[0].get('m_ObjectType')!={'m_AssemblyName':ASSEMBLY,'m_ClassName':PROVIDER}:fail('Native Coffee2 AssetBundleProvider declaration changed')
    result={}
    for ordinal,row in enumerate(wire.rows):
        if wire.providers[row[1]]!=PROVIDER:continue
        path=wire.ids[row[0]].replace('\\','/')
        if not path.startswith(PREFIX):fail('Expected the reviewed local Coffee2 bundle path')
        name=path[len(PREFIX):]
        if name in result or row[4]<0:fail('Native Coffee2 bundle location is duplicated or untyped')
        kind=wire.types[row[6]]
        if kind!={'m_AssemblyName':ASSEMBLY,'m_ClassName':'UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource'}:fail('Native Coffee2 bundle resource type changed')
        result[name]=(ordinal,record(wire.extra,row[4]))
    return result


def make_template(raw,target_name):
    """Build-time metadata facts only; production receives a pinned template."""
    wire=WireCatalog(raw);found=locations(wire)
    if target_name not in found:fail('Reviewed graphics CRC location is absent')
    ordinal,target=found[target_name]
    if not target['options']['m_Crc'] or any(i!=ordinal and r[4]==target['offset'] for i,r in enumerate(wire.rows)):fail('Reviewed nonzero CRC option must belong to one exact location')
    masked=bytearray(wire.entries);pack_into('<i',masked,4+ordinal*28+16,0)
    return {'target_name':target_name,'target_entry':ordinal,'original_option_offset':target['offset'],'entry_size':len(wire.entries),'masked_entry_sha256':digest(masked),'extra_prefix_size':len(wire.extra),'extra_prefix_sha256':digest(wire.extra),'root_invariant_sha256':digest(canonical({k:v for k,v in wire.value.items() if k not in('m_EntryDataString','m_ExtraDataString')})),'option_invariant_sha256':invariant(target['options'])}


class Coffee2Catalog:
    def __init__(self,raw,template):
        self.raw=raw;self.template=template;self.wire=WireCatalog(raw);wire=self.wire
        root={k:v for k,v in wire.value.items() if k not in('m_EntryDataString','m_ExtraDataString')}
        if digest(canonical(root))!=template['root_invariant_sha256'] or len(wire.entries)!=template['entry_size']:fail('Native Coffee2 immutable location metadata changed')
        ordinal=template['target_entry'];masked=bytearray(wire.entries)
        if not 0<=ordinal<len(wire.rows):fail('Invalid reviewed Coffee2 CRC entry')
        pack_into('<i',masked,4+ordinal*28+16,0)
        if digest(masked)!=template['masked_entry_sha256']:fail('Unrelated Coffee2 location pointers changed')
        prefix=template['extra_prefix_size']
        if len(wire.extra)<prefix or digest(wire.extra[:prefix])!=template['extra_prefix_sha256']:fail('Original Coffee2 extra-data prefix changed')
        valid={template['original_option_offset']};position=prefix
        while position<len(wire.extra):
            current=record(wire.extra,position);self.validate_option(current);valid.add(position);position=current['end']
        if wire.rows[ordinal][4] not in valid:fail('Native Coffee2 CRC pointer does not address a complete owned record')
        self.active=record(wire.extra,wire.rows[ordinal][4]);self.validate_option(self.active)
        if wire.ids[wire.rows[ordinal][0]].replace('\\','/')!=PREFIX+template['target_name']:fail('Reviewed native CRC location identity changed')

    def validate_option(self,current):
        value=current['options']
        if not value['m_Crc'] or invariant(value)!=self.template['option_invariant_sha256']:fail('Native Coffee2 CRC was disabled or unrelated options changed')

    @property
    def crc(self):return self.active['options']['m_Crc']
    @property
    def size(self):return self.active['options']['m_BundleSize']

    def update(self,crc,size):
        if type(crc) is not int or not 1<=crc<=0xffffffff or type(size) is not int or not 0<=size<=16*1024**3:fail('Coffee2 native CRC checks must remain enabled with bounded sizes')
        if (crc,size)==(self.crc,self.size):return self.raw
        active=self.active;wire=self.wire;old=wire.extra[active['json_offset']:active['end']].decode('utf-16le').encode('utf8');new=number(number(old,'m_Crc',crc),'m_BundleSize',size).decode('utf8').encode('utf-16le');append=wire.extra[active['offset']:active['length_offset']]+pack('<i',len(new))+new
        if len(wire.extra)+len(append)>MAX_CATALOG:fail('Native Coffee2 appended options exceed their budget')
        entries=bytearray(wire.entries);pack_into('<i',entries,4+self.template['target_entry']*28+16,len(wire.extra))
        changed=replaced(replaced(self.raw,'m_EntryDataString',base64.b64encode(entries).decode('ascii')),'m_ExtraDataString',base64.b64encode(wire.extra+append).decode('ascii'))
        after=Coffee2Catalog(changed,self.template)
        if (after.crc,after.size)!=(crc,size):fail('Appended Coffee2 CRC options failed native validation')
        return changed
