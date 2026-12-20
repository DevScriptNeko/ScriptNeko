# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered Starnova prepared-media intake for an already exported RPA.

The mandatory verifier is supplied by isolated qualification only. There is
no production registration or permissive default movie validator.
"""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_library.paths import open_readonly
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from .game_patch_sound_drop_core import (
    require, verify_stream, member_pin, capture, merge_verified,
)


PROFILE = ('profile_shining_song_starnova_graphics:steam-windows-exact-source-speakers-screens-progress-v4','1.4.0')
ARCHIVE = 'game/data.rpa'
SOURCE_PIN = (1_227_460_599,'43b824c0f0a387fdd362561df4f853c4e3968878c2c10b4fe5da725a14eda508')
CONFIG = {'variant':'rpa-3.0-python2-single-segment-v1'}
FOLDER = 'scriptneko-starnova'
MEMBERS = {
    'movies/ED_720.webm': (64_419_114,'756cbb29232eae68ffe77eb1ad0ecd2575344cd9edc52a6b1c0144a22fb839ea'),
    'movies/ED_1080.webm': (87_157_892,'f52a695b57dc635324aa6c1f784201614dadea86b309bd828410b6a493fa8255'),
    'movies/OP_720.webm': (37_425_448,'d67ca3e5a20e57adc2d5063e4a27a2f5d15bffa92eafa18896e17a2e21bfb1ce'),
    'movies/OP_1080.webm': (62_013_314,'d360c003e7a5dc619766adbd6de29d1df53d5c2457f7d0fc987f4eb39948789b'),
    'movies/sp_logo_reveal.webm': (766_838,'8a3130e0420416486c1465da8ef8ae7faf598c42ef98587808582a31adb2a25d'),
}
UPLOADS = {FOLDER+'/'+member:member for member in MEMBERS}
MAX_MEMBER = 256*1024**2
MAX_ARCHIVE = SOURCE_PIN[0] + len(MEMBERS)*MAX_MEMBER + 1024**2


def selections(profile,plan,extras):
    chosen = [row for row in extras if row['path'].split('/')[0].casefold()==FOLDER]
    if not chosen:
        return {}
    require((canonical_profile_id(profile['profile_id']),profile['version']) in (PROFILE, ('profile_shining_song_starnova_graphics:steam-windows-exact-source-speakers-screens-save-slots-v5', '1.5.0'), ('profile_shining_song_starnova_graphics:steam-windows-exact-source-speakers-title-v6', '1.6.0'), ('profile_shining_song_starnova_graphics:steam-windows-exact-source-speakers-dates-choices-v7', '1.7.0'), ('profile_shining_song_starnova_graphics:steam-windows-exact-source-inline-speakers-v8', '1.8.0'), ('profile_shining_song_starnova_graphics:steam-windows-exact-source-lossless-jpeg-v9', '1.9.0'), ('profile_shining_song_starnova_graphics:steam-windows-exact-shell-icons-v10', '1.10.0'), ('profile_shining_song_starnova_graphics:steam-windows-exact-engine-access-ui-v11', '1.11.0')),
            'Select the exact qualified Starnova source-speaker recipe','lineage')
    require(len({row['path'] for row in chosen})==len(chosen) and all(row['path'] in UPLOADS for row in chosen),
            'Use unique exact Starnova prepared WebM paths','conflict')
    sources = [row for row in plan['files'] if row['name']==row['path']==ARCHIVE]
    require(len(sources)==1 and (sources[0]['size'],sources[0]['sha256'])==SOURCE_PIN,
            'Prepared Starnova movies require the exact captured archive','lineage')
    require(all(0<row['size']<=MAX_MEMBER for row in chosen),'Prepared WebM exceeds the native member bound','limit')
    return {UPLOADS[row['path']]:row for row in chosen}


@contextmanager
def prepare_starnova_release(profile,plan,outputs,originals,extras,scratch,check,*,codec,verify_movie):
    selected = selections(profile,plan,extras)
    if not selected:
        yield outputs,extras
        return
    rows = [row for row in outputs if row['name']==ARCHIVE]
    require(len(rows)==1,'Prepared media requires one native data.rpa export','conflict')
    native, = rows
    require(0<native['size']<=MAX_ARCHIVE,'Native RPA export exceeds its bound','limit')
    needed = native['size'] + 2*sum(row['size'] for row in selected.values()) + max(pin[0] for pin in MEMBERS.values()) + 128*1024**2
    require(disk_usage(scratch).free>=needed,'Insufficient scratch space for Starnova prepared media','limit')
    with TemporaryDirectory(dir=scratch,prefix='sn-starnova-media-') as directory, ExitStack() as stack:
        room = Path(directory)
        source_path,export_path = Path(originals[ARCHIVE]),Path(native['path'])
        source = stack.enter_context(open_readonly(source_path.parent,source_path.name,prevent_changes=True,writable_parents=True))
        exported = stack.enter_context(open_readonly(export_path.parent,export_path.name,prevent_changes=True,writable_parents=True))
        verify_stream(source,SOURCE_PIN[0],dict(zip(('size','sha256'),SOURCE_PIN)),check,'Captured Starnova archive changed')
        verify_stream(exported,MAX_ARCHIVE,{key:native[key] for key in ('size','sha256')},check,'Native export changed')
        source.seek(0)
        exported.seek(0)
        before,after = codec.inspect(source,CONFIG),codec.inspect(exported,CONFIG)
        require([(r.key,r.name) for r in before.members]==[(r.key,r.name) for r in after.members],
                'Native exported member identities changed','conflict')
        source_members,export_members = [{row.name:row for row in index.members} for index in (before,after)]
        require(set(MEMBERS)<=set(source_members),'Pinned native movie members are absent','lineage')
        for member,pin in MEMBERS.items():
            require(member_pin(codec,source,source_members[member],check)==pin,'Captured movie changed','source_changed')
            require(member_pin(codec,exported,export_members[member],check)==pin,'Native export already changed a movie','conflict')
        replacements = {}
        for number,(member,extra) in enumerate(selected.items()):
            stock,prepared = room/f'original-{number}.webm',room/f'prepared-{number}.webm'
            capture(codec,source,before,source_members[member],stock)
            checked_copy(extra['source'],prepared,{key:extra[key] for key in ('size','sha256')},MAX_MEMBER,check,code='upload_changed')
            require(extra['sha256']!=MEMBERS[member][1],'Prepared movie has no change')
            verify_movie(stock,prepared,member,room,check)
            replacements[export_members[member].key]=prepared
            stock.unlink()
        carrier = room/'data.rpa'
        metadata = merge_verified(codec,exported,after,replacements,carrier,check)
        require(metadata['size']<=MAX_ARCHIVE,'Merged RPA exceeds its bounded size','limit')
        updated = [dict(row,path=carrier,**metadata) if row['name']==ARCHIVE else row for row in outputs]
        yield updated,[row for row in extras if row['path'] not in UPLOADS]
