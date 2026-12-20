# SPDX-License-Identifier: GPL-3.0-only
"""Prepare a local DDS replacement for the witnessed Raging Loop reflection."""

from contextlib import contextmanager
from gzip import GzipFile
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK, MAGIC, _xor
from scriptneko.game_patches.errors import PatchError


UPLOAD = 'scriptneko-raging-loop-reflection/level1.dds'
SCENE = 'ragingloop_Data/level1'
SIDECAR = SCENE + '.resS'
STOCK = {
    SCENE:{'size':6464,'sha256':'df962faedde486c4bca5b5a1c9d15490740c13bcec6c4e4b6fd1327049f6bc36'},
    SIDECAR:{'size':131232,'sha256':'5da9c56e0e70b38e558e0e824366fbecf1a9f58cc0bc4f89bb8353cf7116a71e'},
}
PROFILES = frozenset((f'profile_raging_loop_combined:steam-windows-648100-4422698-{locale}-mixed-hdr-reflection','1.3.0')
                     for locale in ('en','ja')) | frozenset(
                         (f'profile_raging_literals:steam-648100-{locale}', '1.0.0') for locale in ('en', 'ja'))
SIZE = STOCK[SIDECAR]['size']
DDS_HEADER = 148
BC6H_MODES = frozenset((0,1,2,3,6,7,10,11,14,15,18,22,26,30))


def require(value, message, code='invalid'):
    if not value:
        raise GameAssetError(code,message)


def identity(profile):
    return profile.get('profile_id'),profile.get('version')


def selection(plan, uploads, lookup):
    scoped = [row for row in uploads if row['path'].partition('/')[0].casefold()==UPLOAD.partition('/')[0]]
    if not scoped:
        return None
    require(len(scoped)==1 and scoped[0]['path']==UPLOAD and scoped[0]['size']==DDS_HEADER+SIZE,
            'Choose the single qualified Raging Loop reflection DDS')
    require(identity(lookup()) in PROFILES,'Choose a Raging Loop recipe with prepared HDR reflection','lineage')
    originals = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    require(all({key:originals.get(name,{}).get(key) for key in pin}==pin for name,pin in STOCK.items()),
            'The exact scene and reflection source files must both be captured','lineage')
    return scoped[0]


def read_exact(path, size, pin, check):
    check()
    with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as stream:
        raw = stream.read(size+1)
    require(len(raw)==size and sha256(raw).hexdigest()==pin,'A captured reflection input changed','source_changed')
    return raw


def parse(dds):
    require(len(dds)==DDS_HEADER+SIZE and dds[:4]==b'DDS ','Invalid prepared reflection DDS extent or signature')
    header = unpack_from('<36I',dds,4)
    require(header[0]==124 and header[1]&0xA1007==0xA1007 and not header[1]&0x800000
            and header[2:7]==(128,128,16384,0,8) and header[18:21]==(32,4,int.from_bytes(b'DX10','little'))
            and header[26]&0x401008==0x401008 and header[27]==0xFE00 and not any(header[28:31])
            and header[31:35]==(95,3,4,1) and header[35] in (0,3),
            'Reflection DDS must use unsigned BC6H, six 128 × 128 faces, and eight mip levels')
    return dds[DDS_HEADER:]


def validate_modes(stock, changed):
    require(stock!=changed,'The prepared reflection matches the original','conflict')
    for offset in range(0,SIZE,16):
        if stock[offset:offset+16] == changed[offset:offset+16]:
            continue
        low = changed[offset]&3
        mode = low if low<2 else changed[offset]&31
        require(mode in BC6H_MODES,'The prepared reflection contains a reserved BC6H block mode')


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    upload = selection(plan, extras, lambda:profile)
    if upload is None:
        yield outputs,extras
        return
    by_name = {row['name']:row for row in outputs}
    require(all({key:by_name.get(name,{}).get(key) for key in pin}==pin for name,pin in STOCK.items()),
            'The prepared DDS would replace a modified native scene or reflection','conflict')
    scene = STOCK[SCENE]
    read_exact(Path(originals[SCENE]),scene['size'],scene['sha256'],check)
    stock = read_exact(Path(originals[SIDECAR]),SIZE,STOCK[SIDECAR]['sha256'],check)
    pixels = parse(read_exact(Path(upload['source']),upload['size'],upload['sha256'],check))
    validate_modes(stock,pixels)
    with TemporaryDirectory(dir=scratch,prefix='sn-raging-reflection-') as folder:
        target = Path(folder)/'level1.resS'
        target.write_bytes(pixels)
        row = dict(by_name[SIDECAR],path=target,sha256=sha256(pixels).hexdigest())
        yield [row if item['name']==SIDECAR else item for item in outputs], [item for item in extras if item is not upload]


def applies(profile, name, path, original):
    return identity(profile) in PROFILES and name==path==SIDECAR and all(original.get(key)==value for key,value in STOCK[SIDECAR].items())


def write_delta(original,target,output,before,after,checkpoint):
    checkpoint()
    original.seek(0)
    target.seek(0)
    stock,pixels = original.read(SIZE+1),target.read(SIZE+1)
    if before != STOCK[SIDECAR] or len(stock)!=SIZE or sha256(stock).hexdigest()!=before['sha256']:
        raise PatchError('source_changed')
    if after != {'size':SIZE,'sha256':sha256(pixels).hexdigest()} or len(pixels)!=SIZE:
        raise PatchError('output_changed')
    validate_modes(stock,pixels)
    copied,xored = 0,0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',SIZE,SIZE))
        for offset,end in ((0,BLOCK),(BLOCK,SIZE)):
            checkpoint()
            base,changed = stock[offset:end],pixels[offset:end]
            if end-offset==BLOCK and base==changed:
                wire.write(b'C'+pack('<QI',offset,BLOCK))
                copied += BLOCK
            else:
                wire.write(b'X'+pack('<QI',offset,end-offset)+_xor(base,changed))
                xored += end-offset
        wire.write(b'E')
    return dict(original_sha256=before['sha256'],output_sha256=after['sha256'],
                stock_copy_bytes=copied,stock_xor_bytes=xored,literal_bytes=0)
