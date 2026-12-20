# SPDX-License-Identifier: GPL-3.0-only
"""Bound the cumulative Mermaid transport to its exact 44 physical carriers."""

from collections import defaultdict
from hashlib import sha256
from struct import unpack_from

from . import delta, mermaid_compact_delta as compact, midblock_window as mid
from . import short_resize_stock_delta as resize, short_stock_delta as short
from .delta_shifted_xor import encode as shifted, exact
from .errors import PatchError
from .mermaid_full_roster import STOCK
from .norco_full_stock_delta import balanced

PROFILE = ('profile_mermaid_native:en-native-v8-cumulative-stills-and-storyteller', '1.8.1')
BASE = 'PARANORMASIGHT_2_Data/'
LIMIT = 48 * 1024**2


def require(value, code='invalid_outputs'):
    if not value:
        raise PatchError(code)


LOCALIZED = {('profile_mermaid_native:ja-native-v8-cumulative-stills-and-storyteller', '1.8.2'): ('ja',
                                                                                      'StreamingAssets/aa/StandaloneWindows64/localization-string-tables-japanese(ja)_assets_all.bundle',
                                                                                      2128,
                                                                                      '61ccbd91bfad58305e74fd2931f54454efbc45d41363f3a3b358a5c28870f79a'),
 ('profile_mermaid_native:zh-hans-native-v8-cumulative-stills-and-storyteller', '1.8.2'): ('zh-Hans',
                                                                                           'StreamingAssets/aa/StandaloneWindows64/localization-string-tables-chinese(simplified)(zh-hans)_assets_all.bundle',
                                                                                           2159,
                                                                                           'af0f82c934b69c71f8960087b29e9a4a253d9f0d959a7ebd76a15d4352ac3316'),
 ('profile_mermaid_native:zh-hant-native-v8-cumulative-stills-and-storyteller', '1.8.2'): ('zh-Hant',
                                                                                           'StreamingAssets/aa/StandaloneWindows64/localization-string-tables-chinese(traditional)(zh-hant)_assets_all.bundle',
                                                                                           2160,
                                                                                           '438907456753ebd32733dcfe8133ff9f4c0d46441afbff219896f516957f7f45')}


def language_for(profile):
    key = profile.get('profile_id'), profile.get('version')
    if all(isinstance(part, str) for part in key):
        locale = {('profile_mermaid_native:en-native-v8-local-speaker-paths', '1.8.3'): 'en', ('profile_mermaid_native:ja-native-v8-local-speaker-paths', '1.8.3'): 'ja', ('profile_mermaid_native:zh-hans-native-v8-local-speaker-paths', '1.8.3'): 'zh-Hans', ('profile_mermaid_native:zh-hant-native-v8-local-speaker-paths', '1.8.3'): 'zh-Hant'}.get(key)
        if locale:
            require(tuple(profile.get('source_locales', ())) == (locale,))
            return locale
    if all(isinstance(part, str) for part in key):
        locale = {('profile_mermaid_native:en-native-v9-numeric-speaker-paths', '1.8.4'): 'en', ('profile_mermaid_native:ja-native-v9-numeric-speaker-paths', '1.8.4'): 'ja', ('profile_mermaid_native:zh-hans-native-v9-numeric-speaker-paths', '1.8.4'): 'zh-Hans', ('profile_mermaid_native:zh-hant-native-v9-numeric-speaker-paths', '1.8.4'): 'zh-Hant'}.get(key)
        if locale:
            require(tuple(profile.get("source_locales", ())) == (locale,))
            return locale
    if key[1] == "1.8.5" and isinstance(key[0], str):
        locale = {
            'profile_mermaid_native:en-native-v10-speaker-routes': 'en',
            'profile_mermaid_native:ja-native-v10-speaker-routes': 'ja',
            'profile_mermaid_native:zh-hans-native-v10-speaker-routes': 'zh-Hans',
            'profile_mermaid_native:zh-hant-native-v10-speaker-routes': 'zh-Hant',
        }.get(key[0])
        if locale:
            require(tuple(profile.get("source_locales", ())) == (locale,))
            return locale
    if key == PROFILE:
        return 'en'
    if not all(isinstance(value, str) for value in key) or key not in LOCALIZED:
        return None
    language = LOCALIZED[key][0]
    require(tuple(profile.get('source_locales', ())) == (language,))
    return language


def roster(language):
    if language=='en':
        return STOCK
    entries=[entry for entry in LOCALIZED.values() if entry[0]==language]
    require(len(entries)==1)
    _,path,width,pin=entries[0]
    data={name:spec for name,spec in STOCK.items() if not name.endswith('localization-string-tables-english(en)_assets_all.bundle')}
    data[path]=(width,pin,None)
    require(len(data)==len(STOCK))
    return data


def selected(profile, plan):
    language=language_for(profile)
    if language is None:
        return False
    stock=roster(language)
    require(len(plan['files'])==len(stock))
    require({item['name'] for item in plan['files']}=={BASE+name for name in stock})
    for item in plan['files']:
        scope(item['name'], item['path'], item, language)
    return True


def scope(name, path, original, language='en'):
    require(type(name) is str and name==path and name.startswith(BASE))
    row = roster(language).get(name[len(BASE):])
    require(row is not None and (original['size'],original['sha256'])==row[:2], 'source_changed')
    return row


def dialect(name, path, original, target, language='en'):
    width, _, _ = scope(name,path,original,language)
    new = target['size']
    if original==target:
        return None
    require(type(new) is int and 0<new<=width+LIMIT)
    if width<delta.BLOCK:
        if width==new:
            return short.ALGORITHM
        require(resize.valid_sizes(width,new))
        return resize.ALGORITHM
    if mid.valid_sizes(width,new):
        return mid.ALGORITHM
    require(new>=delta.BLOCK)
    return delta.ALGORITHM


def dialects(plan, outputs, language='en'):
    return {selected for row in plan['files'] if (selected := dialect(
        row['name'],row['path'],{key:row[key] for key in ('size','sha256')},
        {key:outputs[row['name']][key] for key in ('size','sha256')}, language)) is not None}


def extend(spans, source, target, count):
    if spans and (spans[-1][0]+spans[-1][2],spans[-1][1]+spans[-1][2])==(source,target):
        a,b,length = spans[-1]
        spans[-1] = a,b,length+count
    else:
        spans.append((source,target,count))


def aligned(original,target,width,new,check):
    spans = []
    for pos in range(0,min(width,new),delta.BLOCK):
        check()
        count = min(delta.BLOCK,min(width,new)-pos)
        if exact(original,pos,count)==exact(target,pos,count):
            extend(spans,pos,pos,count)
    return spans


def container(stream,offset,size):
    from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec,VARIANT
    from plugins.vn_unity_container.offset_archive import BoundedSlice

    header = exact(stream,offset,min(160,size-offset))
    require(header.startswith(b'UnityFS\0'),'output_changed')
    end = header.find(b'\0',12,76)
    end = header.find(b'\0',end+1,140) if end>=0 else -1
    require(end>=0 and end+21<=len(header),'output_changed')
    length, = unpack_from('>Q',header,end+1)
    require(40<=length<=size-offset and 0<=size-offset-length<4,'output_changed')
    require(exact(stream,offset+length,size-offset-length)==bytes(size-offset-length),'output_changed')
    codec = PlainUnityFSArchiveCodec()
    return codec._inspect(BoundedSlice(stream,offset,length),{'variant':VARIANT},private_node_limit=1024**3).state


def bundle_spans(original,target,offset,width,new,check):
    from plugins.vn_unity_container.mermaid_compact_en import same_nodes

    before,after = container(original,offset,width),container(target,offset,new)
    require(same_nodes(before,after),'output_changed')
    require(exact(original,0,offset)==exact(target,0,offset),'output_changed')
    candidates = defaultdict(list)
    for block in before.blocks:
        check()
        source = offset+block.physical
        signature = (block.expanded,block.flags,sha256(exact(original,source,block.stored)).digest())
        candidates[signature].append(source)
    spans = [(0,0,offset)] if offset else []
    for block in after.blocks:
        check()
        position = offset+block.physical
        data = exact(target,position,block.stored)
        signature = (block.expanded,block.flags,sha256(data).digest())
        found = candidates.get(signature)
        if found:
            source = min(found,key=lambda value:abs(value-position))
            require(exact(original,source,block.stored)==data,'output_changed')
            extend(spans,source,position,block.stored)
    return spans


def write(original,target,output,item,checkpoint=None,progress=None,language='en'):
    from plugins.vn_unity_container.mermaid_compact_en import LOCALE,IMAGE
    from scriptneko.sdk import GameAssetError

    before,after = item['original'],item['output']
    name = item['name']
    width,stock_pin,offset = scope(name,item['path'],before,language)
    algorithm = dialect(name,item['path'],before,after,language)
    require(algorithm and item['payload']['algorithm']==algorithm)
    check = checkpoint or (lambda:None)
    new,target_pin = after['size'],after['sha256']
    require(original.seek(0,2)==width,'source_changed')
    require(target.seek(0,2)==new,'output_changed')
    start = output.tell()
    if algorithm!=delta.ALGORITHM:
        old,revised = exact(original,0,width),exact(target,0,new)
        require(sha256(old).hexdigest()==stock_pin,'source_changed')
        require(sha256(revised).hexdigest()==target_pin,'output_changed')
        encoder = {short.ALGORITHM:short.encode,resize.ALGORITHM:resize.encode,mid.ALGORITHM:mid.encode}[algorithm]
        output.write(encoder(old,revised))
        result = dict(original_sha256=stock_pin,output_sha256=target_pin,literal_bytes=0,
                      stock_copy_bytes=0,stock_xor_bytes=new)
    elif name==LOCALE:
        original.seek(0)
        target.seek(0)
        result = compact.write(original,target,output,item,check,None,language=language)
    else:
        spans = None
        if name==IMAGE:
            # Keep the original one-slot wire byte-for-byte when that is all the project edits.
            from plugins.vn_unity_container.mermaid_compact_en import copy_spans
            try:
                spans = copy_spans(name,original,target)
            except GameAssetError:
                spans = None
        if spans is None:
            spans = aligned(original,target,width,new,check) if offset is None else bundle_spans(original,target,offset,width,new,check)
        if spans and max(delta.BLOCK,new%delta.BLOCK+delta.BLOCK)<=width:
            result = shifted(original,target,output,width,new,spans,check)
        else:
            result = balanced(original,target,output,width,new,check)
    require(result['literal_bytes']==0 and result['original_sha256']==stock_pin and result['output_sha256']==target_pin,'output_changed')
    require(output.tell()-start<=LIMIT,'limit')
    if progress:
        progress(new)
    return result
