# SPDX-License-Identifier: GPL-3.0-only
"""Independent, append-only edits of qualified Addressables 1.21 JSON options.

Native checks stay enabled. Original extra-data bytes and unrelated locations
remain exact; modified option records append and only their location pointers
change. No providers, assemblies, callbacks or game code are executed.
"""
from dataclasses import dataclass
from struct import unpack_from,pack_into,pack
import base64,json,re
from scriptneko.sdk import GameAssetError
from .freeze import mapping

MAX_CATALOG=16*1024**2
PROVIDER='UnityEngine.ResourceManagement.ResourceProviders.AssetBundleProvider'
OPTIONS='UnityEngine.ResourceManagement.ResourceProviders.AssetBundleRequestOptions'
PREFIX='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/StandaloneWindows64/'
ASSEMBLY='Unity.ResourceManager, Version=0.0.0.0, Culture=neutral, PublicKeyToken=null'
FIELDS=frozenset(('m_Hash','m_Crc','m_Timeout','m_ChunkedTransfer','m_RedirectLimit','m_RetryCount',
                  'm_BundleName','m_AssetLoadMode','m_BundleSize','m_UseCrcForCachedBundles',
                  'm_UseUWRForLocalBundles','m_ClearOtherCachedVersionsWhenLoaded'))


def fail(message):raise GameAssetError('catalog',message)


def pairs(items):
    result={}
    for key,value in items:
        if key in result:fail('Duplicate native catalogue JSON field')
        result[key]=value
    return result


def parsed(raw):
    try:return json.loads(raw.decode('utf8'),object_pairs_hook=pairs,parse_constant=lambda _:fail('Nonfinite native JSON value'))
    except (UnicodeError,ValueError,RecursionError) as error:
        if isinstance(error,GameAssetError):raise
        raise GameAssetError('catalog','Native catalogue JSON cannot be decoded') from error


def binary(value):
    if type(value) is not str or len(value)>MAX_CATALOG:fail('Native catalogue binary field exceeds its bound')
    try:return base64.b64decode(value,validate=True)
    except ValueError as error:raise GameAssetError('catalog','Invalid native catalogue base64') from error


def validate_settings(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=65536:fail('Native Addressables settings exceed their bound')
    value=parsed(raw)
    if (type(value) is not dict or value.get('m_AddressablesVersion')!='1.21.19'
            or value.get('m_buildTarget')!='StandaloneWindows64' or value.get('m_IsLocalCatalogInBundle') is not False
            or value.get('m_ExtraInitializationData')!=[]):fail('Select the exact local Investigations Addressables settings')
    locations=value.get('m_CatalogLocations')
    if type(locations) is not list or len(locations)!=1 or type(locations[0]) is not dict:fail('Expected one native local catalogue location')
    location=locations[0]
    if (location.get('m_InternalId')!='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.json'
            or location.get('m_Provider')!='UnityEngine.AddressableAssets.ResourceProviders.ContentCatalogProvider'
            or location.get('m_Dependencies')!=[]):fail('Native catalogue hash dependencies or loader path changed')
    return value


def replaced(raw,key,value):
    expression=re.compile(rb'"'+key.encode('ascii')+rb'"\s*:\s*"([A-Za-z0-9+/=]*)"')
    matches=list(expression.finditer(raw))
    if len(matches)!=1:fail('Expected one exact native catalogue binary token')
    match=matches[0];return raw[:match.start(1)]+value.encode('ascii')+raw[match.end(1):]


def number(raw,key,value):
    expression=re.compile(rb'"'+key.encode('ascii')+rb'"\s*:\s*(0|[1-9][0-9]*)(?=\s*[,}])')
    matches=list(expression.finditer(raw))
    if len(matches)!=1:fail('Expected one exact numeric request option')
    match=matches[0];return raw[:match.start(1)]+str(value).encode('ascii')+raw[match.end(1):]


@dataclass(frozen=True)
class Target:
    name:str
    entry:int
    data_offset:int
    length_offset:int
    json_offset:int
    json_size:int
    crc:int
    size:int


class Catalog:
    max_bytes=MAX_CATALOG
    def __init__(self,raw):
        if type(raw) is not bytes or not 1<=len(raw)<=self.max_bytes:fail('Native catalogue exceeds its byte bound')
        self.raw=raw;self.value=parsed(raw)
        if type(self.value) is not dict or self.value.get('m_InternalIdPrefixes')!=[]:fail('Only exact unprefixed native internal IDs are qualified')
        self.ids=self.value.get('m_InternalIds');self.providers=self.value.get('m_ProviderIds');self.types=self.value.get('m_resourceTypes')
        if (type(self.ids) is not list or not 1<=len(self.ids)<=100000 or any(type(v) is not str or len(v)>4096 for v in self.ids)
                or type(self.providers) is not list or not 1<=len(self.providers)<=128 or any(type(v) is not str or len(v)>1024 for v in self.providers)
                or type(self.types) is not list or not 1<=len(self.types)<=1024):fail('Invalid native catalogue location tables')
        self.entries=binary(self.value.get('m_EntryDataString'));self.extra=binary(self.value.get('m_ExtraDataString'))
        if len(self.entries)<4:fail('Truncated native catalogue entry table')
        count=unpack_from('<i',self.entries)[0]
        if not 0<=count<=100000 or 4+count*28!=len(self.entries):fail('Native catalogue entry count differs from its bytes')
        self.rows=tuple(unpack_from('<7i',self.entries,4+i*28) for i in range(count))
        for row in self.rows:
            if not (0<=row[0]<len(self.ids) and 0<=row[1]<len(self.providers) and 0<=row[6]<len(self.types)
                    and -1<=row[4]<len(self.extra)):fail('Native catalogue location pointer is outside its table')

    def option(self,ordinal):
        row=self.rows[ordinal];offset=row[4];position=offset
        def take(count):
            nonlocal position
            if not 0<=position<=len(self.extra)-count:fail('Truncated native request option')
            result=self.extra[position:position+count];position+=count;return result
        if offset<0 or take(1)!=b'\x07':fail('Expected native JSON request options')
        try:assembly=take(take(1)[0]).decode('ascii');kind=take(take(1)[0]).decode('ascii')
        except UnicodeError as error:raise GameAssetError('catalog','Invalid native option type identity') from error
        if assembly!=ASSEMBLY or kind!=OPTIONS:fail('Native bundle request option type changed')
        length_offset=position;size=unpack_from('<i',take(4))[0]
        if not 2<=size<=32768 or size%2:fail('Native request JSON exceeds its bounded UTF16 extent')
        json_offset=position
        try:options=parsed(take(size).decode('utf-16le').encode('utf8'))
        except UnicodeError as error:raise GameAssetError('catalog','Invalid native request UTF16') from error
        if type(options) is not dict or set(options)!=FIELDS:fail('Native request option fields changed')
        if (type(options['m_Crc']) is not int or not 0<=options['m_Crc']<=0xFFFFFFFF
                or type(options['m_BundleSize']) is not int or not 0<=options['m_BundleSize']<=16*1024**3
                or options['m_UseUWRForLocalBundles'] is not False
                or type(options['m_Hash']) is not str or not re.fullmatch('[0-9a-f]{32}',options['m_Hash'])
                or type(options['m_BundleName']) is not str or not re.fullmatch('[A-Za-z0-9_.-]{1,512}',options['m_BundleName'])):
            fail('Native local-file bundle options differ from the qualified schema')
        for key in ('m_ChunkedTransfer','m_UseCrcForCachedBundles','m_ClearOtherCachedVersionsWhenLoaded'):
            if type(options[key]) is not bool:fail('Invalid native request boolean')
        for key in ('m_Timeout','m_RedirectLimit','m_RetryCount','m_AssetLoadMode'):
            if type(options[key]) is not int or not -1<=options[key]<=65535:fail('Invalid native request integer')
        return Target('',ordinal,offset,length_offset,json_offset,size,options['m_Crc'],options['m_BundleSize'])

    def targets(self,names):
        if type(names) not in (tuple,list) or len(names)>256 or any(type(n) is not str or not re.fullmatch('[A-Za-z0-9_().-]{1,512}\\.bundle',n) for n in names) or len(set(names))!=len(names):
            fail('Expected bounded exact native bundle basenames')
        from dataclasses import replace
        declared=self.value.get('m_ResourceProviderData')
        if type(declared) is not list or not 1<=len(declared)<=128:fail('Native resource provider declarations are missing')
        matching=[p for p in declared if type(p) is dict and p.get('m_Id')==PROVIDER]
        if (len(matching)!=1 or matching[0].get('m_Data')!='' or matching[0].get('m_ObjectType')!={'m_AssemblyName':ASSEMBLY,'m_ClassName':PROVIDER}):
            fail('Native AssetBundleProvider implementation declaration changed')
        wanted=set(names);found={}
        for ordinal,row in enumerate(self.rows):
            path=self.ids[row[0]].replace('\\','/')
            if not path.startswith(PREFIX):continue
            name=path[len(PREFIX):]
            if name not in wanted:continue
            if self.providers[row[1]]!=PROVIDER:fail('Native bundle provider changed')
            kind=self.types[row[6]]
            if (type(kind) is not dict or kind.get('m_ClassName')!='UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource'
                    or kind.get('m_AssemblyName')!=ASSEMBLY):fail('Native bundle resource type changed')
            if name in found:fail('Native catalogue names this bundle more than once')
            target=self.option(ordinal)
            if any(i!=ordinal and other[4]==target.data_offset for i,other in enumerate(self.rows)):
                fail('Native request options are shared by another location')
            found[name]=replace(target,name=name)
        if set(found)!=wanted:fail('Native catalogue omits a required local bundle')
        return found

    def update(self,changes):
        try:changes=mapping(changes,256)
        except ValueError as error:raise GameAssetError('catalog','Unstable native catalogue update mapping') from error
        targets=self.targets(tuple(changes));extra=bytearray(self.extra);entries=bytearray(self.entries)
        for name,pair in changes.items():
            if type(pair) not in (tuple,list) or len(pair)!=2 or any(type(n) is not int for n in pair):fail('Expected exact native CRC and byte size')
            crc,size=pair;target=targets[name]
            if not 0<=crc<=0xFFFFFFFF or not 0<=size<=16*1024**3 or bool(crc)!=bool(target.crc):fail('Native CRC checks must retain their enabled state')
            if (crc,size)==(target.crc,target.size):continue
            original=self.extra[target.json_offset:target.json_offset+target.json_size].decode('utf-16le').encode('utf8')
            changed=number(number(original,'m_Crc',crc),'m_BundleSize',size).decode('utf8').encode('utf-16le')
            appended=self.extra[target.data_offset:target.length_offset]+pack('<i',len(changed))+changed
            if len(extra)+len(appended)>MAX_CATALOG:fail('Appended native options exceed their byte bound')
            pack_into('<i',entries,4+target.entry*28+16,len(extra));extra.extend(appended)
        if entries==self.entries:return self.raw
        updated=replaced(replaced(self.raw,'m_EntryDataString',base64.b64encode(entries).decode('ascii')),
                         'm_ExtraDataString',base64.b64encode(extra).decode('ascii'))
        after=type(self)(updated);checked=after.targets(tuple(changes))
        if not after.extra.startswith(self.extra):fail('Native extra-data prefix changed')
        for name,pair in changes.items():
            if (checked[name].crc,checked[name].size)!=tuple(pair):fail('Native option update failed fresh readback')
        for key,value in self.value.items():
            if key not in ('m_EntryDataString','m_ExtraDataString') and after.value.get(key)!=value:fail('An unrelated catalogue field changed')
        return updated
