# SPDX-License-Identifier: GPL-3.0-only
"""Detached prepare hook for the two-picture Clockwork logo installer."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
import os
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from scriptneko.game_patches.reader import hash_stream

from . import clockwork_logo_prepared as scope


DECODER_ENV='SCRIPTNEKO_CLOCKWORK_LOGO_TRUSTED_FFMPEG'
DECODER_SHA='1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'
MIB=1024**2


@contextmanager
def decoder_lease(check):
    tool=Path(os.environ.get(DECODER_ENV,''))
    scope.require(tool.is_absolute() and tool.name.casefold()=='ffmpeg.exe',
                  'Select the approved local MPEG-1 verification tool','decoder_unavailable')
    with ExitStack() as held:
        try:
            handle=held.enter_context(open_readonly(tool.parent,tool.name,prevent_changes=True))
            scope.require(hash_stream(handle,128*MIB,check)['sha256']==DECODER_SHA,
                          'The Clockwork MPEG-1 verification binary differs','decoder_unavailable')
        except (OSError,GameLibraryPathError) as error:
            raise GameAssetError('decoder_unavailable','The approved Clockwork MPEG-1 verifier is unavailable') from error
        yield tool


def decoded(tool,path,out,check):
    args=('-v','error','-nostdin','-xerror','-protocol_whitelist','file','-threads','2','-f','mpeg','-copyts',
          '-i',path,'-map','0:v:0','-map','0:a:0','-fps_mode','passthrough','-enc_time_base:v','demux',
          '-c:v','rawvideo','-c:a','copy','-threads:v','1','-f','framehash','-hash','sha256','pipe:1')
    raw=trace(tool,args,out,check,maximum=MIB)
    head=tuple(row for row in raw.splitlines() if row.startswith(b'#'))
    scope.require(b'#dimensions 0: 1280x720' in head and b'#tb 0: 1/90000' in head,
                  'Clockwork logo native frame geometry or clock differs')
    rows=[tuple(field.strip() for field in row.split(b',')) for row in raw.splitlines() if not row.startswith(b'#')]
    scope.require(all(len(row)==6 and row[0] in (b'0',b'1') and len(row[5])==64 for row in rows),
                  'Clockwork logo native frame table differs')
    video=[row for row in rows if row[0]==b'0']
    audio=[row for row in rows if row[0]==b'1']
    scope.require(len(video)==211 and len(audio)==294,'Clockwork logo native stream counts differ')
    return head,video,audio


def compare(before,after):
    old_shape,old_video,old_audio=before
    new_shape,new_video,new_audio=after
    scope.require(old_shape==new_shape and old_audio==new_audio
                  and len(old_video)==len(new_video)==211
                  and all(a[:-1]==b[:-1] for a,b in zip(old_video,new_video,strict=True))
                  and tuple(i for i,(a,b) in enumerate(zip(old_video,new_video,strict=True)) if a[-1]!=b[-1])==scope.FRAMES,
                  'The prepared logo alters other frames, audio or native timestamps')


def temporal_references(stock,result,ranges):
    old=b''.join(stock[start:start+count] for start,count in ranges)
    new=b''.join(result[start:start+count] for start,count in ranges)
    offsets=(0,33_333)
    for offset in offsets:
        native,edited=old[offset:offset+8],new[offset:offset+8]
        scope.require(native[:4]==edited[:4]==b'\x00\x00\x01\x00'
                      and int.from_bytes(native[4:8],'big')>>19==int.from_bytes(edited[4:8],'big')>>19
                      and (int.from_bytes(edited[4:8],'big')>>19)&7==3,
                      'The prepared logo changes its native B-picture order or kind')


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,check):
    if not scope.matches(profile):
        yield outputs,extras
        return
    ranges=scope.RANGES
    upload=scope.selects(plan,extras,lambda:profile)
    scope.require(upload is not None,'Supply the prepared two-picture Clockwork logo envelope')
    original={row['name']:row for row in outputs}
    scope.require(len(original)==len(outputs)==2 and original.keys()==scope.BASELINES.keys(),
                  'Capture both exact Clockwork logo outputs','lineage')
    for path,(size,pin) in scope.BASELINES.items():
        row=original[path]
        scope.require((row['size'],row['sha256'])==(size,pin),
                      'The Clockwork prepared logo conflicts with another native change','conflict')
    with TemporaryDirectory(dir=scratch,prefix='sn-clockwork-mpeg1-logo-') as name, decoder_lease(check) as tool:
        room=Path(name)
        mce,edited=room/'logo.mce',room/'prepared.mpg'
        checked_copy(upload['source'],mce,{key:upload[key] for key in ('size','sha256')},
                     scope.ENVELOPE_SIZE,check,code='upload_changed')
        stock,companion=(Path(originals[n]) for n in (scope.FILM,scope.ALTERNATE))
        with (open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as before,
              open_readonly(companion.parent,companion.name,prevent_changes=True,writable_parents=True) as sibling):
            scope.require(hash_stream(sibling,scope.SIBLING_SIZE,check)=={'size':scope.SIBLING_SIZE,'sha256':scope.ALTERNATE_PIN},
                          'The original Clockwork WMV companion changed','source_changed')
            raw=before.read(scope.SIZE+1)
            revised=scope.assemble(raw,mce.read_bytes(),ranges)
            temporal_references(raw,revised,ranges)
            with edited.open('xb') as target:
                target.write(revised)
            compare(decoded(tool,stock,room/'stock.txt',check),decoded(tool,edited,room/'revised.txt',check))
        with edited.open('rb') as output:
            evidence=hash_stream(output,scope.SIZE,check)
        replacement=original[scope.FILM]|evidence|{'path':edited,scope.SPANS:ranges}
        yield [replacement if row['name']==scope.FILM else row for row in outputs],[]


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with previous as (outputs, extras):
        with prepare(profile, plan, outputs, originals, extras, scratch, check) as ready:
            yield ready
