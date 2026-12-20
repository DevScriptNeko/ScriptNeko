# SPDX-License-Identifier: GPL-3.0-only
"""Strict stock-relative patch transport for the private NORCO wider English profile."""

from gzip import GzipFile
from hashlib import sha256
import json
from pathlib import Path
from struct import pack,unpack

from scriptneko.game_patches import midblock_window as mid
from scriptneko.game_patches import delta
from scriptneko.game_patches import short_resize_stock_delta as resize, short_stock_delta as short
from scriptneko.game_patches.delta_shifted_xor import encode as shifted, exact
from scriptneko.game_patches.errors import PatchError


PROFILE=('profile_norco_en_locale:windows-local-english-story-resources-stock-only','1.6.2')
SCOPE_SHA='c722f4fd1bd7cf93c3c54522f13cb58b372a35e7cf7340cfed523d482e8d5584'
ROSTER=Path(__file__).with_name('norco_english_stock_roster.json').read_bytes()
if sha256(ROSTER).hexdigest()!=SCOPE_SHA:
    raise ValueError('The NORCO English physical stock roster changed')
STOCK=json.loads(ROSTER)
APPEND_LIMIT=256*1024**2
BLOCK=delta.BLOCK


def applies(profile):
    return (profile.get('profile_id'),profile.get('version')) in (PROFILE,
        ('profile_norco_en_locale:windows-local-english-authored-resource-controls', '1.6.3'),
        ('profile_norco_en_locale:windows-local-english-reviewed-display-controls', '1.6.4'),
        ('profile_norco_en_locale:windows-local-english-reviewed-text-and-loose-logo', '1.7.0'),
        ('profile_norco_en_locale:windows-local-english-with-save-logo-and-authored-credit-roles', '1.8.1'),
        ('profile_norco_en_locale:windows-local-english-optional-transition-caption', '1.8.2'))


ICON_PROFILE = ('profile_norco_en_locale:windows-local-english-reviewed-text-and-loose-logo', '1.7.0')
ICON_NAME = 'norco_Data/StreamingAssets/SaveIcon.png'
ICON_STOCK = {'size': 68095, 'sha256': 'f21f2b32416fc74adac096ef04b64481b86785c1ebe21da460d02cd96b200f52'}


CREDIT_PROFILE = ('profile_norco_en_locale:windows-local-english-with-save-logo-and-authored-credit-roles', '1.8.1')
CREDIT_SOURCE = 'norco_Data/level19'
CREDIT_STOCK_ROW = (261560, '8d12b049dbd8af1e66f217953faa332454b9c5ed80c1e3f49577b3468a530e53', 34496)


OPTIONAL_TRANSITION = ('profile_norco_en_locale:windows-local-english-optional-transition-caption', '1.8.2')
TRANSITION_SOURCE = 'norco_Data/level129'
TRANSITION_ROW = (8232, '58f6324295243698f09794310c9feccc611df508d47de6e4798f4b024634535a', 4096)


def identity(name,path,original,profile):
    recipe=(profile.get('profile_id'),profile.get('version'))
    if name==TRANSITION_SOURCE and recipe==OPTIONAL_TRANSITION:
        if path!=name or original!={'size':TRANSITION_ROW[0],'sha256':TRANSITION_ROW[1]}:
            raise PatchError('source_changed')
        return TRANSITION_ROW
    if name==CREDIT_SOURCE and recipe in (CREDIT_PROFILE,OPTIONAL_TRANSITION):
        if path!=name or original!={'size':CREDIT_STOCK_ROW[0],'sha256':CREDIT_STOCK_ROW[1]}:
            raise PatchError('source_changed')
        return CREDIT_STOCK_ROW
    if name==ICON_NAME and recipe in (ICON_PROFILE,CREDIT_PROFILE,OPTIONAL_TRANSITION):
        if path!=name or original!=ICON_STOCK:
            raise PatchError('source_changed')
        return original['size'],original['sha256'],0
    row=STOCK.get(name)
    if name!=path or row is None or original!={'size':row[0],'sha256':row[1]}:
        raise PatchError('source_changed')
    return row


def widths(baseline,target):
    if baseline<BLOCK or target<BLOCK:
        raise PatchError('invalid_outputs')
    commands=target//BLOCK
    whole,rest=divmod(target,commands)
    if whole+bool(rest)>min(delta.CHUNK,baseline):
        raise PatchError('limit')
    return commands,whole,rest


def dialect(profile,name,path,original,target):
    if not applies(profile):
        return None
    size,_,_=identity(name,path,original,profile)
    if original==target:
        return None
    changed=target['size']
    if name==ICON_NAME:
        if not mid.valid_sizes(size,changed):
            raise PatchError('invalid_outputs')
        return mid.ALGORITHM
    if type(changed) is not int or not size<=changed<=min(size+APPEND_LIMIT,delta.MAX_BYTES):
        raise PatchError('invalid_outputs')
    if size<BLOCK:
        if changed==size:
            return short.ALGORITHM
        if resize.valid_sizes(size,changed):
            return resize.ALGORITHM
        raise PatchError('limit')
    if mid.valid_sizes(size,changed):
        return mid.ALGORITHM
    widths(size,changed)
    return delta.ALGORITHM


def resource(profile,plan):
    if not applies(profile):
        return False
    for item in plan['files']:
        identity(item['name'],item['path'],{key:item[key] for key in ('size','sha256')},profile)
    return True


def unchanged_body(original,target,before,after,offset,check):
    if offset:
        header_a,header_b=(exact(item,0,48) for item in (original,target))
        first=unpack('>QQQ',header_a[24:])
        second=unpack('>QQQ',header_b[24:])
        if (header_a[:24]!=header_b[:24] or unpack('>II',header_a[8:16])!=(22,0)
                or first!=(before,offset,0) or second!=(after,offset,0)):
            raise PatchError('output_changed')
    for position in range(offset,before,delta.CHUNK):
        check()
        count=min(before-position,delta.CHUNK)
        if exact(original,position,count)!=exact(target,position,count):
            raise PatchError('output_changed')


def balanced(original,target,output,before,after,check):
    count,width,remainder=widths(before,after)
    original_hash=sha256()
    for start in range(0,before,delta.CHUNK):
        check()
        original_hash.update(exact(original,start,min(delta.CHUNK,before-start)))
    resulting=sha256()
    position=copied=xored=0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(delta.MAGIC+pack('<QQ',before,after))
        for index in range(count):
            check()
            size=width+int(index<remainder)
            start=min(position,before-size)
            old=exact(original,start,size)
            new=exact(target,position,size)
            resulting.update(new)
            if size==BLOCK and old==new:
                wire.write(b'C'+pack('<QI',start,size))
                copied+=size
            else:
                wire.write(b'X'+pack('<QI',start,size))
                wire.write(delta._xor(old,new))
                xored+=size
            position+=size
        wire.write(b'E')
    if position!=after:
        raise PatchError('output_changed')
    return {'original_sha256':original_hash.hexdigest(),'output_sha256':resulting.hexdigest(),
            'stock_copy_bytes':copied,'stock_xor_bytes':xored,'literal_bytes':0}


def write(profile,item,original,target,wire,checkpoint=None,progress=None):
    before,after=item['original'],item['output']
    algorithm=dialect(profile,item['name'],item['path'],before,after)
    if algorithm is None or item['payload']['algorithm']!=algorithm:
        raise PatchError('invalid_outputs')
    check=checkpoint or (lambda:None)
    check()
    width,next_width=before['size'],after['size']
    if original.seek(0,2)!=width:
        raise PatchError('source_changed')
    if target.seek(0,2)!=next_width:
        raise PatchError('output_changed')
    start=0
    if item['name']!=ICON_NAME:
        start=identity(item['name'],item['path'],before,profile)[2]
        unchanged_body(original,target,width,next_width,start,check)
    if algorithm==delta.ALGORITHM:
        last_width=next_width if next_width<2*BLOCK else BLOCK+next_width%BLOCK
        if last_width<=width:
            result=shifted(original,target,wire,width,next_width,((start,start,width-start),),check)
        else:
            result=balanced(original,target,wire,width,next_width,check)
    else:
        codec={resize.ALGORITHM:resize,short.ALGORITHM:short,mid.ALGORITHM:mid}[algorithm]
        old,new=exact(original,0,width),exact(target,0,next_width)
        evidence=sha256(old).hexdigest(),sha256(new).hexdigest()
        if evidence!=(before['sha256'],after['sha256']):
            raise PatchError('source_changed')
        body=codec.encode(old,new)
        check()
        if wire.write(body)!=len(body):
            raise PatchError('invalid_outputs')
        result={'original_sha256':evidence[0],'output_sha256':evidence[1],'literal_bytes':0}
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(
            before['sha256'],after['sha256'],0):
        raise PatchError('output_changed')
    if progress:
        progress(next_width)
    return result
