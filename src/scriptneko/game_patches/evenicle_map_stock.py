# SPDX-License-Identifier: GPL-3.0-only
"""Encode the exact Evenicle map edition against its local stock extents."""
from struct import unpack_from

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.reader import require

from plugins.vn_alicesoft_system4.map_archive import ARCHIVE_CONFIG, EvenicleMapArchive
from plugins.vn_alicesoft_system4.map_raster import png_chunks, png_pixels, qnt_pixels


PROFILE='profile_evenicle_localization:windows-steam-955560-ai2-afa2-extf-map-raster-v1','1.6.0'
MAP='Data/3DData.red'
STOCK_SIZE=299191221
STOCK='1eb2c1664af1a3d89723ba49e689fb9c05b4b2b37ae1385e07b67504346a3d2a'


def applies(profile,item):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE and item.get('name')==item.get('path')==MAP


def read_extent(stream,extent):
    stream.seek(extent.first)
    data=stream.read(extent.amount)
    require(len(data)==extent.amount,'output_changed')
    return data


def image_edit(before,after,suffix):
    if suffix=='png':
        stock,fresh=png_chunks(before),png_chunks(after)
        return stock[:-2]==fresh[:-2] and stock[-1]==fresh[-1] and png_pixels(before)[:2]==png_pixels(after)[:2]
    if suffix=='qnt':
        return (before[:36]==after[:36] and before[44:68]==after[44:68]
            and bool(unpack_from('<I',before,40)[0])==bool(unpack_from('<I',after,40)[0])
            and qnt_pixels(before)[:2]==qnt_pixels(after)[:2])
    return False


def spans(original,target,check):
    archive=EvenicleMapArchive()
    old=archive.inspect(original,ARCHIVE_CONFIG).state
    new=archive.inspect(target,ARCHIVE_CONFIG).state
    directory_a,directory_b=bytearray(old.directory),bytearray(new.directory)
    runs=[]
    changed=0
    for a,b in zip(old.physical,new.physical,strict=True):
        check()
        require((a.ordinal,a.directory_row,a.suffix)==(b.ordinal,b.directory_row,b.suffix),'output_changed')
        p=a.directory_row
        directory_a[p:p+8]=directory_b[p:p+8]=bytes(8)
        before,after=read_extent(original,a),read_extent(target,b)
        if before!=after:
            require(image_edit(before,after,a.suffix),'output_changed')
            changed+=1
            continue
        if runs and runs[-1][0]+runs[-1][2]==a.first and runs[-1][1]+runs[-1][2]==b.first:
            first,second,amount=runs[-1]
            runs[-1]=first,second,amount+a.amount
        else:
            runs.append((a.first,b.first,a.amount))
    require(directory_a==directory_b and changed>0 and bool(runs),'output_changed')
    return runs


def write(profile,item,original,target,destination,checkpoint=None):
    check=checkpoint or (lambda:None)
    require(applies(profile,item),'invalid_outputs')
    require(item['original']=={'size':STOCK_SIZE,'sha256':STOCK},'source_changed')
    copies=spans(original,target,check)
    result=encode(original,target,destination,STOCK_SIZE,item['output']['size'],copies,check)
    require(result['original_sha256']==STOCK,'source_changed')
    require(result['output_sha256']==item['output']['sha256'] and result['literal_bytes']==0,'output_changed')
    return result
