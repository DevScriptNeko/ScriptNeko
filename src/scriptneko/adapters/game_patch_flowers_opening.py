# SPDX-License-Identifier: GPL-3.0-only
"""Admission of a prepared FLOWERS Spring movie in a native patch release."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


FILE='video.iga'
SIZE=147234850
SHA='f36f4a25fce030b2187da04180f8da139defa11e22e912140fe6f979d1e3f4e5'
CODEC='vn_innocent_grey:flowers-spring-opening'
DISPLAY_EDITABLE=((178,584),(2497,2947))
SUPPORTED={('profile_flowers_printemps_localization:windows-steam-452440-iga-opening-en-v2', '1.1.0'): ('vn_innocent_grey:flowers-spring-opening', ((178, 584), (2497, 2947))), ('profile_flowers_printemps_localization:windows-steam-452440-iga-opening-en-v3', '1.2.0'): ('vn_innocent_grey:flowers-spring-opening-v2', ((178, 584), (2108, 2182), (2497, 2965))), ('profile_flowers_printemps_localization:windows-steam-452440-iga-opening-en-v4', '1.3.0'): ('vn_innocent_grey:flowers-spring-opening-v3', ((178, 584), (2108, 2182), (2497, 3091))), ('profile_flowers_printemps_localization:windows-steam-452440-iga-opening-en-v5', '1.4.0'): ('vn_innocent_grey:flowers-spring-opening-v4', ((178, 584), (860, 1256), (1577, 1588), (1611, 2002), (2002, 2268), (2268, 2280), (2280, 2397), (2397, 2448), (2470, 3091)))}
DECODER_ENV='SCRIPTNEKO_FLOWERS_TRUSTED_FFMPEG'
DECODER_SHA='1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'


def match_flowers_movie(plan, extras):
    stock = next((row for row in plan['files'] if row['name']==row['path']==FILE
                  and row['sha256']==SHA and row['size']==SIZE),None)
    if stock is None:
        return None
    upload=next((item for item in extras if item['path'].casefold()==FILE),None)
    if upload is not None and (upload['path']!=FILE or upload['size']!=SIZE):
        raise GameAssetError('invalid','The prepared FLOWERS opening must keep the exact video.iga path and byte length')
    return upload


@contextmanager
def trusted_decoder(check):
    value=os.getenv(DECODER_ENV)
    executable=Path(value) if value else None
    if executable is None or not executable.is_absolute() or executable.suffix.lower()!='.exe':
        raise GameAssetError('decoder_unavailable','The optional pinned FLOWERS offline media decoder is unavailable')
    with open_readonly(executable.parent,executable.name,prevent_changes=True) as binary:
        if hash_stream(binary,128*1024**2,checkpoint=check)['sha256']!=DECODER_SHA:
            raise GameAssetError('decoder_unavailable','The configured FLOWERS decoder is not pinned')
        yield executable


def decode_trace(executable, movie, log, check):
    argv=[executable,'-xerror','-err_detect','explode','-v','error','-nostdin','-copyts',
          '-protocol_whitelist','file','-f','mpeg','-threads','4','-i',movie,
          '-map','0:v:0','-map','0:a:0','-fps_mode','passthrough','-enc_time_base:v','demux',
          '-c:v','rawvideo','-threads:v','1','-c:a','pcm_s16le','-f','framehash','-hash','sha256','pipe:1']
    with log.open('xb') as out, subprocess.Popen(argv,cwd=executable.parent,stdin=subprocess.DEVNULL,
            stdout=out,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as process:
        expire=monotonic()+180
        try:
            while process.poll() is None:
                check()
                if monotonic()>=expire or log.stat().st_size>2*1024**2:
                    raise GameAssetError('decoder_timeout','The offline FLOWERS decode exceeded its validation budget')
                try:
                    process.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
            if process.returncode:
                raise GameAssetError('invalid','Prepared FLOWERS opening failed strict offline MPEG decoding')
        finally:
            if process.poll() is None:
                process.kill()
    return log.read_bytes().splitlines()


def compare_traces(original,edited,display=DISPLAY_EDITABLE):
    def streams(rows):
        video,audio,header=[],[],[]
        for row in rows:
            if row.startswith(b'#'):
                header.append(row)
                continue
            fields=[item.strip() for item in row.split(b',')]
            if len(fields)!=6 or fields[0] not in (b'0',b'1'):
                raise GameAssetError('invalid','The decoded MPEG frame trace is malformed')
            (video if fields[0]==b'0' else audio).append(fields)
        return video,audio,header
    old,old_audio,old_header=streams(original)
    new,new_audio,new_header=streams(edited)
    if (len(old)!=3197 or len(new)!=len(old) or old_audio!=new_audio
            or old_header!=new_header or len(old_audio)!=4441):
        raise GameAssetError('invalid','Prepared opening changed the decoded media stream or audio trace')
    for frame,(left,right) in enumerate(zip(old,new,strict=True)):
        bounded=any(low<=frame<high for low,high in display)
        if left[:-1]!=right[:-1] or not bounded and left[-1]!=right[-1]:
            raise GameAssetError('invalid','Prepared opening changed decoded clocks or pixels outside its qualified picture ranges')


@contextmanager
def prepare_flowers_release(runtime,profile,plan,outputs,originals,extras,release_root,check):
    candidate=match_flowers_movie(plan,extras)
    if candidate is None:
        yield outputs,extras
        return
    identity=(profile['profile_id'],profile['version'])
    registered=SUPPORTED.get(identity)
    sources=[row for row in profile['sources'] if row['name']==FILE]
    if registered is None or len(sources)!=1 or sources[0]['archive']['codec_id']!=registered[0]:
        raise GameAssetError('lineage','Prepared opening requires a qualified frozen FLOWERS profile')
    codec_id,display=registered
    native=next(row for row in outputs if row['name']==FILE)
    if (native['size'],native['sha256'])!=(SIZE,SHA):
        raise GameAssetError('conflict','The prepared opening would overwrite a changed native export')
    stock,upload=Path(originals[FILE]),Path(candidate['source'])
    with trusted_decoder(check) as executable, TemporaryDirectory(dir=release_root,prefix='flowers-opening-') as temporary:
        room=Path(temporary)
        final=room/FILE
        with (open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as original,
              open_readonly(upload.parent,upload.name,prevent_changes=True,writable_parents=True) as supplied,
              final.open('xb') as snapshot):
            expected={'size':SIZE,'sha256':candidate['sha256']}
            if hash_stream(supplied,SIZE,checkpoint=check)!=expected:
                raise GameAssetError('upload_changed','The prepared FLOWERS archive changed after upload')
            supplied.seek(0)
            while block:=supplied.read(1024**2):
                check()
                snapshot.write(block)
            supplied.seek(0)
            before,after=room/'stock.mpg',room/'prepared.mpg'
            with runtime.plugins.operation('vn_innocent_grey',invocation=_scope()) as context:
                context.archive_codecs[codec_id].verify_prepared(original,supplied,before,after,check)
        first=decode_trace(executable,before,room/'stock.hash',check)
        second=decode_trace(executable,after,room/'prepared.hash',check)
        compare_traces(first,second,display)
        with final.open('rb') as verified:
            if hash_stream(verified,SIZE,checkpoint=check)!=expected:
                raise GameAssetError('upload_changed','The release-owned FLOWERS archive copy changed')
        yield [{**row,'path':final,**expected} if row is native else row for row in outputs], [row for row in extras if row is not candidate]
