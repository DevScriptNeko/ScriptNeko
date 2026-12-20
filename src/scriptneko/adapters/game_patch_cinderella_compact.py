# SPDX-License-Identifier: GPL-3.0-only
"""Build a release-owned Cinderella RPA view from a sealed SDK delivery."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.profile_ids import canonical_profile_id
from .game_patch_cinderella_media import (ARCHIVE, ARCHIVE_CONFIG, ARCHIVE_SHA256, ARCHIVE_SIZE,
    ENTRY, GUARDS, MEMBER, MOVIE_SIZE, cinderella_movie_upload)
from .game_patch_cinderella_graft import copy_span, write_same_extent_movie
from .game_patch_cinderella_padded import write_extent_padded
from .game_patch_cinderella_packet_ranges import equal_outer_ranges, native_video_ranges
from .game_patch_cinderella_webm import MAX_MOVIE_BYTES, ORIGINAL, verify_cinderella_webm
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

DECODER_ENV = 'SCRIPTNEKO_CINDERELLA_TRUSTED_FFMPEG'
DECODER_PINS = {'1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'}
CHUNK = 1024**2
MAX_ARCHIVE = 16 * 1024**3
PADDED_PROFILE = ('profile_cinderella_localization:steam-windows-prepared-opening-groups-v4', '1.9.0')
PADDED_GOPS = frozenset((123, 154, 185, 402, 433, 464, 495, 526, 557, 588, 619, 650, 681, 712, 743, 1115, 1146, 1177, 1208, 1239, 1270, 1301, 1332, 1363, 1425, 1456, 1487, 1518, 1580, 1611, 1642, 1673, 1735, 1766, 1797, 1828, 2510, 2541, 2572, 2603, 2634, 2665, 2696, 2727, 2758, 2789, 2944, 2975, 3006, 3037))


@contextmanager
def trusted_decoder(checkpoint):
    name = os.environ.get(DECODER_ENV)
    executable = Path(name) if name else None
    if executable is None or not executable.is_absolute() or executable.suffix.lower() != '.exe':
        raise GameAssetError('decoder_unavailable', 'The optional pinned offline Cinderella video decoder is unavailable')
    with ExitStack() as lease:
        try:
            stream = lease.enter_context(open_readonly(executable.parent, executable.name, prevent_changes=True))
            observed = hash_stream(stream, 128 * 1024**2, checkpoint)
        except (OSError, ValueError) as error:
            if getattr(error,'code',None) in {'cancelled','shutdown','source_changed'}:
                raise
            raise GameAssetError('decoder_unavailable', 'The pinned offline Cinderella video decoder cannot be opened') from error
        if observed['sha256'] not in DECODER_PINS:
            raise GameAssetError('decoder_unavailable', 'The configured Cinderella video decoder is not pinned')
        yield executable



def decode(executable, video, checkpoint):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    args = [str(executable), '-nostdin', '-v', 'error', '-xerror', '-err_detect', 'explode',
            '-protocol_whitelist', 'file', '-f', 'webm', '-threads', '4', '-i', str(video),
            '-map', '0:v:0', '-map', '0:a:0', '-f', 'null', '-']
    try:
        with subprocess.Popen(args, cwd=str(executable.parent), stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=flags) as process:
            cutoff = monotonic() + 180
            try:
                while True:
                    checkpoint()
                    try:
                        code = process.wait(timeout=.25)
                    except subprocess.TimeoutExpired:
                        if monotonic() >= cutoff:
                            raise GameAssetError('decoder_timeout', 'The offline video validation timed out')
                    else:
                        if code:
                            raise GameAssetError('invalid', 'Prepared VP8/Vorbis movie failed full offline decoding')
                        return
            finally:
                if process.poll() is None:
                    process.kill()
    except OSError as error:
        raise GameAssetError('decoder_unavailable', 'The pinned offline video decoder could not start') from error


def evidence(row):
    return {key:row[key] for key in ('size','sha256')}


def checked_copy(source, target, expected, maximum, checkpoint, *, code="output_changed"):
    source = Path(source)
    if not 0 < expected['size'] <= maximum:
        raise GameAssetError('limit', 'The media merge input exceeds its supported size')
    digest = sha256()
    count = 0
    with open_readonly(source.parent,source.name,prevent_changes=True,writable_parents=True) as stream, target.open('xb') as output:
        while block := stream.read(CHUNK):
            checkpoint()
            count += len(block)
            if count > expected['size']:
                raise GameAssetError(code, 'Sealed media merge input grew unexpectedly')
            digest.update(block)
            output.write(block)
    if {'size':count,'sha256':digest.hexdigest()} != expected:
        raise GameAssetError(code, 'Sealed media merge input bytes changed')


def movie_extent(codec, stream):
    index = codec.inspect(stream, ARCHIVE_CONFIG)
    snapshot = codec.checked(stream, index, ARCHIVE_CONFIG)
    matches = [member for member in snapshot.members if member.name == MEMBER and member.size == MOVIE_SIZE]
    if len(matches) != 1 or len(snapshot.members) != 998:
        raise GameAssetError('lineage', 'The exact archived Cinderella movie is absent')
    member, = matches
    start, end = member.state.offset, member.state.offset+member.size
    if not 34<=start<end<=snapshot.index_offset or any(
            other.name!=MEMBER and other.state.offset<end and start<other.state.offset+other.size
            for other in snapshot.members):
        raise GameAssetError('invalid', 'The archived Cinderella movie has an unsupported extent')
    return snapshot, (start,end)


def extent_hash(stream, begin, end, checkpoint):
    result = sha256()
    stream.seek(begin)
    while begin < end:
        checkpoint()
        block = stream.read(min(CHUNK,end-begin))
        if not block:
            raise GameAssetError('invalid', 'The archived movie ended before its expected extent')
        begin += len(block)
        result.update(block)
    return result.hexdigest()


def merge(runtime, plan, outputs, originals, extra, room, decoder, check, *, padded_profile=False):
    original = Path(originals[ARCHIVE])
    related = [row for row in outputs if row['name']==ARCHIVE]
    if len(related)!=1:
        raise GameAssetError('lineage', 'The prepared opening requires a sealed export of its original carrier')
    for row in plan['files']:
        if row['name'] not in GUARDS:
            continue
        path=Path(originals[row['name']])
        with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as guard:
            if hash_stream(guard,row['size'],check)!=evidence(row):
                raise GameAssetError('source_changed', 'A pinned Cinderella loader file changed')
    prepared, stock_movie, compact_movie, carrier = (
        room/name for name in ('uploaded.webm','native.webm','compact.webm','archive.rpa'))
    checked_copy(extra['source'],prepared,evidence(extra),MAX_MOVIE_BYTES,check,code='upload_changed')
    with runtime.plugins.operation('vn_renpy_container',invocation=_scope()) as context:
        codec=context.archive_codecs[ENTRY]
        with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as stock:
            if hash_stream(stock,ARCHIVE_SIZE,check)!={'size':ARCHIVE_SIZE,'sha256':ARCHIVE_SHA256}:
                raise GameAssetError('source_changed','The captured Cinderella original archive changed')
            _, original_extent=movie_extent(codec,stock)
            with stock_movie.open('xb') as target:
                copy_span(stock,*original_extent,target,check)
        with stock_movie.open('rb') as before, prepared.open('rb') as incoming:
            changed=verify_cinderella_webm(before,incoming,check)
            if padded_profile and not set(changed) <= PADDED_GOPS:
                raise GameAssetError('invalid', 'Prepared opening exceeds the qualified movie intervals')
            decode(decoder,prepared,check)
            compact_layout = True
            try:
                with compact_movie.open('xb') as compact:
                    extents=write_same_extent_movie(before,incoming,compact,check)
            except ValueError as error:
                if not padded_profile or str(error) != 'The VP8 edit cannot fit the original Cluster extent':
                    raise
                compact_movie.unlink()
                with compact_movie.open('xb') as result:
                    write_extent_padded(incoming,result,MOVIE_SIZE,check)
                compact_layout = False
                extents = ((0,MOVIE_SIZE),)
            with compact_movie.open('rb') as rebuilt:
                if verify_cinderella_webm(before,rebuilt,check,compact=compact_layout)!=changed:
                    raise GameAssetError('invalid','Prepared Cinderella movie packet scope changed during compaction')
        movie_ranges = ()
        if not compact_layout:
            with stock_movie.open('rb') as before, compact_movie.open('rb') as padded:
                movie_ranges = native_video_ranges(before,padded,original_extent[0],check)
        decode(decoder,compact_movie,check)
        with compact_movie.open('rb') as rebuilt:
            compact_hash=hash_stream(rebuilt,MOVIE_SIZE,check)['sha256']
        prepared.unlink()
        stock_movie.unlink()
        native, = related
        checked_copy(native['path'],carrier,evidence(native),MAX_ARCHIVE,check)
        with carrier.open('rb+') as work:
            index, extent=movie_extent(codec,work)
            if extent!=original_extent or extent_hash(work,*extent,check)!=ORIGINAL:
                raise GameAssetError('conflict','The sealed SDK export changed the original opening member')
            with compact_movie.open('rb') as rebuilt:
                for low,high in extents:
                    check()
                    if not 0 <= low < high <= MOVIE_SIZE:
                        raise GameAssetError('invalid','The movie patch exceeded its unchanged native extent')
                    work.seek(extent[0]+low)
                    copy_span(rebuilt,low,high,work,check)
            work.flush()
            observed, observed_extent=movie_extent(codec,work)
            if observed!=index or observed_extent!=extent or extent_hash(work,*extent,check)!=compact_hash:
                raise GameAssetError('invalid','The prepared movie failed readback in the release archive')
        compact_movie.unlink()
        with carrier.open('rb') as result:
            fingerprint=hash_stream(result,native['size'],check)
        if fingerprint['size']!=native['size']:
            raise GameAssetError('invalid','The release archive grew during movie replacement')
        merged = {**native,'path':carrier,**fingerprint}
        if movie_ranges:
            with (open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as stock,
                  carrier.open('rb') as output):
                outer = equal_outer_ranges(stock,output,ARCHIVE_SIZE,fingerprint['size'],original_extent,check)
            merged['copy_ranges'] = tuple(sorted((*outer,*movie_ranges),key=lambda row:row[1]))
        return [merged if row is native else row for row in outputs]


@contextmanager
def prepare_cinderella_release(runtime, plan, outputs, originals, extras, release_dir, checkpoint, *, profile=None):
    movie=cinderella_movie_upload(plan,extras)
    if movie is None:
        yield outputs,extras
        return
    with trusted_decoder(checkpoint) as decoder:
        # A caller-supplied project path never becomes the staging directory.
        # Only the private release coordinator supplies its own job root.
        with TemporaryDirectory(dir=release_dir,prefix='cinderella-media-') as temporary:
            try:
                selected = profile or {}
                padded = (canonical_profile_id(selected.get('profile_id')),selected.get('version')) in (PADDED_PROFILE, ('profile_cinderella_localization:steam-windows-opening-and-launcher-icons', '1.10.0'))
                merged=merge(runtime,plan,outputs,originals,movie,Path(temporary),decoder,checkpoint,padded_profile=padded)
            except GameAssetError:
                raise
            except (OSError,ValueError) as error:
                if getattr(error,'code',None) in {'cancelled','shutdown','source_changed'}:
                    raise
                raise GameAssetError('invalid','Prepared movie cannot be merged at its exact native extent') from error
            yield merged,[row for row in extras if row is not movie]
