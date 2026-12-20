# SPDX-License-Identifier: GPL-3.0-only
"""Apply independently prepared WMV files to the exact Seven Days XP3 output."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_root_letter_wmv import trusted_tool
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError

from .game_patch_seven_days_guard import guard

CONFIG = {'variant': 'standard-unprotected-chain-v1'}
VIDEO = 'video.xp3'
VIDEO_BYTES = 1021680479
TARGETS = (('profile_seven_days_en:local-exact-english-with-seven-editable-jpeg-slots', '1.8.0'), ('profile_seven_days_en:local-exact-english-with-windows-shell-icon', '1.7.9'), ('profile_seven_days_en:local-exact-english-speaker-captions-and-movie-carrier', '1.7.8'), ('profile_seven_days_en:local-exact-english-font-selector-and-movie-carrier', '1.7.7'), ('profile_seven_days_en:local-exact-english-dynamic-config-and-movie-carrier', '1.7.6'), ('profile_seven_days_en:local-exact-english-window-ui-and-movie-carrier', '1.7.5'), ('profile_seven_days_en:local-exact-english-config-ui-and-movie-carrier', '1.7.4'), ('profile_seven_days_en:local-exact-english-visual-choice-and-movie-carrier', '1.7.3'), ('profile_seven_days_en:local-exact-english-voiced-gameplay-and-movie-carrier', '1.7.2'), ('profile_seven_days_en:local-exact-english-matched-controls-and-movie-carrier', '1.6.0'), ('profile_seven_days_en:local-exact-english-guarded-and-movie-carrier', '1.5.0'))
STOCK_SHA = 'fe9d9dbeba49791cbdccc604eefeb2de064995915a7648d6b46d3f38c8a26e61'
STOCK_MOVIES = {'ED.wmv': {'size': 165681761, 'sha256': 'cd4f6f2faf4f4b60a84c008bb9ba29b797d0753ac2de63d67bd3047c2bbcb833'}, 'ED_JP.wmv': {'size': 220436757, 'sha256': 'c6d932acb26a475b09175afb7107509fa70334d8d7163cc7eab3690f579d5090'}, 'MED.wmv': {'size': 168316677, 'sha256': 'ae7cc1e8d88ccad07872ea40f4078d706854dba9c94727706f6baa605aa9a334'}, 'MED_JP.wmv': {'size': 129280687, 'sha256': '53ed20ffe80757cce78c24af4c7abad9cee10023325e50a4964a029c3c4ebbf1'}, 'OP.wmv': {'size': 159595023, 'sha256': 'f4550c2135a648c35f91a823ee9f7cb1f6871caa708819378d981535903f3be3'}, 'OP_JP.wmv': {'size': 178369296, 'sha256': '29497f0180acdc3e21d121680f01d0802d2474cd5fa027ee96615a204ad2c043'}}


FOLDER = 'scriptneko-seven-days'
MOVIES = frozenset({'OP.wmv', 'OP_JP.wmv', 'ED.wmv', 'ED_JP.wmv', 'MED.wmv', 'MED_JP.wmv'})
UPLOADS = {FOLDER+'/'+movie:movie for movie in MOVIES}
MAX_MEMBER = 256*1024**2
MAX_ARCHIVE = VIDEO_BYTES + len(MOVIES)*MAX_MEMBER + 4*1024**2
TOOLS = (
    ('SCRIPTNEKO_SEVEN_DAYS_FFPROBE','54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c'),
    ('SCRIPTNEKO_SEVEN_DAYS_FFMPEG','1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'),
)


def require(condition,message,code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


def selections(plan,extras,stock_sha):
    matching = [row for row in extras if row['path'].split('/')[0].casefold()==FOLDER]
    if not matching:
        return {}
    require(all(row['path'] in UPLOADS and 0<row['size']<=MAX_MEMBER for row in matching),
            'Use an exact Seven Days prepared movie path within the 256 MiB member limit')
    require(len({row['path'] for row in matching})==len(matching),'Prepared movie paths must be unique','conflict')
    sources = [row for row in plan['files'] if row['name']==row['path']==VIDEO]
    require(len(sources)==1 and (sources[0]['size'],sources[0]['sha256'])==(VIDEO_BYTES,stock_sha),
            'Prepared Seven Days movies require the exact captured video archive','lineage')
    return {UPLOADS[row['path']]:row for row in matching}


def pins(codec,source,index,room,check):
    result = {}
    for member in index.members:
        path = room/'member.wmv'
        with path.open('xb') as out:
            codec.read_member(source,index,member.key,out,CONFIG)
        with path.open('rb') as stream:
            result[member.name] = hash_stream(stream,MAX_MEMBER,checkpoint=check)
        path.unlink()
    return result


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,check,*,stock_sha,movie_pins):
    selected = selections(plan,extras,stock_sha)
    if not selected:
        yield outputs,extras
        return
    require((profile['profile_id'],profile['version']) in TARGETS,
            'Select the Seven Days recipe with the captured video archive','lineage')
    sources = [row for row in outputs if row['name']==VIDEO]
    require(len(sources)==1 and (sources[0]['size'],sources[0]['sha256'])==(VIDEO_BYTES,stock_sha),
            'Prepared media would overwrite an existing export change','conflict')
    required = VIDEO_BYTES + 2*sum(row['size'] for row in selected.values()) + max(
        row['size'] for row in movie_pins.values()) + 64*1024**2
    require(disk_usage(scratch).free>=required,'Insufficient space for prepared Seven Days media','limit')
    video_row, = sources
    with TemporaryDirectory(dir=scratch,prefix='sn-seven-days-media-') as folder, ExitStack() as stack:
        room = Path(folder)
        tools = tuple(stack.enter_context(trusted_tool(spec,check)) for spec in TOOLS)
        plugin = stack.enter_context(runtime.plugins.operation('vn_kirikiri',invocation=_scope()))
        codec = plugin.archive_codecs['vn_kirikiri:xp3']
        original = Path(originals[VIDEO])
        exported = Path(video_row['path'])
        source = stack.enter_context(open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True))
        archive = stack.enter_context(open_readonly(exported.parent,exported.name,prevent_changes=True,writable_parents=True))
        expected = dict(size=VIDEO_BYTES,sha256=stock_sha)
        require(all(hash_stream(stream,VIDEO_BYTES,checkpoint=check)==expected for stream in (source,archive)),
                'Seven Days video archive changed after capture','source_changed')
        index = codec.inspect(archive,CONFIG)
        by_name = {row.name:row for row in index.members}
        require(set(by_name)==MOVIES and len(index.members)==len(MOVIES),'Unexpected native Seven Days movie layout')
        require(pins(codec,archive,index,room,check)==movie_pins,'Native movie payloads do not match the captured edition')
        replacements = {}
        expected_movies = dict(movie_pins)
        for ordinal,(name,extra) in enumerate(selected.items()):
            require(extra['sha256']!=movie_pins[name]['sha256'],'A prepared movie has no edit')
            member = by_name[name]
            stock = room/'stock.wmv'
            candidate = room/f'prepared-{ordinal}.wmv'
            with stock.open('xb') as out:
                codec.read_member(archive,index,member.key,out,CONFIG)
            claim = {key:extra[key] for key in ('size','sha256')}
            checked_copy(extra['source'],candidate,claim,MAX_MEMBER,check,code='upload_changed')
            guard(stock,candidate,room,tools,check)
            stock.unlink()
            expected_movies[name] = claim
            replacements[member.key] = stack.enter_context(candidate.open('rb'))
        output = room/VIDEO
        with output.open('xb') as stream:
            codec.rebuild(archive,index,replacements,stream,CONFIG)
        with output.open('rb') as stream:
            fresh = codec.inspect(stream,CONFIG)
            require([(row.key,row.name) for row in fresh.members]==[(row.key,row.name) for row in index.members],
                    'Native movie index changed after rebuilding','conflict')
            require(pins(codec,stream,fresh,room,check)==expected_movies,'Native movie payloads did not reread exactly')
            stream.seek(0)
            metadata = hash_stream(stream,MAX_ARCHIVE,checkpoint=check)
        updated = [dict(row,path=output,**metadata) if row['name']==VIDEO else row for row in outputs]
        yield updated,[row for row in extras if row['path'] not in UPLOADS]


def seven_days_movie_uploads(plan, files):
    return selections(plan, files, STOCK_SHA)


def prepare_seven_days_release(runtime, profile, plan, outputs, originals, extras, scratch, check):
    return prepare(runtime, profile, plan, outputs, originals, extras, scratch, check,
                   stock_sha=STOCK_SHA, movie_pins=STOCK_MOVIES)
